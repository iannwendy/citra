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
import type { GoogleLoginPayload, User } from '@/api/client';
import { queryClient } from '@/lib/queryClient';

interface AuthContextType {
  user: User | null;
  token: string | null;
  login: (username: string, password: string) => Promise<void>;
  loginWithGoogle?: (payload: GoogleLoginPayload) => Promise<void>;
  logout: () => Promise<void>;
  isAdmin: boolean;
  isLoading: boolean;
  refreshUser: () => Promise<void>;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

// Exported for test utilities (renderWithProviders). Production code should use useAuth().
export { AuthContext };

const API_BASE = import.meta.env.VITE_API_BASE_URL || '/api';
const DEACTIVATED_ACCOUNT_RE = /account is deactivated|ACCOUNT_DEACTIVATED/i;

function emitSessionCleared(): void {
  if (typeof window !== 'undefined') {
    window.dispatchEvent(new CustomEvent('citra:session-cleared'));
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
  const tokenRef = useRef<string | null>(null);
  const userIdRef = useRef<number | null>(null);
  const sessionEpochRef = useRef<number>(0);
  const authAbortRef = useRef<AbortController | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(() => {
    try {
      return typeof window !== 'undefined' && Boolean(localStorage.getItem('token'));
    } catch {
      return false;
    }
  });

  const clearSessionState = useCallback(() => {
    sessionEpochRef.current += 1;
    authAbortRef.current?.abort();
    authAbortRef.current = null;
    try {
      localStorage.removeItem('token');
    } catch {
      // Ignore storage errors
    }
    clearSensitiveClientStorage();
    queryClient.clear();
    tokenRef.current = null;
    userIdRef.current = null;
    setToken(null);
    setUser(null);
    emitSessionCleared();
  }, []);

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
            emitSessionCleared();
          }
          tokenRef.current = tokenToValidate;
          userIdRef.current = userData.id;
          setToken(tokenToValidate);
          setUser(userData);
        } else if (res.status === 401) {
          clearSessionState();
        } else if (res.status === 403) {
          const errText = await res.text().catch(() => '');
          if (epoch !== sessionEpochRef.current) return;
          if (errText && DEACTIVATED_ACCOUNT_RE.test(errText)) {
            clearSessionState();
          }
        }
      } catch {
        // Network or abort error — keep token only if epoch unchanged.
      } finally {
        if (epoch === sessionEpochRef.current) {
          setIsLoading(false);
        }
      }
    },
    [clearSessionState],
  );

  // Check for existing session on mount
  useEffect(() => {
    let storedToken: string | null = null;
    try {
      storedToken = localStorage.getItem('token');
    } catch {
      storedToken = null;
    }
    if (storedToken) {
      void validateToken(storedToken);
    } else {
      setIsLoading(false);
    }
    return () => {
      authAbortRef.current?.abort();
    };
  }, [validateToken]);

  // Listen for global 401/deactivated session expiry & cross-tab storage logout/login sync
  useEffect(() => {
    if (typeof window === 'undefined') return;
    const handleUnauthorized = () => {
      clearSessionState();
    };
    const handleStorage = (event: StorageEvent) => {
      if (event.storageArea !== window.localStorage) return;
      if (event.key === null || (event.key === 'token' && !event.newValue)) {
        clearSessionState();
      } else if (
        event.key === 'token' &&
        event.newValue &&
        event.newValue !== tokenRef.current
      ) {
        clearSensitiveClientStorage();
        queryClient.clear();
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

  const login = useCallback(async (username: string, password: string) => {
    authAbortRef.current?.abort();
    authAbortRef.current = null;
    const loginEpoch = ++sessionEpochRef.current;
    setIsLoading(false);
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
    localStorage.setItem('token', data.token);
    tokenRef.current = data.token;
    userIdRef.current = data.user?.id ?? null;
    setToken(data.token);
    setUser(data.user);
  }, []);

  const loginWithGoogle = useCallback(async (payload: GoogleLoginPayload) => {
    authAbortRef.current?.abort();
    authAbortRef.current = null;
    const loginEpoch = ++sessionEpochRef.current;
    setIsLoading(false);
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
    localStorage.setItem('token', data.token);
    tokenRef.current = data.token;
    userIdRef.current = data.user?.id ?? null;
    setToken(data.token);
    setUser(data.user);
  }, []);

  const logout = useCallback(async () => {
    let currentToken: string | null = null;
    try {
      currentToken = localStorage.getItem('token');
    } catch {
      currentToken = tokenRef.current;
    }
    // Always clear local token & sensitive client caches FIRST (safe on immediate tab close)
    clearSessionState();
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
    let storedToken: string | null = null;
    try {
      storedToken = localStorage.getItem('token');
    } catch {
      storedToken = null;
    }
    const activeToken = storedToken || tokenRef.current;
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
          emitSessionCleared();
        }
        tokenRef.current = activeToken;
        userIdRef.current = userData.id;
        setToken(activeToken);
        setUser(userData);
      } else if (res.status === 401) {
        clearSessionState();
      } else if (res.status === 403) {
        const errText = await res.text().catch(() => '');
        if (epoch !== sessionEpochRef.current) return;
        if (errText && DEACTIVATED_ACCOUNT_RE.test(errText)) {
          clearSessionState();
        }
      }
    } catch {
      // Silently ignore refresh errors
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
    }),
    [user, token, login, loginWithGoogle, logout, isAdmin, isLoading, refreshUser],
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
