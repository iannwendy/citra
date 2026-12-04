import fs from 'node:fs';
import path from 'node:path';
import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, fireEvent, waitFor, act } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import {
  toSafeExternalHref,
  toSafeDoiHref,
  toSafePaymentRedirectUrl,
  toSafeInternalPath,
  validatePasswordClient,
} from '@/lib/utils';
import { formatUserError } from '@/lib/academicTaxonomy';
import { AuthContext, AuthProvider, useAuth } from '@/contexts/AuthContext';
import { ThemeProvider } from '@/contexts/ThemeContext';
import { ToastProvider } from '@/contexts/ToastContext';
import { ResetPasswordPage } from '@/pages/ResetPasswordPage';
import { ActivateAccountPage } from '@/pages/ActivateAccountPage';
import { ProfilePage } from '@/pages/ProfilePage';
import { SettingsPage } from '@/pages/SettingsPage';
import { AvatarUpload } from '@/components/AvatarUpload';
import { api } from '@/api/client';
import type { User } from '@/api/client';

const WEB_ROOT = path.resolve(__dirname, '../..');
const REPO_ROOT = path.resolve(WEB_ROOT, '..');

function makeUser(overrides: Partial<User> = {}): User {
  return {
    id: 77,
    username: 'sec_researcher',
    email: 'sec@tdtu.edu.vn',
    full_name: 'Security Researcher',
    institution: 'TDTU',
    avatar_url: null,
    last_login_at: '2026-11-29T10:00:00Z',
    created_at: '2026-10-01T00:00:00Z',
    role: 'user',
    plan_tier: 'ultra',
    is_active: true,
    can_override_verdicts: false,
    auth_provider: 'local',
    google_linked: false,
    has_password: true,
    quota: {
      monthly_uploads_used: 1,
      monthly_uploads_limit: 2000,
      monthly_uploads_remaining: 1999,
      max_file_size_mb: 100,
      max_pages_per_pdf: 500,
      max_citations_per_essay: 1000,
      max_batch_files: 50,
      allow_batch_upload: true,
      allow_deep_inspector: true,
      allow_serpapi_fallback: true,
      allowed_export_formats: ['json', 'csv', 'pdf', 'docx'],
      quota_reset_at: '2026-12-01T00:00:00Z',
    },
    ...overrides,
  };
}

// ============================================================================
// 1. URL, Payment Redirect & Open Redirect Validators
// ============================================================================

describe('OWASP Top 10:2025 — Client URL & Redirect Hardening', () => {
  it('toSafePaymentRedirectUrl allows only HTTPS Stripe/VNPay default-port hosts without userinfo', () => {
    expect(toSafePaymentRedirectUrl('https://checkout.stripe.com/c/pay/cs_live_123')).toBe(
      'https://checkout.stripe.com/c/pay/cs_live_123',
    );
    expect(toSafePaymentRedirectUrl('https://sandbox.vnpayment.vn/paymentv2/vpcpay.html?x=1')).toBe(
      'https://sandbox.vnpayment.vn/paymentv2/vpcpay.html?x=1',
    );
    expect(toSafePaymentRedirectUrl('https://sandbox.vnpaytest.vn/paymentv2/vpcpay.html?x=1')).toBe(
      'https://sandbox.vnpaytest.vn/paymentv2/vpcpay.html?x=1',
    );
    expect(toSafePaymentRedirectUrl('https://pay.vnpay.vn/vpcpay.html')).toBe(
      'https://pay.vnpay.vn/vpcpay.html',
    );
  });

  it('toSafePaymentRedirectUrl blocks HTTP, userinfo, non-default ports, lookalike domains, and javascript:', () => {
    const malicious = [
      'http://checkout.stripe.com/pay/123',
      'https://checkout.stripe.com:8443/pay/123',
      'https://user:pass@checkout.stripe.com/pay/123',
      'https://checkout.stripe.com.evil.com/pay/123',
      'https://evil-vnpayment.vn/pay',
      'https://evil-vnpaytest.vn/pay',
      'javascript:alert(1)',
      '//checkout.stripe.com/pay',
      'https://checkout.stripe.com/pay\r\nSet-Cookie: a=b',
    ];
    for (const url of malicious) {
      expect(toSafePaymentRedirectUrl(url)).toBeNull();
    }
  });

  it('toSafeInternalPath blocks protocol-relative dot-segment, backslash, control-char, auth-loop, and prefix escapes', () => {
    expect(toSafeInternalPath('/dashboard?tab=1#top')).toBe('/dashboard?tab=1#top');
    expect(toSafeInternalPath('/billing/checkout?session_id=cs_1', { requiredPrefix: '/billing/' })).toBe(
      '/billing/checkout?session_id=cs_1',
    );

    const blocked = [
      '//evil.com/phish',
      '/..//evil.com',
      '/.//evil.com',
      '/\\evil.com',
      'https://evil.com/dashboard',
      '/dashboard\nInjected',
      'javascript:alert(1)',
    ];
    for (const p of blocked) {
      expect(toSafeInternalPath(p)).toBeNull();
    }

    expect(toSafeInternalPath('/login?next=/admin', { blockAuthRoutes: true })).toBeNull();
    expect(toSafeInternalPath('/reset-password?token=abc', { blockAuthRoutes: true })).toBeNull();
    expect(toSafeInternalPath('/billing/../admin', { requiredPrefix: '/billing/' })).toBeNull();
    expect(toSafeInternalPath('/billing/..//evil.com', { requiredPrefix: '/billing/' })).toBeNull();
  });

  it('toSafeExternalHref and toSafeDoiHref reject dangerous schemes and phishing DOI hosts', () => {
    expect(toSafeExternalHref('javascript:alert(document.domain)')).toBeNull();
    expect(toSafeExternalHref('data:text/html,<script>alert(1)</script>')).toBeNull();
    expect(toSafeExternalHref('https://arxiv.org/abs/1706.03762')).toBe('https://arxiv.org/abs/1706.03762');

    expect(toSafeDoiHref('10.1145/3292500.3330701')).toBe('https://doi.org/10.1145/3292500.3330701');
    expect(toSafeDoiHref('https://evil-doi.org/10.1145/1234')).toBeNull();
    expect(toSafeDoiHref('javascript:10.1145/1234')).toBeNull();
  });
});

// ============================================================================
// 2. Password Policy & Error Redaction (False-Positive Safe)
// ============================================================================

describe('OWASP Top 10:2025 — Password Validation & Error Sanitization', () => {
  it('validatePasswordClient enforces >=8 chars, non-whitespace, <=128 chars, and <=72 UTF-8 bytes', () => {
    expect(validatePasswordClient('1234567', 'en').valid).toBe(false);
    expect(validatePasswordClient('        ', 'en').valid).toBe(false);
    expect(validatePasswordClient('a'.repeat(129), 'en').valid).toBe(false);
    // 25 3-byte Vietnamese chars = 75 UTF-8 bytes > 72 bcrypt limit
    expect(validatePasswordClient('ệ'.repeat(25), 'vi').reason).toBe('utf8_bytes');
    expect(validatePasswordClient('ValidPass8', 'en').valid).toBe(true);
    expect(validatePasswordClient('MatKhau2026!', 'vi').valid).toBe(true);
  });

  it('formatUserError strips stack traces, SQL/ORM internals, HTML, and 502 gateways without eating benign English', () => {
    const internalErrors = [
      'Traceback (most recent call last):\n  File "/app/src/main.py", line 10',
      'sqlite3.OperationalError: no such table: users',
      'sqlalchemy.exc.IntegrityError: UNIQUE constraint failed',
      'SELECT * FROM users WHERE id = 1',
      'INSERT INTO billing_transactions VALUES (1, 2)',
      '<html><body>502 Bad Gateway</body></html>',
    ];
    for (const raw of internalErrors) {
      const msg = formatUserError(raw, 'en');
      expect(msg).not.toMatch(/Traceback|sqlite3|sqlalchemy|SELECT \*|INSERT INTO|<html>/i);
    }

    const selectMsg = formatUserError('Please select an item from the list', 'en');
    expect(selectMsg).toContain('select an item');
    const deleteMsg = formatUserError('Could not delete student from class', 'en');
    expect(deleteMsg).toContain('delete student');
  });
});

// ============================================================================
// 3. AuthContext: Logout Wipe, Cross-Tab Sync, Unauthorized, Refresh Switch, Mid-Login Epoch
// ============================================================================

describe('OWASP Top 10:2025 — AuthContext Session Lifecycle & Storage Hygiene', () => {
  const originalFetch = global.fetch;

  beforeEach(() => {
    localStorage.clear();
    sessionStorage.clear();
  });

  afterEach(() => {
    global.fetch = originalFetch;
    vi.restoreAllMocks();
  });

  function AuthProbe() {
    const { user, token, isLoading, login, logout, refreshUser } = useAuth();
    return (
      <div>
        <span data-testid="probe-loading">{String(isLoading)}</span>
        <span data-testid="probe-user">{user?.username ?? 'none'}</span>
        <span data-testid="probe-token">{token ?? 'none'}</span>
        <button data-testid="probe-login" onClick={() => void login('admin', 'admin123')}>
          Login
        </button>
        <button data-testid="probe-logout" onClick={() => void logout()}>
          Logout
        </button>
        <button data-testid="probe-refresh" onClick={() => void refreshUser()}>
          Refresh
        </button>
      </div>
    );
  }

  it('logout wipes sensitive localStorage/sessionStorage BEFORE network resolves and sends keepalive: true', async () => {
    const u = makeUser();
    localStorage.setItem('token', 'tok_active_1');
    localStorage.setItem('citra_notification_history_v1', '[{"id":1}]');
    localStorage.setItem('citra_avatar_crop_cache_v1', '{"x":1}');
    localStorage.setItem('citra_single_check_v1_draft', '{"file":"thesis.pdf"}');
    localStorage.setItem('citra_batch_check_v1_draft', '{"files":[]}');
    localStorage.setItem('google_onboarding_dismissed_77', '1');
    sessionStorage.setItem('citra_chunk_reload_state', '1');

    let resolveLogoutFetch: ((value: Response) => void) | undefined;
    let logoutFetchInit: RequestInit | undefined;

    global.fetch = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.includes('/auth/me')) {
        return Promise.resolve(new Response(JSON.stringify(u), { status: 200 }));
      }
      if (url.includes('/auth/logout')) {
        logoutFetchInit = init;
        return new Promise<Response>((resolve) => {
          resolveLogoutFetch = resolve;
        });
      }
      return Promise.resolve(new Response('{}', { status: 200 }));
    }) as typeof fetch;

    render(
      <AuthProvider>
        <AuthProbe />
      </AuthProvider>,
    );

    await waitFor(() => expect(screen.getByTestId('probe-user').textContent).toBe('sec_researcher'));
    fireEvent.click(screen.getByTestId('probe-logout'));

    expect(localStorage.getItem('token')).toBeNull();
    expect(localStorage.getItem('citra_notification_history_v1')).toBeNull();
    expect(localStorage.getItem('citra_avatar_crop_cache_v1')).toBeNull();
    expect(localStorage.getItem('citra_single_check_v1_draft')).toBeNull();
    expect(localStorage.getItem('citra_batch_check_v1_draft')).toBeNull();
    expect(localStorage.getItem('google_onboarding_dismissed_77')).toBeNull();
    expect(sessionStorage.getItem('citra_chunk_reload_state')).toBeNull();
    expect(logoutFetchInit?.keepalive).toBe(true);

    if (resolveLogoutFetch) {
      (resolveLogoutFetch as (value: Response) => void)(new Response('{}', { status: 200 }));
    }
  });

  it('cross-tab storage clear and citra:token-updated synchronize AuthContext state safely', async () => {
    const u = makeUser();
    localStorage.setItem('token', 'tok_initial');
    localStorage.setItem('citra_notification_history_v1', '["secret"]');

    global.fetch = vi.fn(() =>
      Promise.resolve(new Response(JSON.stringify(u), { status: 200 })),
    ) as typeof fetch;

    render(
      <AuthProvider>
        <AuthProbe />
      </AuthProvider>,
    );

    await waitFor(() => expect(screen.getByTestId('probe-token').textContent).toBe('tok_initial'));

    act(() => {
      window.dispatchEvent(new CustomEvent('citra:token-updated', { detail: { token: 'tok_rotated' } }));
    });
    expect(screen.getByTestId('probe-token').textContent).toBe('tok_rotated');

    act(() => {
      window.dispatchEvent(
        new StorageEvent('storage', {
          key: 'token',
          oldValue: 'tok_rotated',
          newValue: null,
          storageArea: window.localStorage,
        }),
      );
    });
    expect(screen.getByTestId('probe-user').textContent).toBe('none');
    expect(localStorage.getItem('citra_notification_history_v1')).toBeNull();
  });

  it('citra:unauthorized immediately wipes active user session and sensitive storage', async () => {
    const u = makeUser();
    localStorage.setItem('token', 'tok_expiring');
    localStorage.setItem('citra_single_check_v1_draft', '{"secret":"draft"}');

    global.fetch = vi.fn(() =>
      Promise.resolve(new Response(JSON.stringify(u), { status: 200 })),
    ) as typeof fetch;

    render(
      <AuthProvider>
        <AuthProbe />
      </AuthProvider>,
    );
    await waitFor(() => expect(screen.getByTestId('probe-user').textContent).toBe('sec_researcher'));

    act(() => {
      window.dispatchEvent(new CustomEvent('citra:unauthorized'));
    });

    expect(screen.getByTestId('probe-user').textContent).toBe('none');
    expect(localStorage.getItem('token')).toBeNull();
    expect(localStorage.getItem('citra_single_check_v1_draft')).toBeNull();
  });

  it('refreshUser clears sensitive client storage when returned user ID changes', async () => {
    const userA = makeUser({ id: 10, username: 'user_a' });
    const userB = makeUser({ id: 20, username: 'user_b' });
    localStorage.setItem('token', 'tok_switch');
    let calls = 0;

    global.fetch = vi.fn(() => {
      calls += 1;
      return Promise.resolve(new Response(JSON.stringify(calls === 1 ? userA : userB), { status: 200 }));
    }) as typeof fetch;

    render(
      <AuthProvider>
        <AuthProbe />
      </AuthProvider>,
    );
    await waitFor(() => expect(screen.getByTestId('probe-user').textContent).toBe('user_a'));
    localStorage.setItem('citra_notification_history_v1', '["user_a_only"]');

    fireEvent.click(screen.getByTestId('probe-refresh'));
    await waitFor(() => expect(screen.getByTestId('probe-user').textContent).toBe('user_b'));
    expect(localStorage.getItem('citra_notification_history_v1')).toBeNull();
  });

  it('FE-HIGH-4: stale mount validateToken 401 does NOT drop or clobber a concurrent valid login()', async () => {
    localStorage.setItem('token', 'expired_stale_token');
    let resolveStaleMe: ((res: Response) => void) | null = null;
    const freshUser = makeUser({ id: 99, username: 'fresh_admin', role: 'admin' });

    global.fetch = vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes('/auth/me')) {
        return new Promise<Response>((resolve) => {
          resolveStaleMe = resolve;
        });
      }
      if (url.includes('/auth/login')) {
        return Promise.resolve(
          new Response(JSON.stringify({ token: 'fresh_jwt_token', user: freshUser }), {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
          }),
        );
      }
      return Promise.resolve(new Response('{}', { status: 200 }));
    }) as typeof fetch;

    render(
      <AuthProvider>
        <AuthProbe />
      </AuthProvider>,
    );

    fireEvent.click(screen.getByTestId('probe-login'));
    await waitFor(() => expect(screen.getByTestId('probe-user').textContent).toBe('fresh_admin'));

    await act(async () => {
      resolveStaleMe?.(new Response('{}', { status: 401 }));
    });

    expect(screen.getByTestId('probe-user').textContent).toBe('fresh_admin');
    expect(screen.getByTestId('probe-token').textContent).toBe('fresh_jwt_token');
    expect(screen.getByTestId('probe-loading').textContent).toBe('false');
  });
});

// ============================================================================
// 4. Token-in-URL Scrubbing, Password-Confirmed Email Change, API Key Auto-Clear, Avatar Guards
// ============================================================================

describe('OWASP Top 10:2025 — Sensitive Page & Component Hardening', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.useRealTimers();
    window.history.replaceState(null, '', '/');
  });

  it('ResetPasswordPage scrubs ?token= while preserving other params & history.state and calls POST verify', async () => {
    window.history.replaceState({ from: 'email' }, '', '/reset-password?token=SECRET_RESET_TOK&lang=en');
    const replaceSpy = vi.spyOn(window.history, 'replaceState');
    const verifySpy = vi
      .spyOn(api, 'verifyResetToken')
      .mockResolvedValue({ valid: true, email: 'sec@tdtu.edu.vn', message: 'Valid token' });

    render(
      <ThemeProvider>
        <MemoryRouter initialEntries={['/reset-password?token=SECRET_RESET_TOK&lang=en']}>
          <Routes>
            <Route path="/reset-password" element={<ResetPasswordPage />} />
          </Routes>
        </MemoryRouter>
      </ThemeProvider>,
    );

    await waitFor(() => expect(verifySpy).toHaveBeenCalledWith('SECRET_RESET_TOK'));
    expect(replaceSpy).toHaveBeenCalled();
    const lastCall = replaceSpy.mock.calls[replaceSpy.mock.calls.length - 1];
    expect(String(lastCall[2])).not.toContain('SECRET_RESET_TOK');
    expect(String(lastCall[2])).toContain('lang=en');
    expect(lastCall[0]).toEqual({ from: 'email' });
  });

  it('ActivateAccountPage scrubs ?token= on mount while preserving history.state and activates via POST', async () => {
    window.history.replaceState({ src: 'invite' }, '', '/activate-account?token=SECRET_ACT_TOK&ref=1');
    const replaceSpy = vi.spyOn(window.history, 'replaceState');
    const activateSpy = vi.spyOn(api, 'activateAccount').mockResolvedValue({
      activated: true,
      already_active: false,
      message: 'Activated',
      username: 'new_u',
      email: 'new@tdtu.edu.vn',
    });

    render(
      <ThemeProvider>
        <MemoryRouter initialEntries={['/activate-account?token=SECRET_ACT_TOK&ref=1']}>
          <Routes>
            <Route path="/activate-account" element={<ActivateAccountPage />} />
          </Routes>
        </MemoryRouter>
      </ThemeProvider>,
    );

    await waitFor(() => expect(activateSpy).toHaveBeenCalledWith('SECRET_ACT_TOK'));
    const lastCall = replaceSpy.mock.calls[replaceSpy.mock.calls.length - 1];
    expect(String(lastCall[2])).not.toContain('SECRET_ACT_TOK');
    expect(String(lastCall[2])).toContain('ref=1');
    expect(lastCall[0]).toEqual({ src: 'invite' });
  });

  it('ProfilePage requires current_password input when a local-password user changes their email', async () => {
    const user = makeUser({ has_password: true, email: 'old@tdtu.edu.vn' });
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    vi.spyOn(api, 'listMyClasses').mockResolvedValue([]);

    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter>
          <ToastProvider>
            <AuthContext.Provider
              value={{
                user,
                token: 'tok',
                isAdmin: false,
                isLoading: false,
                login: vi.fn(),
                loginWithGoogle: vi.fn(),
                logout: vi.fn(),
                refreshUser: vi.fn(),
              }}
            >
              <ProfilePage />
            </AuthContext.Provider>
          </ToastProvider>
        </MemoryRouter>
      </QueryClientProvider>,
    );

    expect(screen.queryByTestId('profile-email-password-input')).toBeNull();
    const emailInput = screen.getByTestId('profile-email-input');
    fireEvent.change(emailInput, { target: { value: 'changed@tdtu.edu.vn' } });

    await waitFor(() => {
      expect(screen.getByTestId('profile-email-password-input')).toBeTruthy();
    });
  });

  it('SettingsPage shows newly created API key once and auto-clears it after 60s', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const user = makeUser({ plan_tier: 'ultra' });
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    vi.spyOn(api, 'getMySubscription').mockResolvedValue({
      subscription: {
        plan_tier: 'ultra',
        plan_name: 'Ultra',
        subscription_status: 'active',
        billing_cycle: 'monthly',
        current_period_start: '2026-11-29T00:00:00Z',
        current_period_end: '2026-12-29T00:00:00Z',
        cancel_at_period_end: false,
        quota: user.quota!,
      },
      transactions: [],
    });
    vi.spyOn(api, 'listApiKeys').mockResolvedValue([]);
    vi.spyOn(api, 'createApiKey').mockResolvedValue({
      id: 11,
      name: 'CI Pipeline',
      key_prefix: 'citra_live_1234',
      raw_key: 'citra_live_1234_SUPER_SECRET_ONE_TIME',
      created_at: '2026-11-29T10:00:00Z',
      last_used_at: null,
      is_active: true,
    });

    render(
      <ThemeProvider>
        <QueryClientProvider client={qc}>
          <MemoryRouter>
            <ToastProvider>
              <AuthContext.Provider
                value={{
                  user,
                  token: 'tok',
                  isAdmin: false,
                  isLoading: false,
                  login: vi.fn(),
                  loginWithGoogle: vi.fn(),
                  logout: vi.fn(),
                  refreshUser: vi.fn(),
                }}
              >
                <SettingsPage />
              </AuthContext.Provider>
            </ToastProvider>
          </MemoryRouter>
        </QueryClientProvider>
      </ThemeProvider>,
    );

    const nameInput = await screen.findByTestId('api-key-name-input');
    fireEvent.change(nameInput, { target: { value: 'CI Pipeline' } });
    fireEvent.click(screen.getByTestId('create-api-key-btn'));

    const secretEl = await screen.findByTestId('created-api-key-secret');
    expect(secretEl.textContent).toContain('citra_live_1234_SUPER_SECRET_ONE_TIME');

    act(() => {
      vi.advanceTimersByTime(60_500);
    });
    expect(screen.queryByTestId('created-api-key-banner')).toBeNull();
  });

  it('SettingsPage dismiss-raw-api-key-btn immediately hides newly created API key from DOM', async () => {
    const user = makeUser({ plan_tier: 'ultra' });
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    vi.spyOn(api, 'getMySubscription').mockResolvedValue({
      subscription: {
        plan_tier: 'ultra',
        plan_name: 'Ultra',
        subscription_status: 'active',
        billing_cycle: 'monthly',
        current_period_start: '2026-11-29T00:00:00Z',
        current_period_end: '2026-12-29T00:00:00Z',
        cancel_at_period_end: false,
        quota: user.quota!,
      },
      transactions: [],
    });
    vi.spyOn(api, 'listApiKeys').mockResolvedValue([]);
    vi.spyOn(api, 'createApiKey').mockResolvedValue({
      id: 12,
      name: 'Manual Dismiss Key',
      key_prefix: 'citra_live_5678',
      raw_key: 'citra_live_5678_DISMISS_ME',
      created_at: '2026-11-29T10:00:00Z',
      last_used_at: null,
      is_active: true,
    });

    render(
      <ThemeProvider>
        <QueryClientProvider client={qc}>
          <MemoryRouter>
            <ToastProvider>
              <AuthContext.Provider
                value={{
                  user,
                  token: 'tok',
                  isAdmin: false,
                  isLoading: false,
                  login: vi.fn(),
                  loginWithGoogle: vi.fn(),
                  logout: vi.fn(),
                  refreshUser: vi.fn(),
                }}
              >
                <SettingsPage />
              </AuthContext.Provider>
            </ToastProvider>
          </MemoryRouter>
        </QueryClientProvider>
      </ThemeProvider>,
    );

    const nameInput = await screen.findByTestId('api-key-name-input');
    fireEvent.change(nameInput, { target: { value: 'Manual Dismiss Key' } });
    fireEvent.click(screen.getByTestId('create-api-key-btn'));

    await screen.findByTestId('created-api-key-banner');
    fireEvent.click(screen.getByTestId('dismiss-raw-api-key-btn'));
    expect(screen.queryByTestId('created-api-key-banner')).toBeNull();
  });

  it('AvatarUpload rejects 0-byte files cleanly before opening cropper or uploading', async () => {
    const uploadSpy = vi.spyOn(api, 'uploadMyAvatar');
    const { container } = render(
      <ToastProvider>
        <AvatarUpload currentAvatarUrl={null} onSuccess={vi.fn()} />
      </ToastProvider>,
    );

    const fileInput = container.querySelector('input[type="file"]') as HTMLInputElement;
    expect(fileInput).toBeTruthy();
    const emptyFile = new File([], 'empty.png', { type: 'image/png' });
    fireEvent.change(fileInput, { target: { files: [emptyFile] } });

    expect(screen.getByText(/Image file is empty|Tệp ảnh trống/i)).toBeTruthy();
    expect(screen.queryByTestId('avatar-save-btn')).toBeNull();
    expect(uploadSpy).not.toHaveBeenCalled();
  });
});

// ============================================================================
// 5. Infrastructure, Nginx, Docker, Compose, Router, Client & CI/CD Security Invariants
// ============================================================================

describe('OWASP Top 10:2025 — Infrastructure, Nginx, Docker, Router & CI/CD Hardening Invariants', () => {
  it('Nginx dev & prod enforce strict CSP (no unsafe-inline script-src), scoped GSI, /api/auth/dev 404, and streaming 105M upload', () => {
    for (const rel of ['web/nginx.conf', 'web/nginx.prod.conf']) {
      const content = fs.readFileSync(path.join(REPO_ROOT, rel), 'utf8');
      expect(content).toContain("script-src 'self' https://accounts.google.com/gsi/client");
      expect(content).not.toMatch(/script-src[^;\n]*'unsafe-inline'/);
      expect(content).toContain('location = /api/auth/dev');
      expect(content).toContain('location ^~ /api/auth/dev/');
      expect(content).toContain('location ~ ^/api/essays/?$');
      expect(content).toContain('client_max_body_size 105M;');
      expect(content).toContain('client_max_body_size 2M;');
      expect(content).toContain('proxy_request_buffering off;');
      expect(content).toContain('proxy_max_temp_file_size 0;');
    }
  });

  it('Dockerfile and web/Dockerfile enforce non-root appuser, root-owned read-only code, stdlib healthcheck, offline HF, and clean npm ci', () => {
    const backendDocker = fs.readFileSync(path.join(REPO_ROOT, 'Dockerfile'), 'utf8');
    const runtimeStage = backendDocker.split('AS runtime')[1] ?? '';
    const activeRuntimeLines = runtimeStage
      .split('\n')
      .filter((line) => !line.trim().startsWith('#'))
      .join('\n');
    expect(activeRuntimeLines).toContain('USER appuser');
    expect(activeRuntimeLines).toContain('chmod -R a-w /app/src /app/configs');
    expect(activeRuntimeLines).toContain('CITRA_PROJECT_ROOT=/app');
    expect(activeRuntimeLines).toContain('HF_HUB_OFFLINE=1');
    expect(activeRuntimeLines).toContain('urllib.request.urlopen');
    expect(activeRuntimeLines).not.toMatch(/\bcurl\b/);

    const webDocker = fs.readFileSync(path.join(REPO_ROOT, 'web/Dockerfile'), 'utf8');
    expect(webDocker).toContain('RUN npm ci');
    expect(webDocker).not.toContain('--legacy-peer-deps');
  });

  it('docker-compose.prod.yml isolates backend-net, enforces read_only + cap_drop ALL, and preserves DEMO_USERS_ENABLED policy', () => {
    const prodCompose = fs.readFileSync(path.join(REPO_ROOT, 'docker-compose.prod.yml'), 'utf8');
    expect(prodCompose).toContain('internal: true');
    expect(prodCompose).toContain('read_only: true');
    expect(prodCompose).toContain('no-new-privileges:true');
    expect(prodCompose).toContain('- ALL');
    expect(prodCompose).toContain('DEMO_USERS_ENABLED=${DEMO_USERS_ENABLED:-true}');
  });

  it('CI/CD workflow enforces StrictHostKeyChecking=yes, zero ssh-keyscan, sudo newline checks, and protects /opt/citra/.env', () => {
    const ci = fs.readFileSync(path.join(REPO_ROOT, '.github/workflows/ci-cd.yml'), 'utf8');
    expect(ci).toContain('StrictHostKeyChecking=yes');
    expect(ci).not.toContain('ssh-keyscan');
    expect(ci).not.toContain('accept-new');
    expect(ci).toContain('sudo test -s "$1"');
    expect(ci).toContain('sudo tail -c 1 "$1"');
    expect(ci).toContain('! -name .env');
    expect(ci).toContain('sudo chown root:root /opt/citra/.env');
  });

  it('router.tsx eagerly imports ResetPasswordPage and ActivateAccountPage (prevents Referer token leak on chunk fetch)', () => {
    const routerSrc = fs.readFileSync(path.join(WEB_ROOT, 'src/router.tsx'), 'utf8');
    expect(routerSrc).toMatch(/import\s*\{\s*ResetPasswordPage\s*\}\s*from\s*['"](?:@\/pages|\.\/pages)\/ResetPasswordPage['"]/);
    expect(routerSrc).toMatch(/import\s*\{\s*ActivateAccountPage\s*\}\s*from\s*['"](?:@\/pages|\.\/pages)\/ActivateAccountPage['"]/);
    expect(routerSrc).not.toMatch(/lazy\([^)]*ResetPasswordPage/);
    expect(routerSrc).not.toMatch(/lazy\([^)]*ActivateAccountPage/);
  });

  it('api/client.ts verifies reset tokens via POST (never GET query string) and index.html has zero inline executable scripts', () => {
    const clientSrc = fs.readFileSync(path.join(WEB_ROOT, 'src/api/client.ts'), 'utf8');
    expect(clientSrc).toMatch(/verifyResetToken[\s\S]{0,200}'\/auth\/verify-reset-token'[\s\S]{0,120}method:\s*'POST'/);

    const indexHtml = fs.readFileSync(path.join(WEB_ROOT, 'index.html'), 'utf8');
    // Only external src scripts or non-executable application/ld+json allowed — zero inline JS
    const inlineExecScripts = [
      ...indexHtml.matchAll(/<script(?![^>]*\bsrc=)(?![^>]*type=["']application\/ld\+json["'])[^>]*>([\s\S]*?)<\/script>/gi),
    ].filter((m) => m[1].trim().length > 0);
    expect(inlineExecScripts).toHaveLength(0);
  });

  it('StripeDemoCheckoutPage validates external VNPay redirects fail-closed via toSafePaymentRedirectUrl', () => {
    const checkoutSrc = fs.readFileSync(path.join(WEB_ROOT, 'src/pages/StripeDemoCheckoutPage.tsx'), 'utf8');
    expect(checkoutSrc).toContain('toSafePaymentRedirectUrl');
  });

  it('.mcp.json (if present on disk) must NEVER contain a plaintext Context7 API key', () => {
    const mcpPath = path.join(REPO_ROOT, '.mcp.json');
    if (fs.existsSync(mcpPath)) {
      const raw = fs.readFileSync(mcpPath, 'utf8');
      expect(raw).not.toMatch(/ctx7sk-/i);
      expect(raw).toContain('${CONTEXT7_API_KEY}');
    }
  });
});
