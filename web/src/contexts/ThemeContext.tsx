/**
 * Theme Context
 * Manages light/dark/system theme with persistence
 */
import {
  createContext,
  useContext,
  useState,
  useEffect,
  useCallback,
  useRef,
  type ReactNode,
} from 'react';
import { useTranslation } from 'react-i18next';
import { Moon, Sun, Monitor } from 'lucide-react';

// ============================================================
// Types
// ============================================================

export type Theme = 'light' | 'dark' | 'system';
export type ResolvedTheme = 'light' | 'dark';

export interface ThemeContextValue {
  theme: Theme;
  resolvedTheme: ResolvedTheme;
  setTheme: (theme: Theme) => void;
  toggleTheme: () => void;
  isDark: boolean;
}

const ThemeContext = createContext<ThemeContextValue | undefined>(undefined);

// ============================================================
// Constants
// ============================================================

const STORAGE_KEY = 'theme';
const SOLVA_THEME_COLOR_LIGHT = '#FBFAF6';
const SOLVA_THEME_COLOR_DARK = '#141310';

function syncThemeColorMeta(resolved: ResolvedTheme): void {
  if (typeof document === 'undefined') return;
  const color = resolved === 'dark' ? SOLVA_THEME_COLOR_DARK : SOLVA_THEME_COLOR_LIGHT;
  let meta = document.querySelector<HTMLMetaElement>('meta[name="theme-color"]:not([media])');
  if (!meta) {
    meta = document.createElement('meta');
    meta.name = 'theme-color';
    document.head.appendChild(meta);
  }
  meta.content = color;
}

// ============================================================
// Provider Component
// ============================================================

interface ThemeProviderProps {
  children: ReactNode;
  /** Default theme if none stored (default: 'system') */
  defaultTheme?: Theme;
}

function readStoredTheme(defaultTheme: Theme): Theme {
  if (typeof window === 'undefined') return defaultTheme;
  try {
    const stored = localStorage.getItem(STORAGE_KEY);
    if (stored === 'light' || stored === 'dark' || stored === 'system') {
      return stored;
    }
  } catch {
    // Ignore storage errors in restricted contexts
  }
  return defaultTheme;
}

function resolveInitialTheme(candidate: Theme): ResolvedTheme {
  if (candidate === 'dark' || candidate === 'light') {
    return candidate;
  }
  if (typeof document !== 'undefined') {
    if (document.documentElement.classList.contains('dark')) return 'dark';
    if (document.documentElement.classList.contains('light')) return 'light';
  }
  if (
    typeof window !== 'undefined' &&
    typeof window.matchMedia === 'function'
  ) {
    return window.matchMedia('(prefers-color-scheme: dark)').matches
      ? 'dark'
      : 'light';
  }
  return 'light';
}

export function ThemeProvider({
  children,
  defaultTheme = 'system',
}: ThemeProviderProps): ReactNode {
  const [theme, setThemeState] = useState<Theme>(() => readStoredTheme(defaultTheme));

  const [resolvedTheme, setResolvedTheme] = useState<ResolvedTheme>(() =>
    resolveInitialTheme(readStoredTheme(defaultTheme)),
  );
  const switchingTimerRef = useRef<number | null>(null);

  const resolveActualTheme = useCallback((candidate: Theme): ResolvedTheme => {
    if (candidate === 'system') {
      if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') {
        return 'light';
      }
      return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
    }
    return candidate;
  }, []);

  // Resolve actual theme based on theme setting and system preference
  useEffect(() => {
    const root = document.documentElement;

    const applyTheme = (resolved: ResolvedTheme): void => {
      root.classList.remove('light', 'dark');
      root.classList.add(resolved);
      syncThemeColorMeta(resolved);
      setResolvedTheme(resolved);
    };

    if (theme === 'system') {
      applyTheme(resolveActualTheme('system'));

      // Listen for system theme changes
      const mediaQuery = window.matchMedia('(prefers-color-scheme: dark)');
      const handler = (e: MediaQueryListEvent) => {
        if (theme === 'system') {
          applyTheme(e.matches ? 'dark' : 'light');
        }
      };

      mediaQuery.addEventListener('change', handler);
      return () => mediaQuery.removeEventListener('change', handler);
    } else {
      applyTheme(theme);
    }
  }, [theme, resolveActualTheme]);

  useEffect(() => {
    return () => {
      if (switchingTimerRef.current !== null) {
        window.clearTimeout(switchingTimerRef.current);
      }
      if (typeof document !== 'undefined') {
        document.documentElement.removeAttribute('data-theme-switching');
      }
    };
  }, []);

  // Set theme, update root class synchronously on click tick, and trigger transient 180ms surface cross-fade
  const setTheme = useCallback(
    (newTheme: Theme): void => {
      localStorage.setItem(STORAGE_KEY, newTheme);
      if (typeof document !== 'undefined') {
        const root = document.documentElement;
        const resolved = resolveActualTheme(newTheme);
        const reduced =
          typeof window !== 'undefined' &&
          typeof window.matchMedia === 'function' &&
          window.matchMedia('(prefers-reduced-motion: reduce)').matches;

        if (!reduced) {
          root.setAttribute('data-theme-switching', 'true');
          if (switchingTimerRef.current !== null) {
            window.clearTimeout(switchingTimerRef.current);
          }
          switchingTimerRef.current = window.setTimeout(() => {
            root.removeAttribute('data-theme-switching');
            switchingTimerRef.current = null;
          }, 220);
        } else {
          root.removeAttribute('data-theme-switching');
        }

        root.classList.remove('light', 'dark');
        root.classList.add(resolved);
        syncThemeColorMeta(resolved);
        setResolvedTheme(resolved);
      }
      setThemeState(newTheme);
    },
    [resolveActualTheme],
  );

  // Toggle theme (light -> dark -> system -> light)
  const toggleTheme = useCallback((): void => {
    const nextTheme: Record<Theme, Theme> = {
      light: 'dark',
      dark: 'system',
      system: 'light',
    };
    setTheme(nextTheme[theme]);
  }, [theme, setTheme]);

  const value: ThemeContextValue = {
    theme,
    resolvedTheme,
    setTheme,
    toggleTheme,
    isDark: resolvedTheme === 'dark',
  };

  return (
    <ThemeContext.Provider value={value}>
      {children}
    </ThemeContext.Provider>
  );
}

// ============================================================
// Hook
// ============================================================

export function useTheme(): ThemeContextValue {
  const context = useContext(ThemeContext);
  if (context === undefined) {
    throw new Error('useTheme must be used within a ThemeProvider');
  }
  return context;
}

// ============================================================
// Theme Toggle Component
// ============================================================

interface ThemeToggleProps {
  /** Show label next to icon */
  showLabel?: boolean;
  /** Size variant */
  size?: 'sm' | 'md' | 'lg';
  /** Additional CSS classes */
  className?: string;
}

export function ThemeToggle({
  showLabel = false,
  size = 'md',
  className = '',
}: ThemeToggleProps): ReactNode {
  const { theme, setTheme } = useTheme();
  const { t } = useTranslation();

  const sizeClasses = showLabel
    ? {
        sm: 'min-h-[40px] sm:min-h-[32px] px-2.5 py-1.5',
        md: 'min-h-[40px] px-3 py-2',
        lg: 'min-h-[44px] px-3.5 py-2.5',
      }
    : {
        sm: 'h-10 w-10 sm:h-8 sm:w-8 justify-center',
        md: 'h-10 w-10 sm:h-9 sm:w-9 justify-center',
        lg: 'h-11 w-11 justify-center',
      };

  const iconSizes = {
    sm: 'w-4 h-4',
    md: 'w-5 h-5',
    lg: 'w-6 h-6',
  };

  const labelSizes = {
    sm: 'text-xs',
    md: 'text-sm',
    lg: 'text-base',
  };

  const themeIcons: Record<Theme, ReactNode> = {
    light: <Sun className={`${iconSizes[size]} text-amber-500`} />,
    dark: <Moon className={`${iconSizes[size]} text-indigo-400`} />,
    system: <Monitor className={`${iconSizes[size]} text-slate-500`} />,
  };

  const themeLabels: Record<Theme, string> = {
    light: 'Light',
    dark: 'Dark',
    system: 'System',
  };

  const translatedLabels: Record<Theme, string> = {
    light: t('settings.themeLight'),
    dark: t('settings.themeDark'),
    system: t('settings.themeSystem'),
  };
  const isVi = (t('settings.themeLight') || '').toLowerCase().includes('sáng');
  const currentThemeLabel = translatedLabels[theme] || themeLabels[theme];

  return (
    <button
      type="button"
      onClick={() => {
        const nextTheme: Record<Theme, Theme> = {
          light: 'dark',
          dark: 'system',
          system: 'light',
        };
        setTheme(nextTheme[theme]);
      }}
      className={`
        inline-flex items-center gap-2 rounded-lg
        text-slate-600 dark:text-slate-400
        hover:bg-slate-100 dark:hover:bg-slate-800
        hover:text-slate-900 dark:hover:text-slate-100
        focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring focus-visible:ring-offset-1 focus-visible:ring-offset-background
        transition-colors duration-200
        ${sizeClasses[size]}
        ${className}
      `}
      title={isVi ? `Giao diện: ${currentThemeLabel}` : `Theme: ${currentThemeLabel}`}
      aria-label={
        isVi
          ? `Giao diện hiện tại: ${currentThemeLabel}. Nhấn để thay đổi.`
          : `Current theme: ${currentThemeLabel}. Click to change.`
      }
    >
      <span className="inline-grid place-items-center">
        {(['light', 'dark', 'system'] as const).map((mode) => {
          const isCurrent = theme === mode;
          return (
            <span
              key={mode}
              aria-hidden={!isCurrent}
              style={{
                gridArea: '1 / 1',
                opacity: isCurrent ? 1 : 0,
                filter: isCurrent ? 'blur(0px)' : 'blur(var(--icon-swap-blur, 2px))',
                transform: isCurrent ? 'scale(1)' : 'scale(var(--icon-swap-start-scale, 0.25))',
                transition:
                  'opacity var(--icon-swap-dur, 250ms) var(--icon-swap-ease, ease-in-out), filter var(--icon-swap-dur, 250ms) var(--icon-swap-ease, ease-in-out), transform var(--icon-swap-dur, 250ms) var(--icon-swap-ease, ease-in-out)',
              }}
              className="inline-flex items-center justify-center"
            >
              {themeIcons[mode]}
            </span>
          );
        })}
      </span>
      {showLabel && (
        <span className={`${labelSizes[size]} font-medium`}>
          {translatedLabels[theme]}
        </span>
      )}
    </button>
  );
}

// ============================================================
// Dark Mode Utility Hook
// ============================================================

/**
 * Hook to check if dark mode is active
 * Use this in components that need to conditionally render
 */
export function useDarkMode(): boolean {
  const { isDark } = useTheme();
  return isDark;
}

// ============================================================
// CSS Class Helper
// ============================================================

/**
 * Returns classes for dark mode variants
 * @example
 * const classes = darkLight('bg-white', 'bg-slate-900');
 * // Returns 'bg-white dark:bg-slate-900'
 */
export function darkLight(lightClass: string, darkClass: string): string {
  return `${lightClass} dark:${darkClass}`;
}

export default ThemeProvider;
