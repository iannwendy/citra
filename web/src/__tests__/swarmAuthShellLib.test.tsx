import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, fireEvent, waitFor, act } from '@testing-library/react';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { I18nextProvider } from 'react-i18next';
import i18n from '@/i18n';
import {
  AuthContext,
  AuthProvider,
  useAuth,
  useDemoMode,
  resolveSafeAuthRedirect,
  buildAuthFunnelSearch,
  reportDemoMode,
  resetDemoModeCacheForTest,
  getStoredAuthToken,
} from '@/contexts/AuthContext';
import { ThemeProvider } from '@/contexts/ThemeContext';
import { ToastProvider } from '@/contexts/ToastContext';
import {
  VerificationProgressProvider,
  useVerificationProgress,
  BATCH_CONCURRENCY,
  batchTiming,
} from '@/contexts/VerificationProgressContext';
import { ProtectedRoute } from '@/components/ProtectedRoute';
import { AppLayout } from '@/components/AppLayout';
import {
  PasswordStrengthIndicator,
  isCommonWeakPassword,
} from '@/components/AuthSplitShell';
import { LoginPage } from '@/pages/LoginPage';
import { RegisterPage } from '@/pages/RegisterPage';
import { ActivateAccountPage } from '@/pages/ActivateAccountPage';
import { ForgotPasswordPage } from '@/pages/ForgotPasswordPage';
import { ResetPasswordPage } from '@/pages/ResetPasswordPage';
import { GoogleOnboardingModal } from '@/components/GoogleOnboardingModal';
import {
  getDocumentTitle,
  syncRobotsMeta,
  PublicRoute,
  HybridSandboxRoute,
} from '@/router';
import {
  lazyWithRetry,
  isOfflineChunkError,
  OfflineChunkLoadError,
} from '@/lib/lazyWithRetry';
import {
  normalizeVietnameseSearch,
  matchesVietnameseSearch,
  selectReportIssueSummary,
} from '@/lib/reportSelectors';
import {
  getMappingStatusDisplay,
  getFieldDisplayLabel,
  formatCisScore,
  getCisBand,
  formatUserError,
  sanitizeReasoningForDisplay,
} from '@/lib/academicTaxonomy';
import { sortEssays } from '@/lib/essaySort';
import { loadDashboardStats } from '@/hooks/useEssays';
import {
  api,
  parseContentDispositionFilename,
  type AnalysisReport,
  type EssaySummary,
  type PendingVerdict,
  type Verdict,
} from '@/api/client';
import { renderWithProviders, makeUser } from '@/test-utils';

function LocationEcho() {
  const loc = useLocation();
  return (
    <div data-testid="location-echo">
      {loc.pathname}
      {loc.search}
    </div>
  );
}

function makeVerdict(overrides: Partial<Verdict> = {}): Verdict {
  return {
    citation_id: 'cit-1',
    citation_raw: 'Vaswani et al. (2017)',
    mapping_status: 'matched',
    mapping_confidence: 1,
    label: 'verified',
    confidence: 0.99,
    reasoning: 'Matched',
    triggered_rules: [],
    mismatched_fields: [],
    matched_sources: [],
    is_overridden: false,
    ...overrides,
  };
}

function makeReport(overrides: Partial<AnalysisReport> = {}): AnalysisReport {
  return {
    essay_id: 101,
    filename: 'thesis.pdf',
    num_pages: 12,
    num_citations: 4,
    style_profile: {
      style: 'APA_LIKE',
      confidence: 0.9,
      apa_count: 4,
      ieee_count: 0,
      mixed_count: 0,
      features: {},
      ratios: {},
      explanation: '',
    },
    linking_summary: {
      matched: 4,
      missing_reference: 0,
      uncited_reference: 0,
      in_text_mismatch: 0,
      duplicate_reference: 0,
      ambiguous_mapping: 0,
      style_inconsistent: 0,
      unresolved: 0,
    },
    verdicts: [makeVerdict()],
    cis: {
      score: 92,
      components: {},
      weights_used: {},
      num_citations: 1,
      num_unresolved: 0,
      disclaimer: '',
    },
    disclaimer: '',
    ...overrides,
  };
}

describe('Stage A — Auth P0, Routing RC-1, Selectors, Taxonomy, Client, Shell & Auth Pages', () => {
  beforeEach(async () => {
    vi.restoreAllMocks();
    localStorage.clear();
    sessionStorage.clear();
    resetDemoModeCacheForTest();
    await i18n.changeLanguage('en');
  });

  afterEach(() => {
    resetDemoModeCacheForTest();
    document.body.style.overflow = '';
    vi.useRealTimers();
  });

  // ==========================================================================
  // 1. AuthContext P0 [EDGE-01], [EDGE-05], [AUTH-08], [AUTH-11], [Blind Spot #7]
  // ==========================================================================
  describe('AuthContext & ProtectedRoute lifecycle', () => {
    it('[EDGE-01] P0: expired JWT 401 on cold load clears loading state (never freezes on skeleton) and redirects with ?reason=expired', async () => {
      localStorage.setItem('token', 'expired-jwt-token');
      vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        new Response(JSON.stringify({ detail: 'Token expired' }), {
          status: 401,
          headers: { 'Content-Type': 'application/json' },
        }),
      );

      const qc = new QueryClient();
      render(
        <QueryClientProvider client={qc}>
          <I18nextProvider i18n={i18n}>
            <ThemeProvider>
              <ToastProvider>
                <AuthProvider>
                  <MemoryRouter initialEntries={['/dashboard']}>
                    <Routes>
                      <Route
                        path="/dashboard"
                        element={
                          <ProtectedRoute>
                            <div data-testid="protected-content">Dashboard</div>
                          </ProtectedRoute>
                        }
                      />
                      <Route path="/login" element={<LocationEcho />} />
                    </Routes>
                  </MemoryRouter>
                </AuthProvider>
              </ToastProvider>
            </ThemeProvider>
          </I18nextProvider>
        </QueryClientProvider>,
      );

      const echo = await screen.findByTestId('location-echo');
      expect(echo.textContent).toContain('/login');
      expect(echo.textContent).toContain('reason=expired');
      expect(echo.textContent).toContain('redirect=%2Fdashboard');
      expect(localStorage.getItem('token')).toBeNull();
    });

    it('[EDGE-05]: transient network failure on /auth/me does not wipe token or kick user out', async () => {
      localStorage.setItem('token', 'valid-token-offline');
      vi.spyOn(globalThis, 'fetch').mockRejectedValueOnce(new TypeError('Failed to fetch'));

      function Probe() {
        const { token, isLoading } = useAuth();
        return (
          <div data-testid="probe">
            {isLoading ? 'loading' : `ready:${token ?? 'none'}`}
          </div>
        );
      }

      render(
        <AuthProvider>
          <Probe />
        </AuthProvider>,
      );

      await waitFor(() =>
        expect(screen.getByTestId('probe').textContent).toBe('ready:valid-token-offline'),
      );
      expect(localStorage.getItem('token')).toBe('valid-token-offline');
    });

    it('[AUTH-08]: intentional logout navigates cleanly to /login without ?redirect= query param', async () => {
      const mockUser = makeUser('user', 'pro');
      localStorage.setItem('token', 'active-jwt');
      vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
        const url = String(input);
        if (url.includes('/auth/me')) {
          return new Response(JSON.stringify(mockUser), {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
          });
        }
        return new Response(JSON.stringify({ ok: true }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      });

      function DashWithLogout() {
        const { logout } = useAuth();
        return (
          <button
            type="button"
            data-testid="do-logout"
            onClick={() => void logout()}
          >
            Logout
          </button>
        );
      }

      const qc = new QueryClient();
      render(
        <QueryClientProvider client={qc}>
          <I18nextProvider i18n={i18n}>
            <ThemeProvider>
              <ToastProvider>
                <AuthProvider>
                  <MemoryRouter initialEntries={['/dashboard']}>
                    <Routes>
                      <Route
                        path="/dashboard"
                        element={
                          <ProtectedRoute>
                            <DashWithLogout />
                          </ProtectedRoute>
                        }
                      />
                      <Route path="/login" element={<LocationEcho />} />
                    </Routes>
                  </MemoryRouter>
                </AuthProvider>
              </ToastProvider>
            </ThemeProvider>
          </I18nextProvider>
        </QueryClientProvider>,
      );

      const logoutBtn = await screen.findByTestId('do-logout');
      fireEvent.click(logoutBtn);

      const echo = await screen.findByTestId('location-echo');
      expect(echo.textContent).toBe('/login');
      expect(echo.textContent).not.toContain('redirect=');
      expect(echo.textContent).not.toContain('reason=expired');
    });

    it('[AUTH-11] & [Blind Spot #7]: sessionStorage login & cross-tab storage removal dispatches citra:session-changed', async () => {
      const mockUser = makeUser('user', 'pro');
      vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        new Response(
          JSON.stringify({ token: 'session-only-jwt', user: mockUser }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        ),
      );

      const sessionChangedEvents: CustomEvent[] = [];
      const listener = (ev: Event) => sessionChangedEvents.push(ev as CustomEvent);
      window.addEventListener('citra:session-changed', listener);

      function Harness() {
        const { login, user } = useAuth();
        return (
          <div>
            <button
              type="button"
              data-testid="login-ephemeral"
              onClick={() => void login('student', 'pass1234', { rememberMe: false })}
            >
              Login
            </button>
            <span data-testid="whoami">{user?.username ?? 'guest'}</span>
          </div>
        );
      }

      render(
        <AuthProvider>
          <Harness />
        </AuthProvider>,
      );

      fireEvent.click(screen.getByTestId('login-ephemeral'));
      await waitFor(() =>
        expect(screen.getByTestId('whoami').textContent).toBe(mockUser.username),
      );
      expect(sessionStorage.getItem('token')).toBe('session-only-jwt');
      expect(localStorage.getItem('token')).toBeNull();
      expect(getStoredAuthToken()).toBe('session-only-jwt');

      // Simulate token removal in another tab
      act(() => {
        window.dispatchEvent(
          new StorageEvent('storage', {
            key: 'token',
            oldValue: 'old',
            newValue: null,
          }),
        );
      });

      await waitFor(() =>
        expect(screen.getByTestId('whoami').textContent).toBe('guest'),
      );
      expect(sessionChangedEvents.length).toBeGreaterThanOrEqual(2);
      window.removeEventListener('citra:session-changed', listener);
    });
  });

  // ==========================================================================
  // 2. Routing RC-1, Offline Chunk Guard [EDGE-03], Title/Canonical [A11Y-12/ROUTE-02]
  // ==========================================================================
  describe('Routing helpers, offline lazyWithRetry, document titles & canonical meta', () => {
    it('[RC-1] / [PRICING-01]: resolveSafeAuthRedirect preserves ?redirect= and ?plan=&billing= while blocking open redirects', () => {
      expect(
        resolveSafeAuthRedirect(new URLSearchParams('redirect=%2Fverification%2Freport%2F42')),
      ).toBe('/verification/report/42');
      expect(
        resolveSafeAuthRedirect(new URLSearchParams('plan=pro&billing=annual')),
      ).toBe('/billing/checkout?plan=pro&billing=annual');
      expect(
        resolveSafeAuthRedirect(new URLSearchParams('plan=ultra&billing=monthly')),
      ).toBe('/billing/checkout?plan=ultra&billing=monthly');
      expect(
        resolveSafeAuthRedirect(new URLSearchParams('plan=basic')),
      ).toBe('/upload');
      expect(
        resolveSafeAuthRedirect(new URLSearchParams('redirect=https%3A%2F%2Fevil.com')),
      ).toBeNull();
      expect(
        resolveSafeAuthRedirect(new URLSearchParams('redirect=%2Flogin')),
      ).toBeNull();
    });

    it('[EDGE-03]: lazyWithRetry throws OfflineChunkLoadError without reloading when navigator.onLine is false', async () => {
      const onlineDescriptor = Object.getOwnPropertyDescriptor(navigator, 'onLine');
      Object.defineProperty(navigator, 'onLine', {
        configurable: true,
        get: () => false,
      });

      const LazyComp = lazyWithRetry(
        () => Promise.reject(new TypeError('Failed to fetch dynamically imported module')),
        1,
      );
      // Invoke the internal lazy payload loader
      const initFn = (LazyComp as unknown as { _init: (p: unknown) => unknown; _payload: unknown });
      try {
        await expect(
          (initFn._payload as { _result: () => Promise<unknown> })._result(),
        ).rejects.toBeInstanceOf(OfflineChunkLoadError);
      } finally {
        if (onlineDescriptor) {
          Object.defineProperty(navigator, 'onLine', onlineDescriptor);
        } else {
          Object.defineProperty(navigator, 'onLine', {
            configurable: true,
            get: () => true,
          });
        }
      }
      expect(isOfflineChunkError(new OfflineChunkLoadError())).toBe(true);
      expect(isOfflineChunkError(new Error('Other'))).toBe(false);
    });

    it('[A11Y-12] & [ROUTE-02]: getDocumentTitle reflects ?view= tabs & legacy paths; syncRobotsMeta strips canonical on noindex', () => {
      expect(getDocumentTitle('/verification/report/5', 'en', '?view=document')).toContain(
        'Document Inspector',
      );
      expect(getDocumentTitle('/verification/report/5', 'vi', '?view=consistency')).toContain(
        'Nhất quán',
      );
      expect(getDocumentTitle('/verification/report/5', 'en', '?view=graph')).toContain(
        'Citation Graph',
      );
      expect(getDocumentTitle('/admin/system', 'vi')).toContain('Tình trạng hệ thống');
      expect(getDocumentTitle('/home', 'en')).toContain('CITRA');
      expect(getDocumentTitle('/sanbox', 'en')).toContain('Live Sandbox');

      // syncRobotsMeta adds canonical on public indexable route, strips it on private route
      syncRobotsMeta('/pricing');
      expect(document.head.querySelector('link[rel="canonical"]')).not.toBeNull();
      syncRobotsMeta('/dashboard');
      expect(document.head.querySelector('link[rel="canonical"]')).toBeNull();
      expect(
        document.head.querySelector('meta[name="robots"]')?.getAttribute('content'),
      ).toContain('noindex');
    });

    it('[RC-1] & Decision #2: PublicRoute honors ?redirect= and ?plan=&billing=, and HybridSandboxRoute renders guest PublicSandboxShell without /login redirect', async () => {
      const user = makeUser('user', 'pro');

      const { unmount: u1 } = renderWithProviders(
        <Routes>
          <Route
            path="/login"
            element={
              <PublicRoute>
                <div>Login Form</div>
              </PublicRoute>
            }
          />
          <Route path="/verification/report/:id" element={<LocationEcho />} />
          <Route path="/dashboard" element={<LocationEcho />} />
        </Routes>,
        { user, initialRoute: '/login?redirect=%2Fverification%2Freport%2F42' },
      );
      expect(screen.getByTestId('location-echo').textContent).toBe('/verification/report/42');
      u1();

      const { unmount: u2 } = renderWithProviders(
        <Routes>
          <Route
            path="/login"
            element={
              <PublicRoute>
                <div>Login Form</div>
              </PublicRoute>
            }
          />
          <Route path="/billing/checkout" element={<LocationEcho />} />
          <Route path="/dashboard" element={<LocationEcho />} />
        </Routes>,
        { user, initialRoute: '/login?plan=pro&billing=monthly' },
      );
      expect(screen.getByTestId('location-echo').textContent).toBe(
        '/billing/checkout?plan=pro&billing=monthly',
      );
      u2();

      // Unauthenticated guest visiting /sandbox gets PublicSandboxShell (no /login redirect!)
      renderWithProviders(
        <Routes>
          <Route path="/sandbox" element={<HybridSandboxRoute />} />
          <Route path="/login" element={<LocationEcho />} />
        </Routes>,
        { user: null, initialRoute: '/sandbox' },
      );
      expect(screen.getByTestId('public-sandbox-shell')).toBeDefined();
      expect(screen.queryByTestId('location-echo')).toBeNull();
    });
  });

  // ==========================================================================
  // 3. reportSelectors, academicTaxonomy, essaySort, client, useEssays, Batch Context
  // ==========================================================================
  describe('Canonical selectors, NFD Vietnamese search, VI error taxonomy, API client & hooks', () => {
    it('[HIST-01]: normalizeVietnameseSearch matches macOS NFD filenames against NFC and unaccented queries', () => {
      const macNfd = 'Le\u0302 Anh Cu\u031bo\u031bng - Lua\u0323\u0302n va\u0306n.pdf';
      const winNfc = 'Lê Anh Cường';
      expect(normalizeVietnameseSearch(macNfd)).toContain('le anh cuong');
      expect(matchesVietnameseSearch(macNfd, winNfc)).toBe(true);
      expect(matchesVietnameseSearch(macNfd, 'le anh cuong')).toBe(true);
      expect(matchesVietnameseSearch('Đỗ Minh Quân.docx', 'do minh quan')).toBe(true);
    });

    it('[RC-4]: selectReportIssueSummary cleanly separates sourceIssues, brokenLinks, linkingIssues and blocks false clean badges on unscannable/0-citation reports', () => {
      const report = makeReport({
        verdicts: [
          makeVerdict({ citation_id: '1', label: 'verified', mapping_status: 'matched' }),
          makeVerdict({
            citation_id: '2',
            label: 'metadata_error',
            mapping_status: 'in_text_mismatch',
            citation_raw: 'Devlin (2021)',
          }),
          makeVerdict({
            citation_id: '3',
            label: 'verified',
            mapping_status: 'matched',
            url_status: 'dead_link',
          }),
          makeVerdict({
            citation_id: '4',
            label: 'resource',
            mapping_status: 'unresolved',
            citation_raw: 'https://example.org/doc',
          }),
        ],
        extracted_citations: [
          {
            id: 90,
            raw_text: '(Ghost, 2025)',
            citation_type: 'in_text',
            style: 'APA',
            authors: ['Ghost'],
            page_num: 2,
            confidence: 0.9,
            mapping_status: 'missing_reference',
          },
        ],
        references: [
          {
            id: 91,
            reference_id: 'ref-uncited',
            raw_text: 'Uncited Ref (2020)',
            citation_type: 'reference_list',
            style: 'APA',
            authors: ['Uncited'],
            page_num: 12,
            confidence: 0.9,
            cited_in_text_count: 0,
            mapping_status: 'uncited_reference',
          },
        ],
      });

      const summary = selectReportIssueSummary(report);
      expect(summary.sourceIssuesCount).toBe(1);
      expect(summary.brokenLinksCount).toBe(1);
      expect(summary.linkingIssuesCount).toBe(4); // 2 in verdicts + 1 extra orphan + 1 extra uncited
      expect(summary.totalActionableCount).toBe(5); // 3 actionable verdicts + 2 extra linking issues
      expect(summary.isCleanConsistency).toBe(false);

      // Scanned PDF with 0 citations NEVER gets isCleanConsistency = true
      const scanned = makeReport({
        verdicts: [],
        num_citations: 0,
        extracted_citations: [],
        references: [],
        document_diagnostics: {
          is_scanned_pdf: true,
          scanned_pages_count: 10,
          total_extractable_chars: 0,
          avg_chars_per_page: 0,
        },
      });
      const scannedSummary = selectReportIssueSummary(scanned);
      expect(scannedSummary.isUnscannable).toBe(true);
      expect(scannedSummary.hasZeroCitations).toBe(true);
      expect(scannedSummary.isCleanConsistency).toBe(false);
    });

    it('[REPORT-01/03], [I18N-02/09], [HIST-06], [DASH-05], [UPLOAD-03]: taxonomy updates and VI error translations work cleanly', () => {
      expect(getMappingStatusDisplay('unresolved', 'en').label).toBe('Link Unmatched');
      expect(getMappingStatusDisplay('unresolved', 'vi').label).toBe('Chưa nối trong bài');
      expect(getFieldDisplayLabel('content', 'vi')).toBe('nội dung trích dẫn');
      expect(sanitizeReasoningForDisplay('Sai thông tin content trong bài', 'vi')).not.toContain(
        'thông tin content',
      );

      expect(formatCisScore(87.2, 'vi')).toBe('87,2 / 100');
      expect(formatCisScore(87.2, 'en')).toBe('87.2 / 100');
      expect(getCisBand(84.96, 'en').key).toBe('excellent');
      expect(getCisBand(78, 'en').badgeClass).toContain('sky');

      // [UPLOAD-03] 429 HTML response maps to explicit rate-limit notice before HTML strip
      expect(
        formatUserError('API 429: <html><body>429 Too Many Requests</body></html>', 'vi'),
      ).toContain('quá nhanh');
      expect(
        formatUserError('API 429: <html><body>429 Too Many Requests</body></html>', 'en'),
      ).toContain('Too many requests');

      // [I18N-02] Newly added backend FastAPI error translations
      expect(formatUserError('DEMO_ACTION_RESTRICTED: blocked', 'vi')).toContain('Demo');
      expect(formatUserError('API 410: Share token has been revoked', 'vi')).toContain('thu hồi');
      expect(formatUserError('API 400: Invalid password reset token.', 'vi')).toContain(
        'đặt lại mật khẩu',
      );
      expect(formatUserError('API 400: Uploaded document file is empty', 'vi')).toContain('trống');
      expect(formatUserError('API 409: Class name already exists', 'vi')).toContain('Tên lớp học');
      expect(
        formatUserError('API 400: This password is too common. Please choose a stronger password.', 'vi'),
      ).toContain('quá phổ biến');
    });

    it('[HIST-05] & [DASH-01]: essaySort uses parseDateSafe and loadDashboardStats excludes incomplete_metadata & rounds', async () => {
      const list: EssaySummary[] = [
        { id: 1, filename: 'older.pdf', num_pages: 5, uploaded_at: '2026-10-01 08:00:00', user_id: 1 },
        { id: 2, filename: 'newer.pdf', num_pages: 5, uploaded_at: '2026-10-01T09:00:00Z', user_id: 1 },
      ];
      expect(sortEssays(list, 'date_desc').map((e) => e.id)).toEqual([2, 1]);

      vi.spyOn(api, 'getEssayStats').mockResolvedValue({
        total_essays: 10,
        total_citations: 100,
        verified: 86,
        metadata_error: 14,
        suspected_hallucination: 0,
        unresolved: 0,
        resource: 0,
        incomplete_metadata: 10, // sub-flag, must NOT inflate denominator from 100 to 110!
      });
      const stats = await loadDashboardStats([]);
      expect(stats.verified_rate).toBe(86);
    });

    it('[API-05/07] & [AUTH-11]: api client parses 422 arrays + error_code, reads sessionStorage token, and exposes new endpoints', async () => {
      sessionStorage.setItem('token', 'sess-tok-123');
      const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
        const url = String(input);
        if (url.includes('/essays/12/share') && init?.method === 'DELETE') {
          return new Response(
            JSON.stringify({ status: 'revoked', essay_id: 12, revoked_count: 1 }),
            { status: 200, headers: { 'Content-Type': 'application/json' } },
          );
        }
        if (url.includes('/essays/12/verdicts/99/revert')) {
          return new Response(JSON.stringify(makeVerdict({ citation_id: '99' })), {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
          });
        }
        if (url.includes('/audit/security-events')) {
          return new Response(JSON.stringify([]), {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
          });
        }
        if (url.includes('/essays/sandbox/public-verify')) {
          return new Response(
            JSON.stringify({
              elapsed_seconds: 0.4,
              total: 1,
              summary: {
                verified: 1,
                metadata_error: 0,
                suspected_hallucination: 0,
                layer1_linking_issues: 0,
              },
              results: [],
            }),
            { status: 200, headers: { 'Content-Type': 'application/json' } },
          );
        }
        return new Response(
          JSON.stringify({
            detail: [{ loc: ['body', 'email'], msg: 'value is not a valid email address' }],
            error_code: 'VALIDATION_ERROR',
          }),
          { status: 422, headers: { 'Content-Type': 'application/json' } },
        );
      });

      const revoked = await api.revokeShareLink(12);
      expect(revoked.revoked_count).toBe(1);
      expect(
        (fetchSpy.mock.calls[0]?.[1]?.headers as Record<string, string>)?.Authorization,
      ).toBe('Bearer sess-tok-123');

      await api.revertVerdict(12, 99, 'Undo');
      await api.getSecurityEvents({ limit: 20, event_type: 'login' });
      const pubRes = await api.publicVerifySandbox({ references_text: 'Vaswani (2017)' });
      expect(pubRes.total).toBe(1);

      await expect(api.listUsers()).rejects.toThrow('email: value is not a valid email address');
    });

    it('[Blind Spot #2/#7] & [BATCH-09]: BATCH_CONCURRENCY is 2 and citra:session-changed purges batch state immediately', async () => {
      expect(BATCH_CONCURRENCY).toBe(2);
      const prevInterval = batchTiming.pollIntervalMs;
      batchTiming.pollIntervalMs = 0;

      function BatchProbe() {
        const { batchFiles, addBatchFiles } = useVerificationProgress();
        return (
          <div>
            <button
              type="button"
              data-testid="add-batch-file"
              onClick={() =>
                addBatchFiles([new File(['%PDF-1.4'], 'paper.pdf', { type: 'application/pdf' })])
              }
            >
              Add
            </button>
            <span data-testid="batch-count">{batchFiles.length}</span>
          </div>
        );
      }

      try {
        renderWithProviders(
          <VerificationProgressProvider>
            <BatchProbe />
          </VerificationProgressProvider>,
          { user: makeUser('user', 'pro') },
        );

        fireEvent.click(screen.getByTestId('add-batch-file'));
        expect(screen.getByTestId('batch-count').textContent).toBe('1');

        act(() => {
          window.dispatchEvent(new CustomEvent('citra:session-changed'));
        });
        await waitFor(() =>
          expect(screen.getByTestId('batch-count').textContent).toBe('0'),
        );
      } finally {
        batchTiming.pollIntervalMs = prevInterval;
      }
    });
  });

  // ==========================================================================
  // 4. AppLayout & Auth Pages (Decision #1, [AUTH-03..11], [RESP-05/09], [DASH-07], [EDGE-09])
  // ==========================================================================
  describe('AppLayout & Auth Pages hardening', () => {
    it('[DASH-07] & [RESP-05/09] & [PERF-08]: AppLayout omits Public Demo confidential banner, locks mobile scroll, opens Help via ?, and omits 100% bar on Unlimited', async () => {
      reportDemoMode(true);
      renderWithProviders(
        <AppLayout>
          <div>Workspace Body</div>
        </AppLayout>,
        { user: makeUser('admin', 'ultra') },
      );

      // Public Demo confidential warning banner removed
      expect(screen.queryByTestId('app-public-demo-banner')).toBeNull();
      expect(document.body.textContent).not.toContain(
        'Public Demo — Do not upload confidential theses',
      );

      // <main> has min-h-[calc(100dvh-4rem)] ([PERF-08])
      const mainEl = document.getElementById('main-content');
      expect(mainEl?.className).toContain('min-h-[calc(100dvh-4rem)]');

      // Mobile touch targets >= 44px ([RESP-09])
      const openBtn = screen.getByRole('button', { name: 'Open navigation menu' });
      const closeBtn = screen.getByTestId('mobile-sidebar-close-btn');
      expect(openBtn.className).toContain('min-h-[44px]');
      expect(closeBtn.className).toContain('min-h-[44px]');

      // Mobile drawer scroll-lock & aria-modal ([RESP-05])
      fireEvent.click(openBtn);
      expect(document.body.style.overflow).toBe('hidden');
      const sidebar = screen.getByTestId('app-sidebar');
      expect(sidebar.getAttribute('aria-modal')).toBe('true');
      fireEvent.click(closeBtn);
      expect(document.body.style.overflow).toBe('');

      // Unlimited account omits 100%-filled quota bar ([DASH-07])
      fireEvent.click(screen.getByTestId('sidebar-account-trigger'));
      expect(screen.queryByTestId('account-popover-quota-bar')).toBeNull();
      fireEvent.click(screen.getByTestId('sidebar-account-trigger'));

      // `?` keyboard shortcut opens HelpModal ([DASH-07])
      fireEvent.keyDown(window, { key: '?' });
      expect(await screen.findByRole('dialog')).toBeDefined();
    });

    it('[AUTH-03/04/05/09/11] & [EDGE-09]: LoginPage renders <h1>/<main>, omits Public Demo confidential banner, preserves proper Tab order, live EN<->VI errors, non-red ACCOUNT_NOT_ACTIVATED, rememberMe, and double-submit guard', async () => {
      reportDemoMode(true);
      let resolveLogin!: () => void;
      const loginMock = vi.fn().mockImplementation(
        () => new Promise<void>((resolve) => { resolveLogin = resolve; }),
      );

      renderWithProviders(<LoginPage />, {
        initialRoute: '/login?reason=expired',
        authOverrides: { login: loginMock },
      });

      // Semantic <h1> and <main> ([AUTH-05])
      expect(screen.getByRole('heading', { level: 1 })).toBeDefined();
      expect(document.querySelector('main#auth-main')).not.toBeNull();
      expect(document.querySelector('a[href="#auth-main"]')).not.toBeNull();

      // Public Demo confidential warning banner removed; no contradictory "Private & Secure" copy ([SEC-01])
      expect(screen.queryByTestId('login-public-demo-banner')).toBeNull();
      expect(document.body.textContent).not.toContain(
        'Public Demo — Do not upload confidential theses',
      );
      expect(document.body.textContent).not.toContain('Private & Secure');
      expect(screen.getByTestId('login-session-expired-banner')).toBeDefined();

      // Tab order: #username -> #password -> Forgot password link ([AUTH-03])
      const usernameInput = document.getElementById('username') as HTMLInputElement;
      const passwordInput = document.getElementById('password') as HTMLInputElement;
      const forgotLink = screen.getByRole('link', { name: /forgot password/i });
      expect(
        passwordInput.compareDocumentPosition(forgotLink) & Node.DOCUMENT_POSITION_FOLLOWING,
      ).toBeTruthy();

      // Live EN <-> VI error re-translation ([AUTH-04])
      const submitBtn = screen.getByRole('button', { name: /sign in/i });
      fireEvent.click(submitBtn);
      expect(document.getElementById('login-form-error')?.textContent).toContain('email');
      await act(async () => {
        await i18n.changeLanguage('vi');
      });
      expect(document.getElementById('login-form-error')?.textContent).toContain('Vui lòng');
      await act(async () => {
        await i18n.changeLanguage('en');
      });

      // Uncheck lab-safe rememberMe ([AUTH-11]) + same-frame double submit guard ([EDGE-09])
      const rememberCheckbox = screen.getByTestId('login-remember-me') as HTMLInputElement;
      expect(rememberCheckbox.checked).toBe(true);
      fireEvent.click(rememberCheckbox);
      expect(rememberCheckbox.checked).toBe(false);

      fireEvent.change(usernameInput, { target: { value: 'student' } });
      fireEvent.change(passwordInput, { target: { value: 'secret123' } });
      const form = usernameInput.closest('form')!;
      fireEvent.submit(form);
      fireEvent.submit(form); // Same-frame double submit blocked by ref!
      expect(loginMock).toHaveBeenCalledTimes(1);
      expect(loginMock).toHaveBeenCalledWith('student', 'secret123', { rememberMe: false });
      await act(async () => {
        resolveLogin();
      });
    });

    it('[AUTH-09]: ACCOUNT_NOT_ACTIVATED keeps login inputs non-red', async () => {
      const loginMock = vi
        .fn()
        .mockRejectedValue(new Error('ACCOUNT_NOT_ACTIVATED: Please check your email'));
      renderWithProviders(<LoginPage />, { authOverrides: { login: loginMock } });

      fireEvent.change(document.getElementById('username')!, {
        target: { value: 'unactivated_user' },
      });
      fireEvent.change(document.getElementById('password')!, {
        target: { value: 'ValidPass123!' },
      });
      fireEvent.submit(document.getElementById('username')!.closest('form')!);

      await waitFor(() =>
        expect(document.getElementById('login-form-error')).not.toBeNull(),
      );
      expect(document.getElementById('username')?.getAttribute('aria-invalid')).toBe('false');
      expect(document.getElementById('password')?.getAttribute('aria-invalid')).toBe('false');
    });

    it('[AUTH-06]: PasswordStrengthIndicator flags backend common passwords as Weak', () => {
      expect(isCommonWeakPassword('password123')).toBe(true);
      expect(isCommonWeakPassword('citra2026')).toBe(true);
      expect(isCommonWeakPassword('Str0ng!Academic#2026')).toBe(false);

      render(
        <I18nextProvider i18n={i18n}>
          <PasswordStrengthIndicator password="password123" confirmPassword="password123" />
        </I18nextProvider>,
      );
      expect(screen.getByTestId('password-common-warning')).toBeDefined();
      expect(screen.getByTestId('password-strength-label').textContent).toMatch(/weak/i);
      const rules = screen.getAllByTestId('password-strength-rule');
      expect(rules.some((el) => el.getAttribute('data-met') === 'false')).toBe(true);
    });

    it('[AUTH-06]: RegisterPage, ResetPasswordPage, and GoogleOnboardingModal reject common weak passwords client-side without firing API calls', async () => {
      const registerSpy = vi.spyOn(api, 'register');
      const { unmount: uReg } = renderWithProviders(<RegisterPage />, {
        initialRoute: '/register',
      });
      fireEvent.change(document.getElementById('full_name')!, { target: { value: 'Student' } });
      fireEvent.change(document.getElementById('email')!, { target: { value: 's@tdtu.edu.vn' } });
      fireEvent.change(document.getElementById('username')!, { target: { value: 'student_01' } });
      fireEvent.change(document.getElementById('password')!, { target: { value: 'password123' } });
      fireEvent.change(document.getElementById('confirm_password')!, { target: { value: 'password123' } });
      fireEvent.click(screen.getByTestId('register-privacy-consent-checkbox'));
      fireEvent.submit(document.getElementById('email')!.closest('form')!);
      expect(document.getElementById('register-form-error')?.textContent).toContain('too common');
      expect(registerSpy).not.toHaveBeenCalled();
      uReg();

      vi.spyOn(api, 'verifyResetToken').mockResolvedValue({
        valid: true,
        username: 'student_01',
        email: 's@tdtu.edu.vn',
        message: 'ok',
      });
      const resetSpy = vi.spyOn(api, 'resetPassword');
      const { unmount: uReset } = renderWithProviders(<ResetPasswordPage />, {
        initialRoute: '/reset-password?token=valid-reset-tok',
      });
      await waitFor(() => expect(document.getElementById('new_password')).not.toBeNull());
      fireEvent.change(document.getElementById('new_password')!, { target: { value: 'password123' } });
      fireEvent.change(document.getElementById('confirm_new_password')!, { target: { value: 'password123' } });
      fireEvent.submit(document.getElementById('new_password')!.closest('form')!);
      expect(document.getElementById('reset-form-error')?.textContent).toContain('too common');
      expect(resetSpy).not.toHaveBeenCalled();
      uReset();

      const updateMeSpy = vi.spyOn(api, 'updateMe');
      const onboardingUser = {
        ...makeUser('user', 'basic'),
        needs_onboarding: true,
        privacy_consented_at: '2026-01-01T00:00:00Z',
      };
      renderWithProviders(<GoogleOnboardingModal />, {
        user: onboardingUser,
        initialRoute: '/dashboard',
      });
      await waitFor(() => expect(document.getElementById('onboarding-new-password')).not.toBeNull());
      const onbPw = document.getElementById('onboarding-new-password') as HTMLInputElement;
      const onbConfirm = document.getElementById('onboarding-confirm-password') as HTMLInputElement;
      fireEvent.change(onbPw, { target: { value: 'password123' } });
      fireEvent.change(onbConfirm, { target: { value: 'password123' } });
      fireEvent.submit(onbPw.closest('form')!);
      expect(screen.getByText(/too common/i)).toBeDefined();
      expect(updateMeSpy).not.toHaveBeenCalled();
    });

    it('[EDGE-05], [AUTH-01], & Stage B API parity: LoginPage clears sessionExpired on mount, preserves funnel params across Login <-> Register, and client supports listPendingReviews(status), listUsers(limit/offset), & getAuthConfig fallback', async () => {
      // 1. LoginPage calls clearSessionExpired on mount + preserves funnel search to /register
      const clearExpiredMock = vi.fn();
      const qc = new QueryClient();
      const { unmount: uLogin } = render(
        <QueryClientProvider client={qc}>
          <I18nextProvider i18n={i18n}>
            <ThemeProvider>
              <ToastProvider>
                <AuthContext.Provider
                  value={{
                    user: null,
                    token: null,
                    isAdmin: false,
                    isLoading: false,
                    login: vi.fn(),
                    logout: vi.fn(),
                    refreshUser: vi.fn(),
                    sessionExpired: true,
                    clearSessionExpired: clearExpiredMock,
                  }}
                >
                  <MemoryRouter initialEntries={['/login?plan=pro&billing=annual&reason=expired']}>
                    <LoginPage />
                  </MemoryRouter>
                </AuthContext.Provider>
              </ToastProvider>
            </ThemeProvider>
          </I18nextProvider>
        </QueryClientProvider>,
      );
      expect(clearExpiredMock).toHaveBeenCalledTimes(1);
      const createAccountLink = screen.getByRole('link', { name: /create account/i });
      expect(createAccountLink.getAttribute('href')).toBe('/register?plan=pro&billing=annual');
      uLogin();

      // 2. RegisterPage preserves ?redirect= back to /login
      const { unmount: uReg } = renderWithProviders(<RegisterPage />, {
        initialRoute: '/register?redirect=%2Fverification%2Freport%2F7',
      });
      const signInLink = screen.getByRole('link', { name: /sign in/i });
      expect(signInLink.getAttribute('href')).toBe('/login?redirect=%2Fverification%2Freport%2F7');
      expect(buildAuthFunnelSearch(new URLSearchParams('plan=ultra&billing=monthly&foo=bar'))).toBe(
        '?plan=ultra&billing=monthly',
      );
      uReg();

      // 3. Stage B API client query params: listPendingReviews(status/limit/offset) & listUsers(limit/offset)
      const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async () =>
        new Response(JSON.stringify([]), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
      );
      await api.listPendingReviews(7, { status: 'resolved', limit: 20, offset: 5 });
      await api.listUsers({ limit: 50, offset: 10 });
      expect(String(fetchSpy.mock.calls[0]?.[0])).toBe(
        '/api/teacher/classes/7/pending-reviews?status=resolved&limit=20&offset=5',
      );
      expect(String(fetchSpy.mock.calls[1]?.[0])).toBe('/api/users?limit=50&offset=10');

      // 4. useDemoMode falls back cleanly to api.getAuthConfig() when api.getHealth() fails
      vi.restoreAllMocks();
      resetDemoModeCacheForTest(null);
      vi.spyOn(api, 'getHealth').mockRejectedValue(new Error('offline'));
      vi.spyOn(api, 'getAuthConfig').mockResolvedValue({ demo_mode: true });
      function DemoProbe() {
        const isDemo = useDemoMode();
        return <span data-testid="demo-probe">{isDemo ? 'demo' : 'prod'}</span>;
      }
      render(<DemoProbe />);
      await waitFor(() =>
        expect(screen.getByTestId('demo-probe').textContent).toBe('demo'),
      );
    });

    it('[AUTH-07]: ActivateAccountPage resend form has explicit label, noValidate, empty validation, and 60s cooldown', async () => {
      vi.spyOn(api, 'resendActivation').mockResolvedValue({ message: 'Sent' });
      renderWithProviders(<ActivateAccountPage />, {
        initialRoute: '/activate-account',
      });

      expect(screen.getByRole('heading', { level: 1 })).toBeDefined();
      const input = document.getElementById('activate-resend-identifier') as HTMLInputElement;
      expect(input).not.toBeNull();
      const label = document.querySelector('label[for="activate-resend-identifier"]');
      expect(label).not.toBeNull();
      const form = input.closest('form') as HTMLFormElement;
      expect(form.noValidate).toBe(true);

      // Submit empty -> marks invalid
      fireEvent.submit(form);
      expect(input.getAttribute('aria-invalid')).toBe('true');

      // Submit valid -> enters 60s cooldown
      fireEvent.change(input, { target: { value: 'student@tdtu.edu.vn' } });
      fireEvent.submit(form);
      await waitFor(() =>
        expect(screen.getByRole('button', { name: /60s/i })).toBeDefined(),
      );
    });

    it('[AUTH-10] & [AUTH-05]: RegisterPage, ForgotPasswordPage & ResetPasswordPage expose semantic <h1> and Register check-email preserves lowercase @username + change-email recovery', async () => {
      vi.spyOn(api, 'register').mockResolvedValue({
        message: 'Created',
        username: 'minh_nguyen',
        email: 'minh@tdtu.edu.vn',
        requires_activation: true,
        email_sent: true,
      });

      const { unmount } = renderWithProviders(<RegisterPage />, {
        initialRoute: '/register',
      });
      expect(screen.getByRole('heading', { level: 1 })).toBeDefined();

      fireEvent.change(document.getElementById('full_name')!, { target: { value: 'Minh Nguyen' } });
      fireEvent.change(document.getElementById('email')!, { target: { value: 'minh@tdtu.edu.vn' } });
      fireEvent.change(document.getElementById('username')!, { target: { value: 'minh_nguyen' } });
      fireEvent.change(document.getElementById('password')!, { target: { value: 'Str0ng!Pass2026' } });
      fireEvent.change(document.getElementById('confirm_password')!, { target: { value: 'Str0ng!Pass2026' } });
      fireEvent.click(screen.getByTestId('register-privacy-consent-checkbox'));
      fireEvent.submit(document.getElementById('email')!.closest('form')!);

      const handleEl = await screen.findByTestId('register-confirm-username');
      expect(handleEl.textContent).toBe('@minh_nguyen');
      expect(handleEl.className).not.toContain('uppercase');

      // Click "Use a different email" -> returns to editable form
      fireEvent.click(screen.getByTestId('register-change-email-btn'));
      expect(document.getElementById('email')).not.toBeNull();
      unmount();

      const { unmount: uForgot } = renderWithProviders(<ForgotPasswordPage />, {
        initialRoute: '/forgot-password',
      });
      expect(screen.getByRole('heading', { level: 1 })).toBeDefined();
      uForgot();

      renderWithProviders(<ResetPasswordPage />, {
        initialRoute: '/reset-password',
      });
      expect(screen.getByRole('heading', { level: 1 })).toBeDefined();
    });

    it('[SEAM-01..05]: RFC 5987 Vietnamese download filenames, PendingVerdict override fields, getShareStatus, listAuditLog(new_label), and publicVerifySandbox contract', async () => {
      // 1. [SEAM-01] RFC 5987 filename*=UTF-8'' preferred over ASCII fallback
      const viName = 'Luận văn tốt nghiệp.report.pdf';
      const header = `attachment; filename="Luan_van_tot_nghiep.report.pdf"; filename*=UTF-8''${encodeURIComponent(viName)}`;
      expect(parseContentDispositionFilename(header)).toBe(viName);
      expect(
        parseContentDispositionFilename('attachment; filename="fallback_only.csv"'),
      ).toBe('fallback_only.csv');
      expect(
        parseContentDispositionFilename(
          'attachment; filename="safe_ascii.pdf"; filename*=UTF-8\'\'%E0%A4%A',
        ),
      ).toBe('safe_ascii.pdf');
      expect(parseContentDispositionFilename('')).toBeNull();

      // End-to-end api.downloadReportFile applies decoded RFC 5987 filename to link.download
      const createObjectUrlMock = vi.fn(() => 'blob:mock-vi-report');
      const revokeObjectUrlMock = vi.fn();
      const origCreate = window.URL.createObjectURL;
      const origRevoke = window.URL.revokeObjectURL;
      window.URL.createObjectURL = createObjectUrlMock;
      window.URL.revokeObjectURL = revokeObjectUrlMock;
      const clickedDownloads: string[] = [];
      const origCreateElement = document.createElement.bind(document);
      vi.spyOn(document, 'createElement').mockImplementation(((tagName: string) => {
        const el = origCreateElement(tagName);
        if (tagName.toLowerCase() === 'a') {
          vi.spyOn(el as HTMLAnchorElement, 'click').mockImplementation(() => {
            clickedDownloads.push((el as HTMLAnchorElement).download);
          });
        }
        return el;
      }) as typeof document.createElement);

      const fetchSpy = vi
        .spyOn(globalThis, 'fetch')
        .mockResolvedValueOnce(
          new Response(new Blob(['%PDF-1.4']), {
            status: 200,
            headers: {
              'Content-Type': 'application/pdf',
              'Content-Disposition': header,
            },
          }),
        )
        .mockResolvedValueOnce(
          new Response(
            JSON.stringify({
              essay_id: 42,
              has_active_share: true,
              active_count: 2,
              latest_expires_at: '2026-12-31T00:00:00Z',
            }),
            { status: 200, headers: { 'Content-Type': 'application/json' } },
          ),
        )
        .mockResolvedValueOnce(
          new Response(JSON.stringify([]), {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
          }),
        )
        .mockResolvedValueOnce(
          new Response(
            JSON.stringify({
              verdicts: [],
              total_count: 0,
              style: 'apa',
              elapsed_ms: 12,
            }),
            { status: 200, headers: { 'Content-Type': 'application/json' } },
          ),
        );

      try {
        await api.downloadReportFile(42, 'pdf', 'Luan_van_tot_nghiep.pdf');
        expect(clickedDownloads).toEqual([viName]);

        // 2. [SEAM-03] getShareStatus hits GET /api/essays/:id/share
        const shareStatus = await api.getShareStatus(42);
        expect(String(fetchSpy.mock.calls[1]?.[0])).toBe('/api/essays/42/share');
        expect(shareStatus).toEqual({
          essay_id: 42,
          has_active_share: true,
          active_count: 2,
          latest_expires_at: '2026-12-31T00:00:00Z',
        });

        // 3. [SEAM-05] listAuditLog forwards optional new_label param
        await api.listAuditLog({
          limit: 25,
          offset: 5,
          user: 'teacher_a',
          new_label: 'verified',
        });
        expect(String(fetchSpy.mock.calls[2]?.[0])).toBe(
          '/api/audit/log?limit=25&offset=5&user=teacher_a&new_label=verified',
        );

        // 4. [SEAM-04] publicVerifySandbox matches PublicSandboxVerifyRequest 1:1
        await api.publicVerifySandbox({
          references_text: 'Vaswani et al. (2017). Attention Is All You Need.',
          style: 'apa',
          lang: 'en',
        });
        expect(String(fetchSpy.mock.calls[3]?.[0])).toBe(
          '/api/essays/sandbox/public-verify',
        );

        // 5. [SEAM-02] PendingVerdict type exposes instructor override metadata fields
        const resolvedReview: PendingVerdict = {
          verdict_id: 1,
          essay_id: 42,
          filename: 'thesis.pdf',
          student_username: 'student_01',
          label: 'verified',
          confidence: 0.95,
          reasoning: 'Confirmed',
          validated_at: '2026-12-01T00:00:00Z',
          is_overridden: true,
          override_note: 'Confirmed via publisher DOI',
          overridden_by: 'prof_an',
          overridden_at: '2026-12-02T00:00:00Z',
        };
        expect(resolvedReview.is_overridden).toBe(true);
        expect(resolvedReview.overridden_by).toBe('prof_an');
      } finally {
        window.URL.createObjectURL = origCreate;
        window.URL.revokeObjectURL = origRevoke;
      }
    });
  });
});
