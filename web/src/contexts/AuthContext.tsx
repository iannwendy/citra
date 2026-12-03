import {
  createContext,
  useContext,
  useState,
  useEffect,
  useCallback,
  useMemo,
  useRef,
  ReactNode,
} from 'react';
import { api, type GoogleLoginPayload, type User } from '@/api/client';
import { queryClient } from '@/lib/queryClient';
import { toSafeInternalPath } from '@/lib/utils';

export interface LoginOptions {
  /** When false (shared/lab computer), store JWT in sessionStorage instead of localStorage ([AUTH-11]). */
  rememberMe?: boolean;
}

export interface SessionChangedDetail {
  reason: 'login' | 'logout' | 'expired' | 'storage' | 'switch';
  userId: number | null;
}

interface AuthContextType {
  user: User | null;
  token: string | null;
  login: (username: string, password: string, options?: LoginOptions) => Promise<void>;
  loginWithGoogle?: (payload: GoogleLoginPayload, options?: LoginOptions) => Promise<void>;
  logout: () => Promise<void>;
  isAdmin: boolean;
  isLoading: boolean;
  refreshUser: () => Promise<void>;
  /** Transient flag set during intentional logout so ProtectedRoute omits ?redirect=... ([AUTH-08]). */
  isLoggingOut?: boolean;
  /** True when the session ended due to 401/403 expiry rather than intentional logout ([EDGE-05]). */
  sessionExpired?: boolean;
  /** Clear sessionExpired notice once acknowledged on /login. */
  clearSessionExpired?: () => void;
  /** True when backend reports Public Demo mode (DEMO_USERS_ENABLED=true) ([SEC-01]). */
  demoMode?: boolean;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

// Exported for test utilities (renderWithProviders). Production code should use useAuth().
export { AuthContext };

const API_BASE = import.meta.env.VITE_API_BASE_URL || '/api';
const DEACTIVATED_ACCOUNT_RE = /account is deactivated|ACCOUNT_DEACTIVATED/i;
const TOKEN_STORAGE_KEY = 'token';

export function getStoredAuthToken(): string | null {
  if (typeof window === 'undefined') return null;
  try {
    const persistent = window.localStorage.getItem(TOKEN_STORAGE_KEY);
    if (persistent) return persistent;
  } catch {
    // Ignore storage access errors
  }
  try {
    return window.sessionStorage.getItem(TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function isPersistentAuthSession(): boolean {
  if (typeof window === 'undefined') return true;
  try {
    if (window.localStorage.getItem(TOKEN_STORAGE_KEY)) return true;
    if (window.sessionStorage.getItem(TOKEN_STORAGE_KEY)) return false;
  } catch {
    // Default persistent when unreadable
  }
  return true;
}

export function setStoredAuthToken(token: string, persist: boolean = true): void {
  if (typeof window === 'undefined') return;
  try {
    if (persist) {
      window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
      window.sessionStorage.removeItem(TOKEN_STORAGE_KEY);
    } else {
      window.sessionStorage.setItem(TOKEN_STORAGE_KEY, token);
      window.localStorage.removeItem(TOKEN_STORAGE_KEY);
    }
  } catch {
    // Fallback to whichever store is writable
    try {
      window.sessionStorage.setItem(TOKEN_STORAGE_KEY, token);
    } catch {
      // Ignore restricted storage errors
    }
  }
}

export function clearStoredAuthToken(): void {
  if (typeof window === 'undefined') return;
  try {
    window.localStorage.removeItem(TOKEN_STORAGE_KEY);
  } catch {
    // Ignore storage errors
  }
  try {
    window.sessionStorage.removeItem(TOKEN_STORAGE_KEY);
  } catch {
    // Ignore storage errors
  }
}

/**
 * Shared safe post-login redirect resolver used by PublicRoute, LoginPage,
 * RegisterPage, and GoogleAuthButton ([RC-1] / [AUTH-01] / [PRICING-01]).
 */
export function resolveSafeAuthRedirect(searchParams: URLSearchParams): string | null {
  const safePath = toSafeInternalPath(searchParams.get('redirect'), {
    blockAuthRoutes: true,
  });
  if (safePath) {
    return safePath;
  }
  const plan = (searchParams.get('plan') || '').trim().toLowerCase();
  const billing = (searchParams.get('billing') || '').trim().toLowerCase();
  if (plan === 'basic') {
    return '/upload';
  }
  if (plan === 'pro' || plan === 'ultra') {
    const cycle = billing === 'monthly' ? 'monthly' : 'annual';
    return `/billing/checkout?plan=${encodeURIComponent(plan)}&billing=${encodeURIComponent(cycle)}`;
  }
  return null;
}

/**
 * Preserves post-auth redirect / pricing funnel query params (`redirect`, `plan`,
 * `billing`) across `/login` <-> `/register` links ([AUTH-01]).
 */
export function buildAuthFunnelSearch(searchParams: URLSearchParams): string {
  const next = new URLSearchParams();
  for (const key of ['redirect', 'plan', 'billing'] as const) {
    const val = searchParams.get(key);
    if (val) next.set(key, val);
  }
  const qs = next.toString();
  return qs ? `?${qs}` : '';
}

// --- Shared Public Demo Mode Cache ([SEC-01], Decision #1) ---

let cachedDemoMode: boolean | null =
  import.meta.env.VITE_DEMO_MODE === 'true' ? true : null;
let demoModeInFlight: Promise<boolean> | null = null;

export function reportDemoMode(enabled: boolean): void {
  if (cachedDemoMode === enabled) return;
  cachedDemoMode = enabled;
  if (typeof window !== 'undefined') {
    window.dispatchEvent(
      new CustomEvent<{ demoMode: boolean }>('citra:demo-mode-updated', {
        detail: { demoMode: enabled },
      }),
    );
  }
}

export function resetDemoModeCacheForTest(initial: boolean | null = null): void {
  cachedDemoMode = initial;
  demoModeInFlight = null;
}

async function detectDemoModeFromBackend(): Promise<boolean> {
  if (cachedDemoMode !== null) return cachedDemoMode;
  if (demoModeInFlight) return demoModeInFlight;

  const envMeta = import.meta.env as Record<string, unknown>;
  const isUnitTestEnv = import.meta.env.MODE === 'test' || Boolean(envMeta?.VITEST);
  const authCfgFn = api?.getAuthConfig as unknown as Record<string, unknown> | undefined;
  const googleCfgFn = api?.getGoogleConfig as unknown as Record<string, unknown> | undefined;
  const healthFn = api?.getHealth as unknown as Record<string, unknown> | undefined;
  const hasMockedProbe = Boolean(
    (authCfgFn && 'mock' in authCfgFn) ||
      (googleCfgFn && 'mock' in googleCfgFn) ||
      (healthFn && 'mock' in healthFn),
  );
  if (isUnitTestEnv && !hasMockedProbe) {
    return import.meta.env.VITE_DEMO_MODE === 'true';
  }

  demoModeInFlight = (async () => {
    try {
      const health = await api.getHealth();
      if (typeof health?.demo_mode === 'boolean') {
        reportDemoMode(health.demo_mode);
        return health.demo_mode;
      }
    } catch {
      // Fall through to /api/auth/config fallback
    }
    try {
      const authCfg = await api.getAuthConfig();
      if (typeof authCfg?.demo_mode === 'boolean') {
        reportDemoMode(authCfg.demo_mode);
        return authCfg.demo_mode;
      }
    } catch {
      // Fall through to /api/auth/google/config fallback
    }
    try {
      const cfg = await api.getGoogleConfig();
      if (typeof cfg?.demo_mode === 'boolean') {
        reportDemoMode(cfg.demo_mode);
        return cfg.demo_mode;
      }
    } catch {
      // Ignore offline/unavailable errors
    }
    const envFallback = import.meta.env.VITE_DEMO_MODE === 'true';
    reportDemoMode(envFallback);
    return envFallback;
  })().finally(() => {
    demoModeInFlight = null;
  });

  return demoModeInFlight;
}

/**
 * React hook returning whether the backend is running in Public Demo mode
 * (`DEMO_USERS_ENABLED=true`). Shares a deduplicated probe across LoginPage
 * and AppLayout without introducing extra fetches in unrelated unit tests.
 */
export function useDemoMode(): boolean {
  const [demoMode, setDemoMode] = useState<boolean>(
    () => cachedDemoMode ?? import.meta.env.VITE_DEMO_MODE === 'true',
  );

  useEffect(() => {
    let active = true;
    const onUpdated = (ev: Event) => {
      const next = (ev as CustomEvent<{ demoMode?: boolean }>).detail?.demoMode;
      if (typeof next === 'boolean' && active) {
        setDemoMode(next);
      }
    };
    window.addEventListener('citra:demo-mode-updated', onUpdated);
    if (cachedDemoMode === null) {
      void detectDemoModeFromBackend().then((val) => {
        if (active) setDemoMode(val);
      });
    } else {
      setDemoMode(cachedDemoMode);
    }
    return () => {
      active = false;
      window.removeEventListener('citra:demo-mode-updated', onUpdated);
    };
  }, []);

  return demoMode;
}

function emitSessionCleared(): void {
  if (typeof window !== 'undefined') {
    window.dispatchEvent(new CustomEvent('citra:session-cleared'));
  }
}

function emitSessionChanged(detail: SessionChangedDetail): void {
  if (typeof window !== 'undefined') {
    window.dispatchEvent(
      new CustomEvent<SessionChangedDetail>('citra:session-changed', { detail }),
    );
  }
}

const SENSITIVE_STORAGE_PREFIXES = [
  'citra_avatar_crop_cache_v1',
  'citra_single_check_v1',
  'citra_batch_check_v1',
  'google_onboarding_dismissed_',
  'citra_notification_history_v1',
  'citra_chunk_reload_state',
];

function clearSensitiveClientStorage(): void {
  if (typeof window === 'undefined') return;
  for (const store of [window.localStorage, window.sessionStorage]) {
    try {
      const keysToRemove: string[] = [];
      for (let i = 0; i < store.length; i += 1) {
        const k = store.key(i);
        if (
          k &&
          SENSITIVE_STORAGE_PREFIXES.some(
            (prefix) => k === prefix || k.startsWith(prefix),
          )
        ) {
          keysToRemove.push(k);
        }
      }
      for (const k of keysToRemove) {
        store.removeItem(k);
      }
    } catch {
      // Ignore storage access errors in restricted browsing contexts
    }
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [token, setToken] = useState<string | null>(null);
  const [isLoggingOut, setIsLoggingOut] = useState<boolean>(false);
  const [sessionExpired, setSessionExpired] = useState<boolean>(false);
  const tokenRef = useRef<string | null>(null);
  const userIdRef = useRef<number | null>(null);
  const sessionEpochRef = useRef<number>(0);
  const authAbortRef = useRef<AbortController | null>(null);
  const logoutTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(() =>
    Boolean(getStoredAuthToken()),
  );

  const clearSessionExpired = useCallback(() => {
    setSessionExpired(false);
  }, []);

  const clearSessionState = useCallback(
    (opts?: { expired?: boolean; reason?: SessionChangedDetail['reason'] }) => {
      sessionEpochRef.current += 1;
      authAbortRef.current?.abort();
      authAbortRef.current = null;
      clearStoredAuthToken();
      clearSensitiveClientStorage();
      queryClient.clear();
      tokenRef.current = null;
      userIdRef.current = null;
      setToken(null);
      setUser(null);
      // [EDGE-01] P0 FIX: ALWAYS drop isLoading so an expired/revoked JWT on cold load
      // never traps the user on <WorkspaceShellSkeleton /> indefinitely.
      setIsLoading(false);
      setSessionExpired(Boolean(opts?.expired));
      emitSessionCleared();
      emitSessionChanged({
        reason: opts?.reason ?? (opts?.expired ? 'expired' : 'logout'),
        userId: null,
      });
    },
    [],
  );

  const validateToken = useCallback(
    async (tokenToValidate: string) => {
      const epoch = ++sessionEpochRef.current;
      authAbortRef.current?.abort();
      const controller = new AbortController();
      authAbortRef.current = controller;
      try {
        const res = await fetch(`${API_BASE}/auth/me`, {
          headers: { Authorization: `Bearer ${tokenToValidate}` },
          signal: controller.signal,
        });
        if (epoch !== sessionEpochRef.current) return;
        // 401/403 = token expired, revoked, or account deactivated — drop session cleanly.
        if (res.ok) {
          const userData: User = await res.json();
          if (epoch !== sessionEpochRef.current) return;
          if (userIdRef.current !== null && userIdRef.current !== userData.id) {
            clearSensitiveClientStorage();
            queryClient.clear();
            emitSessionCleared();
            emitSessionChanged({ reason: 'switch', userId: userData.id });
          }
          tokenRef.current = tokenToValidate;
          userIdRef.current = userData.id;
          setToken(tokenToValidate);
          setUser(userData);
          setSessionExpired(false);
          setIsLoggingOut(false);
        } else if (res.status === 401) {
          clearSessionState({ expired: true, reason: 'expired' });
        } else if (res.status === 403) {
          const errText = await res.text().catch(() => '');
          if (epoch !== sessionEpochRef.current) return;
          if (errText && DEACTIVATED_ACCOUNT_RE.test(errText)) {
            clearSessionState({ expired: true, reason: 'expired' });
          }
        }
      } catch {
        // [EDGE-05]: Network offline or AbortError — do NOT kick user out or wipe stored token
        if (epoch === sessionEpochRef.current) {
          tokenRef.current = tokenToValidate;
          setToken(tokenToValidate);
        }
      } finally {
        if (epoch === sessionEpochRef.current) {
          setIsLoading(false);
        }
      }
    },
    [clearSessionState],
  );

  // Check for existing session on mount (localStorage OR sessionStorage)
  useEffect(() => {
    const storedToken = getStoredAuthToken();
    if (storedToken) {
      void validateToken(storedToken);
    } else {
      setIsLoading(false);
    }
    return () => {
      authAbortRef.current?.abort();
      if (logoutTimerRef.current !== null) {
        clearTimeout(logoutTimerRef.current);
        logoutTimerRef.current = null;
      }
    };
  }, [validateToken]);

  // Listen for global 401/deactivated session expiry & cross-tab storage logout/login sync ([Blind Spot #7])
  useEffect(() => {
    if (typeof window === 'undefined') return;
    const handleUnauthorized = () => {
      clearSessionState({ expired: true, reason: 'expired' });
    };
    const handleStorage = (event: StorageEvent) => {
      if (event.storageArea && event.storageArea !== window.localStorage) return;
      if (event.key === null || (event.key === TOKEN_STORAGE_KEY && !event.newValue)) {
        clearSessionState({ expired: false, reason: 'storage' });
      } else if (
        event.key === TOKEN_STORAGE_KEY &&
        event.newValue &&
        event.newValue !== tokenRef.current
      ) {
        clearSensitiveClientStorage();
        queryClient.clear();
        emitSessionCleared();
        emitSessionChanged({ reason: 'switch', userId: null });
        void validateToken(event.newValue);
      }
    };
    const handleTokenUpdated = (event: Event) => {
      const nextToken = (event as CustomEvent<{ token?: string }>).detail?.token;
      if (nextToken && nextToken !== tokenRef.current) {
        tokenRef.current = nextToken;
        setToken(nextToken);
      }
    };
    window.addEventListener('citra:unauthorized', handleUnauthorized);
    window.addEventListener('storage', handleStorage);
    window.addEventListener('citra:token-updated', handleTokenUpdated);
    return () => {
      window.removeEventListener('citra:unauthorized', handleUnauthorized);
      window.removeEventListener('storage', handleStorage);
      window.removeEventListener('citra:token-updated', handleTokenUpdated);
    };
  }, [clearSessionState, validateToken]);

  const login = useCallback(
    async (username: string, password: string, options?: LoginOptions) => {
      authAbortRef.current?.abort();
      authAbortRef.current = null;
      const loginEpoch = ++sessionEpochRef.current;
      setIsLoading(false);
      setIsLoggingOut(false);
      setSessionExpired(false);
      let res: Response;
      try {
        res = await fetch(`${API_BASE}/auth/login`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ username, password }),
        });
      } catch (networkErr) {
        throw new Error(
          networkErr instanceof Error
            ? `Cannot reach server: ${networkErr.message}`
            : 'Cannot reach server',
        );
      }

      if (!res.ok) {
        let detail = `Login failed (HTTP ${res.status})`;
        try {
          const contentType = res.headers.get('content-type') ?? '';
          if (contentType.includes('application/json')) {
            const error = await res.json();
            if (typeof error?.detail === 'string') {
              detail = error.detail;
            } else if (Array.isArray(error?.detail)) {
              detail =
                error.detail
                  .map((d: { msg?: string }) => d?.msg)
                  .filter(Boolean)
                  .join('; ') || detail;
            } else if (typeof error?.message === 'string') {
              detail = error.message;
            }
          } else {
            const text = (await res.text()).trim();
            if (text) detail = text;
          }
        } catch {
          // Body wasn't readable as JSON — keep default message
        }
        throw new Error(detail);
      }

      const data = await res.json();
      if (loginEpoch !== sessionEpochRef.current) return;
      sessionEpochRef.current += 1;
      clearSensitiveClientStorage();
      queryClient.clear();
      emitSessionCleared();
      setStoredAuthToken(data.token, options?.rememberMe !== false);
      tokenRef.current = data.token;
      userIdRef.current = data.user?.id ?? null;
      setToken(data.token);
      setUser(data.user);
      emitSessionChanged({ reason: 'login', userId: data.user?.id ?? null });
    },
    [],
  );

  const loginWithGoogle = useCallback(
    async (payload: GoogleLoginPayload, options?: LoginOptions) => {
      authAbortRef.current?.abort();
      authAbortRef.current = null;
      const loginEpoch = ++sessionEpochRef.current;
      setIsLoading(false);
      setIsLoggingOut(false);
      setSessionExpired(false);
      let res: Response;
      try {
        res = await fetch(`${API_BASE}/auth/google`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        });
      } catch (networkErr) {
        throw new Error(
          networkErr instanceof Error
            ? `Cannot reach server: ${networkErr.message}`
            : 'Cannot reach server',
        );
      }

      if (!res.ok) {
        let detail = `Google login failed (HTTP ${res.status})`;
        try {
          const contentType = res.headers.get('content-type') ?? '';
          if (contentType.includes('application/json')) {
            const error = await res.json();
            if (typeof error?.detail === 'string') {
              detail = error.detail;
            } else if (Array.isArray(error?.detail)) {
              detail =
                error.detail
                  .map((d: { msg?: string }) => d?.msg)
                  .filter(Boolean)
                  .join('; ') || detail;
            } else if (typeof error?.message === 'string') {
              detail = error.message;
            }
          } else {
            const text = (await res.text()).trim();
            if (text) detail = text;
          }
        } catch {
          // Keep default message
        }
        throw new Error(detail);
      }

      const data = await res.json();
      if (loginEpoch !== sessionEpochRef.current) return;
      sessionEpochRef.current += 1;
      clearSensitiveClientStorage();
      queryClient.clear();
      emitSessionCleared();
      setStoredAuthToken(data.token, options?.rememberMe !== false);
      tokenRef.current = data.token;
      userIdRef.current = data.user?.id ?? null;
      setToken(data.token);
      setUser(data.user);
      emitSessionChanged({ reason: 'login', userId: data.user?.id ?? null });
    },
    [],
  );

  const logout = useCallback(async () => {
    const currentToken = getStoredAuthToken() || tokenRef.current;
    // [AUTH-08]: Mark intentional logout BEFORE clearing user so ProtectedRoute navigates
    // straight to /login without appending ?redirect=%2Fdashboard
    setIsLoggingOut(true);
    if (logoutTimerRef.current !== null) {
      clearTimeout(logoutTimerRef.current);
    }
    logoutTimerRef.current = setTimeout(() => {
      logoutTimerRef.current = null;
      setIsLoggingOut(false);
    }, 500);

    // Always clear local token & sensitive client caches FIRST (safe on immediate tab close)
    clearSessionState({ expired: false, reason: 'logout' });
    if (currentToken) {
      try {
        await fetch(`${API_BASE}/auth/logout`, {
          method: 'POST',
          headers: { Authorization: `Bearer ${currentToken}` },
          keepalive: true,
        });
      } catch {
        // Ignore logout network errors — local session is already wiped
      }
    }
  }, [clearSessionState]);

  const refreshUser = useCallback(async () => {
    const activeToken = getStoredAuthToken() || tokenRef.current;
    if (!activeToken) return;
    const epoch = sessionEpochRef.current;
    const controller = new AbortController();
    authAbortRef.current?.abort();
    authAbortRef.current = controller;
    try {
      const res = await fetch(`${API_BASE}/users/me`, {
        headers: { Authorization: `Bearer ${activeToken}` },
        signal: controller.signal,
      });
      if (epoch !== sessionEpochRef.current) return;
      if (res.ok) {
        const userData: User = await res.json();
        if (epoch !== sessionEpochRef.current) return;
        if (userIdRef.current !== null && userIdRef.current !== userData.id) {
          clearSensitiveClientStorage();
          queryClient.clear();
          emitSessionCleared();
          emitSessionChanged({ reason: 'switch', userId: userData.id });
        }
        tokenRef.current = activeToken;
        userIdRef.current = userData.id;
        setToken(activeToken);
        setUser(userData);
      } else if (res.status === 401) {
        clearSessionState({ expired: true, reason: 'expired' });
      } else if (res.status === 403) {
        const errText = await res.text().catch(() => '');
        if (epoch !== sessionEpochRef.current) return;
        if (errText && DEACTIVATED_ACCOUNT_RE.test(errText)) {
          clearSessionState({ expired: true, reason: 'expired' });
        }
      }
    } catch {
      // Silently ignore transient refresh network/abort errors
    }
  }, [clearSessionState]);

  const isAdmin = user?.role === 'admin';
  const value = useMemo<AuthContextType>(
    () => ({
      user,
      token,
      login,
      loginWithGoogle,
      logout,
      isAdmin,
      isLoading,
      refreshUser,
      isLoggingOut,
      sessionExpired,
      clearSessionExpired,
    }),
    [
      user,
      token,
      login,
      loginWithGoogle,
      logout,
      isAdmin,
      isLoading,
      refreshUser,
      isLoggingOut,
      sessionExpired,
      clearSessionExpired,
    ],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (context === undefined) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
}
