import { Suspense, useEffect } from 'react';
import {
  createBrowserRouter,
  Link,
  matchPath,
  Navigate,
  Outlet,
  type RouteObject,
  useLocation,
  useParams,
  useRouteError,
} from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { AlertTriangle, Globe, RefreshCw, WifiOff } from 'lucide-react';
import {
  AuthProvider,
  resolveSafeAuthRedirect,
  useAuth,
} from './contexts/AuthContext';
import { ThemeToggle } from './contexts/ThemeContext';
import { ProtectedRoute } from './components/ProtectedRoute';
import {
  AuthPageSkeleton,
  EditorialPageSkeleton,
  PageSkeleton,
  WorkspaceShellSkeleton,
} from './components/PageSkeleton';
import {
  attemptChunkReload,
  clearChunkReloadState,
  installChunkErrorHandlers,
  isChunkLoadError,
  isOfflineChunkError,
  lazyWithRetry,
} from './lib/lazyWithRetry';
// OWASP invariant: keep ActivateAccountPage & ResetPasswordPage eagerly imported so
// single-use ?token= query params are scrubbed synchronously before any lazy chunk fetch
// can leak Referer headers.
import { ActivateAccountPage } from './pages/ActivateAccountPage';
import { ResetPasswordPage } from './pages/ResetPasswordPage';

/* ============================================================
   CITRA — Router Configuration
   Academic Source Verification Workspace

   ActivateAccountPage & ResetPasswordPage stay synchronous for
   OWASP token-scrubbing safety. Landing, Auth, Secondary Public,
   and Authenticated Workspace routes lazy-load via lazyWithRetry
   with shell-matched skeletons to keep the initial entry bundle lean.
   ============================================================ */

// Public route that redirects authenticated users to their preserved safe redirect target
// (?redirect=... or ?plan=...&billing=...) instead of hardcoding /dashboard ([RC-1] / [AUTH-01]).
export function PublicRoute({ children }: { children: React.ReactNode }) {
  const { user, isLoading } = useAuth();
  const location = useLocation();
  if (isLoading) {
    return <AuthPageSkeleton />;
  }
  if (user) {
    const params = new URLSearchParams(location.search);
    const target = resolveSafeAuthRedirect(params) ?? '/dashboard';
    return <Navigate to={target} replace />;
  }
  return <>{children}</>;
}

// Legacy essay redirect with proper parameter handling
function LegacyEssayRedirect() {
  const { id } = useParams();
  return <Navigate to={`/verification/report/${id}`} replace />;
}

// Normalize legacy report sub-routes onto canonical /verification/report/:id query state
// so all 4 workspace views stay mounted inside EssayPage with smooth sliding transitions.
export function LegacyReportSubrouteRedirect({
  target,
}: {
  target: 'issues' | 'trace' | 'document' | 'consistency';
}) {
  const { id } = useParams();
  const location = useLocation();
  const params = new URLSearchParams(location.search);
  if (target === 'issues') {
    params.set('filter', 'issues');
  } else if (target === 'trace') {
    params.set('drawer', 'trace');
  } else {
    params.set('view', target);
  }
  const qs = params.toString();
  return <Navigate to={`/verification/report/${id}${qs ? `?${qs}` : ''}`} replace />;
}

// Entry marketing, auth, secondary public, and authenticated routes are code-split via
// lazyWithRetry so initial entry JS stays lean ([PERF-02]) and stale chunks recover cleanly.
const LandingPage = lazyWithRetry(() => import('./pages/LandingPage').then((m) => ({ default: m.LandingPage })));
const LoginPage = lazyWithRetry(() => import('./pages/LoginPage').then((m) => ({ default: m.LoginPage })));
const RegisterPage = lazyWithRetry(() => import('./pages/RegisterPage').then((m) => ({ default: m.RegisterPage })));
const ForgotPasswordPage = lazyWithRetry(() => import('./pages/ForgotPasswordPage').then((m) => ({ default: m.ForgotPasswordPage })));
const AppLayout = lazyWithRetry(() => import('./components/AppLayout').then((m) => ({ default: m.AppLayout })));
const DashboardPage = lazyWithRetry(() => import('./pages/DashboardPage').then((m) => ({ default: m.DashboardPage })));
const UploadPage = lazyWithRetry(() => import('./pages/UploadPage').then((m) => ({ default: m.UploadPage })));
const SandboxPage = lazyWithRetry(() => import('./pages/SandboxPage').then((m) => ({ default: m.SandboxPage })));
const BatchUploadPage = lazyWithRetry(() => import('./pages/BatchUploadPage').then((m) => ({ default: m.BatchUploadPage })));
const ProcessingPage = lazyWithRetry(() => import('./pages/ProcessingPage').then((m) => ({ default: m.ProcessingPage })));
const EssayPage = lazyWithRetry(() => import('./pages/EssayPage').then((m) => ({ default: m.EssayPage })));
const HistoryPage = lazyWithRetry(() => import('./pages/HistoryPage').then((m) => ({ default: m.HistoryPage })));
const ProfilePage = lazyWithRetry(() => import('./pages/ProfilePage').then((m) => ({ default: m.ProfilePage })));
const AccountManagementPage = lazyWithRetry(() => import('./pages/AccountManagementPage').then((m) => ({ default: m.AccountManagementPage })));
const PromoManagementPage = lazyWithRetry(() => import('./pages/PromoManagementPage').then((m) => ({ default: m.PromoManagementPage })));
const SettingsPage = lazyWithRetry(() => import('./pages/SettingsPage').then((m) => ({ default: m.SettingsPage })));
const MyClassesPage = lazyWithRetry(() => import('./pages/MyClassesPage').then((m) => ({ default: m.MyClassesPage })));
const ClassDetailPage = lazyWithRetry(() => import('./pages/ClassDetailPage').then((m) => ({ default: m.ClassDetailPage })));
const PendingReviewsPage = lazyWithRetry(() => import('./pages/PendingReviewsPage').then((m) => ({ default: m.PendingReviewsPage })));
const SystemHealthPage = lazyWithRetry(() => import('./pages/SystemHealthPage').then((m) => ({ default: m.SystemHealthPage })));
const AuditLogPage = lazyWithRetry(() => import('./pages/AuditLogPage').then((m) => ({ default: m.AuditLogPage })));
const PricingPage = lazyWithRetry(() => import('./pages/PricingPage').then((m) => ({ default: m.PricingPage })));
const StripeDemoCheckoutPage = lazyWithRetry(() => import('./pages/StripeDemoCheckoutPage').then((m) => ({ default: m.StripeDemoCheckoutPage })));
const BillingSuccessPage = lazyWithRetry(() => import('./pages/BillingSuccessPage').then((m) => ({ default: m.BillingSuccessPage })));
const SharedReportPage = lazyWithRetry(() => import('./pages/SharedReportPage').then((m) => ({ default: m.SharedReportPage })));
const PrivacyPolicyPage = lazyWithRetry(() => import('./pages/PrivacyPolicyPage').then((m) => ({ default: m.PrivacyPolicyPage })));
const TermsOfServicePage = lazyWithRetry(() => import('./pages/TermsOfServicePage').then((m) => ({ default: m.TermsOfServicePage })));
const NotFoundPage = lazyWithRetry(() => import('./pages/NotFoundPage').then((m) => ({ default: m.NotFoundPage })));

// Route-level ErrorBoundary that overrides React Router's raw "Unexpected Application Error!"
// screen and recovers cleanly from both stale deployments and offline route transitions ([EDGE-03]).
export function RouteErrorBoundary() {
  const error = useRouteError();
  const { i18n } = useTranslation();
  const isVi = i18n.language?.startsWith('vi') ?? false;
  const offlineError = isOfflineChunkError(error);
  const chunkError = !offlineError && isChunkLoadError(error);

  useEffect(() => {
    if (chunkError && !offlineError) {
      attemptChunkReload();
    }
  }, [chunkError, offlineError]);

  const handleHardReload = () => {
    clearChunkReloadState();
    window.location.reload();
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-[#FBFAF6] dark:bg-[#141310] px-4">
      <div className="max-w-md w-full text-center">
        <div
          className={`w-16 h-16 mx-auto mb-6 rounded-full flex items-center justify-center ${
            offlineError
              ? 'bg-amber-100 dark:bg-amber-900/30'
              : 'bg-red-100 dark:bg-red-900/30'
          }`}
        >
          {offlineError ? (
            <WifiOff className="w-8 h-8 text-amber-700 dark:text-amber-300" />
          ) : (
            <AlertTriangle className="w-8 h-8 text-red-600 dark:text-red-400" />
          )}
        </div>
        <h1 className="text-xl font-semibold text-slate-900 dark:text-slate-100 mb-2">
          {offlineError
            ? isVi
              ? 'Không có kết nối mạng'
              : 'You appear to be offline'
            : isVi
              ? 'Đã xảy ra sự cố'
              : 'Something went wrong'}
        </h1>
        <p className="text-slate-600 dark:text-slate-400 mb-6 text-sm">
          {offlineError
            ? isVi
              ? 'Không thể tải trang khi đang mất mạng. Vui lòng kiểm tra kết nối Wi-Fi hoặc 4G rồi thử lại.'
              : 'Unable to load this page while disconnected. Please check your internet connection and try again.'
            : chunkError
              ? isVi
                ? 'Hệ thống CITRA vừa có phiên bản mới. Vui lòng tải lại trang để cập nhật giao diện mới nhất.'
                : 'A newer version of CITRA is available. Please refresh the page to load the latest workspace.'
              : isVi
                ? 'Đã có lỗi ngoài ý muốn xảy ra. Vui lòng tải lại trang để tiếp tục.'
                : 'An unexpected error occurred. Please try refreshing the page.'}
        </p>
        <div className="flex gap-3 justify-center">
          <button
            type="button"
            onClick={handleHardReload}
            className="inline-flex items-center gap-2 px-4 py-2 bg-[#1C1A15] hover:bg-[#332F26] dark:bg-[#FBFAF6] dark:hover:bg-[#E7E3D9] text-[#FBFAF6] dark:text-[#1C1A15] rounded-lg font-medium transition-colors cursor-pointer"
          >
            <RefreshCw className="w-4 h-4" />
            {offlineError
              ? isVi
                ? 'Thử lại'
                : 'Try Again'
              : isVi
                ? 'Tải lại trang'
                : 'Refresh Page'}
          </button>
          <a
            href="/"
            className="inline-flex items-center gap-2 px-4 py-2 bg-slate-100 hover:bg-slate-200 dark:bg-slate-800 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-300 rounded-lg font-medium transition-colors"
          >
            {isVi ? 'Về trang chủ' : 'Go Home'}
          </a>
        </div>
      </div>
    </div>
  );
}

// Hybrid route: renders inside AppLayout when authenticated, or standalone Solva editorial page when visited publicly
function HybridPricingRoute() {
  const { user, isLoading } = useAuth();
  if (isLoading) {
    return <EditorialPageSkeleton />;
  }
  if (user) {
    return (
      <Suspense fallback={<WorkspaceShellSkeleton />}>
        <AppLayout>
          <Suspense fallback={<PageSkeleton />}>
            <PricingPage />
          </Suspense>
        </AppLayout>
      </Suspense>
    );
  }
  return (
    <Suspense fallback={<EditorialPageSkeleton />}>
      <PricingPage />
    </Suspense>
  );
}

// Decision #2: Hybrid /sandbox route — allows unauthenticated guests to run 1-citation quick checks
// immediately inside a clean Solva public shell, while signed-in users get the full AppLayout workspace.
function PublicSandboxShell({ children }: { children: React.ReactNode }) {
  const { i18n } = useTranslation();
  const isVi = (i18n.resolvedLanguage || i18n.language || 'en').startsWith('vi');

  const toggleLanguage = () => {
    const next = isVi ? 'en' : 'vi';
    void i18n.changeLanguage(next);
    try {
      localStorage.setItem('language', next);
      localStorage.setItem('i18nextLng', next);
    } catch {
      // Ignore storage errors
    }
  };

  return (
    <div
      data-testid="public-sandbox-shell"
      className="solva-editorial-root min-h-screen flex flex-col bg-[#FBFAF6] dark:bg-[#141310] text-[#1C1A15] dark:text-[#FBFAF6]"
    >
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-4 focus:left-4 focus:z-[60] focus:px-4 focus:py-2 focus:rounded-lg focus:bg-[#1C1A15] focus:text-[#FBFAF6] dark:focus:bg-[#FBFAF6] dark:focus:text-[#1C1A15] focus:font-medium focus:shadow-lg"
      >
        {isVi ? 'Chuyển đến nội dung chính' : 'Skip to main content'}
      </a>

      <header className="sticky top-0 z-30 border-b border-[#E7E3D9] dark:border-[#332F26] bg-[#FBFAF6]/95 dark:bg-[#141310]/95 backdrop-blur-md">
        <div className="max-w-5xl mx-auto px-4 sm:px-6 h-16 flex items-center justify-between gap-3">
          <div className="flex items-center gap-4 min-w-0">
            <Link
              to="/"
              className="inline-flex items-center gap-2 rounded-lg shrink-0 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#1C1A15] dark:focus-visible:ring-[#FBFAF6]"
            >
              <span className="w-7 h-7 rounded-[7px] bg-white dark:bg-[#1E1C17] border border-[#E7E3D9] dark:border-[#332F26] shadow-sm flex items-center justify-center p-1 shrink-0">
                <img
                  src="/citra-logo.png"
                  alt="CITRA Logo"
                  width={18}
                  height={18}
                  className="object-contain select-none dark:brightness-150"
                />
              </span>
              <span className="font-solva-sans text-[19px] font-medium tracking-[-0.02em] leading-none">
                CITRA
              </span>
            </Link>
            <span className="hidden sm:inline-flex items-center px-2 py-0.5 rounded-md border border-[#E7E3D9] dark:border-[#332F26] bg-[#F4F2EC] dark:bg-[#1E1C17] font-mono text-[10px] font-semibold uppercase tracking-wider text-[#56524A] dark:text-[#A8A296]">
              {isVi ? 'Kiểm tra nhanh miễn phí' : 'Guest Quick Check'}
            </span>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            <button
              type="button"
              onClick={toggleLanguage}
              className="inline-flex items-center gap-1.5 h-9 px-2.5 rounded-lg border border-[#E7E3D9] dark:border-[#332F26] bg-[#F4F2EC] dark:bg-[#1E1C17] text-xs font-mono font-semibold hover:opacity-85 transition-opacity cursor-pointer"
              aria-label={isVi ? 'Switch to English' : 'Chuyển sang Tiếng Việt'}
            >
              <Globe className="h-3.5 w-3.5" />
              <span>{isVi ? 'VI' : 'EN'}</span>
            </button>
            <ThemeToggle
              size="sm"
              className="h-9 w-9 rounded-lg bg-[#F4F2EC] dark:bg-[#1E1C17] border border-[#E7E3D9] dark:border-[#332F26]"
            />
            <Link
              to="/login?redirect=%2Fsandbox"
              className="inline-flex items-center justify-center h-9 px-3 rounded-lg border border-[#E7E3D9] dark:border-[#332F26] bg-white dark:bg-[#1E1C17] text-xs sm:text-sm font-medium hover:bg-[#F4F2EC] dark:hover:bg-[#29261F] transition-colors whitespace-nowrap"
            >
              {isVi ? 'Đăng nhập' : 'Sign in'}
            </Link>
            <Link
              to="/register?redirect=%2Fsandbox"
              className="hidden sm:inline-flex items-center justify-center h-9 px-3.5 rounded-lg bg-[#1C1A15] text-[#FBFAF6] dark:bg-[#FBFAF6] dark:text-[#1C1A15] text-xs sm:text-sm font-medium hover:opacity-90 transition-opacity whitespace-nowrap"
            >
              {isVi ? 'Tạo tài khoản' : 'Create Account'}
            </Link>
          </div>
        </div>
      </header>

      <main
        id="main-content"
        tabIndex={-1}
        className="flex-1 w-full max-w-5xl mx-auto px-4 sm:px-6 py-6 sm:py-8 focus:outline-none"
      >
        {children}
      </main>

      <footer className="border-t border-[#E7E3D9] dark:border-[#332F26] py-4 px-4 sm:px-6 text-center text-xs text-[#56524A] dark:text-[#A8A296]">
        <div className="max-w-5xl mx-auto flex flex-wrap items-center justify-between gap-2">
          <span>
            {isVi
              ? 'CITRA — Công cụ hỗ trợ rà soát trích dẫn học thuật'
              : 'CITRA — Academic Citation Verification'}
          </span>
          <div className="flex items-center gap-4">
            <Link to="/pricing" className="hover:underline underline-offset-4">
              {isVi ? 'Bảng giá' : 'Pricing'}
            </Link>
            <Link to="/privacy" className="hover:underline underline-offset-4">
              {isVi ? 'Bảo mật' : 'Privacy'}
            </Link>
            <Link to="/terms" className="hover:underline underline-offset-4">
              {isVi ? 'Điều khoản' : 'Terms'}
            </Link>
          </div>
        </div>
      </footer>
    </div>
  );
}

export function HybridSandboxRoute() {
  const { user, isLoading } = useAuth();
  if (isLoading) {
    return <EditorialPageSkeleton />;
  }
  if (user) {
    return (
      <Suspense fallback={<WorkspaceShellSkeleton />}>
        <AppLayout>
          <Suspense fallback={<PageSkeleton />}>
            <SandboxPage />
          </Suspense>
        </AppLayout>
      </Suspense>
    );
  }
  return (
    <PublicSandboxShell>
      <Suspense fallback={<PageSkeleton />}>
        <SandboxPage />
      </Suspense>
    </PublicSandboxShell>
  );
}

// Wrap any workspace child component in a Suspense boundary using PageSkeleton as fallback
function withSuspense(LazyComponent: React.ComponentType) {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <LazyComponent />
    </Suspense>
  );
}

function withAuthSuspense(LazyComponent: React.ComponentType) {
  return (
    <Suspense fallback={<AuthPageSkeleton />}>
      <LazyComponent />
    </Suspense>
  );
}

function withEditorialSuspense(LazyComponent: React.ComponentType) {
  return (
    <Suspense fallback={<EditorialPageSkeleton />}>
      <LazyComponent />
    </Suspense>
  );
}

const PAGE_TITLE_ROUTES: Array<{ pattern: string; title: string; titleVi: string }> = [
  { pattern: '/', title: 'Home', titleVi: 'Trang chủ' },
  { pattern: '/home', title: 'Home', titleVi: 'Trang chủ' },
  { pattern: '/login', title: 'Login', titleVi: 'Đăng nhập' },
  { pattern: '/register', title: 'Register', titleVi: 'Đăng ký' },
  { pattern: '/forgot-password', title: 'Forgot Password', titleVi: 'Quên mật khẩu' },
  { pattern: '/activate-account', title: 'Activate Account', titleVi: 'Kích hoạt tài khoản' },
  { pattern: '/reset-password', title: 'Reset Password', titleVi: 'Đặt lại mật khẩu' },
  { pattern: '/dashboard', title: 'Dashboard', titleVi: 'Bảng điều khiển' },
  { pattern: '/upload', title: 'New Check', titleVi: 'Kiểm tra mới' },
  { pattern: '/sandbox', title: 'Live Sandbox', titleVi: 'Thử nghiệm trực tiếp' },
  { pattern: '/sanbox', title: 'Live Sandbox', titleVi: 'Thử nghiệm trực tiếp' },
  { pattern: '/batch-upload', title: 'Batch Check', titleVi: 'Kiểm tra hàng loạt' },
  { pattern: '/verification/processing', title: 'Processing', titleVi: 'Đang xử lý' },
  { pattern: '/verification/processing/:id', title: 'Processing', titleVi: 'Đang xử lý' },
  { pattern: '/verification/report/:id', title: 'Verification Report', titleVi: 'Báo cáo xác minh' },
  { pattern: '/verification/report/:id/issues', title: 'Issues', titleVi: 'Danh mục vấn đề' },
  { pattern: '/verification/report/:id/trace', title: 'Check Details', titleVi: 'Chi tiết kiểm tra' },
  { pattern: '/verification/report/:id/document', title: 'Document Inspector', titleVi: 'Xem trong bài viết' },
  { pattern: '/verification/report/:id/consistency', title: 'Consistency', titleVi: 'Nhất quán trích dẫn' },
  { pattern: '/essay/:id', title: 'Verification Report', titleVi: 'Báo cáo xác minh' },
  { pattern: '/history', title: 'History', titleVi: 'Lịch sử báo cáo' },
  { pattern: '/profile', title: 'Profile', titleVi: 'Hồ sơ cá nhân' },
  { pattern: '/admin/users', title: 'Accounts', titleVi: 'Quản lý tài khoản' },
  { pattern: '/admin/promos', title: 'Promo Codes', titleVi: 'Mã giảm giá' },
  { pattern: '/admin/system', title: 'System Health', titleVi: 'Tình trạng hệ thống' },
  { pattern: '/admin/audit', title: 'Citation Review Log', titleVi: 'Nhật ký duyệt trích dẫn' },
  { pattern: '/settings', title: 'Settings', titleVi: 'Cài đặt' },
  { pattern: '/pricing', title: 'Pricing & Plans', titleVi: 'Bảng giá & Gói dịch vụ' },
  { pattern: '/privacy', title: 'Privacy Policy', titleVi: 'Chính sách bảo mật' },
  { pattern: '/terms', title: 'Terms of Service', titleVi: 'Điều khoản dịch vụ' },
  { pattern: '/billing/checkout', title: 'Checkout', titleVi: 'Thanh toán' },
  { pattern: '/billing/success', title: 'Payment Confirmed', titleVi: 'Thanh toán thành công' },
  { pattern: '/teacher/classes', title: 'My Classes', titleVi: 'Lớp học của tôi' },
  { pattern: '/teacher/classes/:classId', title: 'Class Detail', titleVi: 'Chi tiết lớp học' },
  { pattern: '/teacher/reviews', title: 'Citation Reviews', titleVi: 'Duyệt trích dẫn' },
  { pattern: '/verify/share/:token', title: 'Citation Verification Receipt', titleVi: 'Chứng nhận xác minh trích dẫn' },
];

export const PUBLIC_INDEXABLE_PATHS: ReadonlySet<string> = new Set([
  '/',
  '/pricing',
  '/privacy',
  '/terms',
]);

export function getDocumentTitle(
  pathname: string,
  lang: string = 'en',
  search: string = '',
): string {
  const isVi = Boolean(lang?.startsWith('vi'));

  // [A11Y-12]: Reflect active Report workspace view (?view=document|consistency|graph) in <title>
  if (matchPath({ path: '/verification/report/:id', end: true }, pathname) && search) {
    const view = new URLSearchParams(search).get('view')?.trim().toLowerCase();
    if (view === 'document') {
      return isVi ? 'CITRA - Xem trong bài viết' : 'CITRA - Document Inspector';
    }
    if (view === 'consistency') {
      return isVi ? 'CITRA - Nhất quán trích dẫn' : 'CITRA - Consistency';
    }
    if (view === 'graph') {
      return isVi ? 'CITRA - Sơ đồ trích dẫn' : 'CITRA - Citation Graph';
    }
  }

  for (const route of PAGE_TITLE_ROUTES) {
    if (matchPath({ path: route.pattern, end: true }, pathname)) {
      return `CITRA - ${isVi ? route.titleVi : route.title}`;
    }
  }
  return isVi ? 'CITRA - Không tìm thấy trang' : 'CITRA - Page Not Found';
}

export function syncRobotsMeta(pathname: string): void {
  if (typeof document === 'undefined') return;
  const normalizedPath =
    pathname === '/' ? '/' : pathname.replace(/\/+$/, '') || '/';
  const isPublicIndexable = PUBLIC_INDEXABLE_PATHS.has(normalizedPath);
  const content = isPublicIndexable ? 'index, follow' : 'noindex, nofollow';
  let meta = document.querySelector<HTMLMetaElement>('meta[name="robots"]');
  if (!meta) {
    meta = document.createElement('meta');
    meta.name = 'robots';
    document.head.appendChild(meta);
  }
  meta.content = content;

  // [ROUTE-02]: Strip <link rel="canonical"> on private/noindex routes to avoid conflicting crawler signals
  const existingCanonical = document.querySelector<HTMLLinkElement>('link[rel="canonical"]');
  if (!isPublicIndexable) {
    existingCanonical?.remove();
    return;
  }

  const canonical = existingCanonical ?? document.createElement('link');
  if (!existingCanonical) {
    canonical.rel = 'canonical';
    document.head.appendChild(canonical);
  }
  canonical.href = `https://citra.io.vn${normalizedPath}`;
}

function RootLayout() {
  const { pathname, search } = useLocation();
  const { i18n } = useTranslation();

  useEffect(() => {
    document.title = getDocumentTitle(pathname, i18n.language, search);
    syncRobotsMeta(pathname);
  }, [pathname, search, i18n.language]);

  return <Outlet />;
}

export const appRoutes: RouteObject[] = [
  {
    element: <RootLayout />,
    errorElement: <RouteErrorBoundary />,
    children: [
      // Public & hybrid routes
      {
        path: '/',
        element: withEditorialSuspense(LandingPage),
      },
      {
        path: '/login',
        element: (
          <PublicRoute>
            {withAuthSuspense(LoginPage)}
          </PublicRoute>
        ),
      },
      {
        path: '/register',
        element: (
          <PublicRoute>
            {withAuthSuspense(RegisterPage)}
          </PublicRoute>
        ),
      },
      {
        path: '/forgot-password',
        element: (
          <PublicRoute>
            {withAuthSuspense(ForgotPasswordPage)}
          </PublicRoute>
        ),
      },
      {
        path: '/activate-account',
        element: withAuthSuspense(ActivateAccountPage),
      },
      {
        path: '/reset-password',
        element: withAuthSuspense(ResetPasswordPage),
      },
      {
        path: '/pricing',
        element: <HybridPricingRoute />,
      },
      // Decision #2: Hybrid guest + authenticated 1-Citation Quick Check sandbox
      {
        path: '/sandbox',
        element: <HybridSandboxRoute />,
      },
      {
        path: '/privacy',
        element: withEditorialSuspense(PrivacyPolicyPage),
      },
      {
        path: '/terms',
        element: withEditorialSuspense(TermsOfServicePage),
      },
      {
        path: '/verify/share/:token',
        element: withEditorialSuspense(SharedReportPage),
      },

      // [ROUTE-01]: Hoisted legacy/typo redirects normalize URLs immediately before auth checks
      { path: '/home', element: <Navigate to="/dashboard" replace /> },
      { path: '/sanbox', element: <Navigate to="/sandbox" replace /> },
      { path: '/essay/:id', element: <LegacyEssayRedirect /> },

      // Protected routes with AppLayout (sidebar navigation)
      {
        element: (
          <ProtectedRoute>
            <Suspense fallback={<WorkspaceShellSkeleton />}>
              <AppLayout>
                <Outlet />
              </AppLayout>
            </Suspense>
          </ProtectedRoute>
        ),
        errorElement: <RouteErrorBoundary />,
        children: [
          { path: '/dashboard', element: withSuspense(DashboardPage) },
          { path: '/upload', element: withSuspense(UploadPage) },
          // [BATCH-01]: Allow Basic users to enter /batch-upload so BatchUploadPage renders
          // its inline Pro Upgrade Preview instead of kicking them to /dashboard via cold RBAC
          // (batch_upload capability enforcement remains active inside BatchUploadPage & backend API).
          { path: '/batch-upload', element: withSuspense(BatchUploadPage) },
          { path: '/verification/processing', element: withSuspense(ProcessingPage) },
          { path: '/verification/processing/:id', element: withSuspense(ProcessingPage) },
          { path: '/verification/report/:id', element: withSuspense(EssayPage) },
          {
            path: '/verification/report/:id/issues',
            element: <LegacyReportSubrouteRedirect target="issues" />,
          },
          {
            path: '/verification/report/:id/trace',
            element: (
              <ProtectedRoute requiredCapabilities={['view_logic_trace']}>
                <LegacyReportSubrouteRedirect target="trace" />
              </ProtectedRoute>
            ),
          },
          {
            path: '/verification/report/:id/document',
            element: (
              <ProtectedRoute requiredCapabilities={['view_document_inspector']}>
                <LegacyReportSubrouteRedirect target="document" />
              </ProtectedRoute>
            ),
          },
          {
            path: '/verification/report/:id/consistency',
            element: (
              <ProtectedRoute requiredCapabilities={['view_orphan_detection']}>
                <LegacyReportSubrouteRedirect target="consistency" />
              </ProtectedRoute>
            ),
          },
          { path: '/history', element: withSuspense(HistoryPage) },
          { path: '/profile', element: withSuspense(ProfilePage) },
          {
            path: '/admin/users',
            element: (
              <ProtectedRoute requiredCapabilities={['manage_users']}>
                <Suspense fallback={<PageSkeleton />}>
                  <AccountManagementPage />
                </Suspense>
              </ProtectedRoute>
            ),
          },
          {
            path: '/admin/promos',
            element: (
              <ProtectedRoute requiredCapabilities={['manage_users']}>
                <Suspense fallback={<PageSkeleton />}>
                  <PromoManagementPage />
                </Suspense>
              </ProtectedRoute>
            ),
          },
          {
            path: '/admin/system',
            element: (
              <ProtectedRoute requiredCapabilities={['view_system_health']}>
                <Suspense fallback={<PageSkeleton />}>
                  <SystemHealthPage />
                </Suspense>
              </ProtectedRoute>
            ),
          },
          {
            path: '/admin/audit',
            element: (
              <ProtectedRoute requiredCapabilities={['view_audit_log']}>
                <Suspense fallback={<PageSkeleton />}>
                  <AuditLogPage />
                </Suspense>
              </ProtectedRoute>
            ),
          },
          { path: '/settings', element: withSuspense(SettingsPage) },
          { path: '/billing/checkout', element: withSuspense(StripeDemoCheckoutPage) },
          { path: '/billing/success', element: withSuspense(BillingSuccessPage) },
          // Teacher (v1.15 / Phase 3) — gated by teacher/admin role + view_class_history capability
          {
            path: '/teacher/classes',
            element: (
              <ProtectedRoute
                requiredRoles={['teacher', 'admin']}
                requiredCapabilities={['view_class_history']}
              >
                <Suspense fallback={<PageSkeleton />}>
                  <MyClassesPage />
                </Suspense>
              </ProtectedRoute>
            ),
          },
          {
            path: '/teacher/classes/:classId',
            element: (
              <ProtectedRoute
                requiredRoles={['teacher', 'admin']}
                requiredCapabilities={['view_class_history']}
              >
                <Suspense fallback={<PageSkeleton />}>
                  <ClassDetailPage />
                </Suspense>
              </ProtectedRoute>
            ),
          },
          {
            path: '/teacher/reviews',
            element: (
              <ProtectedRoute
                requiredRoles={['teacher', 'admin']}
                requiredCapabilities={['override_verdict']}
              >
                <Suspense fallback={<PageSkeleton />}>
                  <PendingReviewsPage />
                </Suspense>
              </ProtectedRoute>
            ),
          },
        ],
      },

      // Catch-all 404 page
      {
        path: '*',
        element: withEditorialSuspense(NotFoundPage),
      },
    ],
  },
];

export const router = createBrowserRouter(appRoutes);

if (typeof document !== 'undefined' && typeof window !== 'undefined') {
  installChunkErrorHandlers();
  const initialLang =
    document.documentElement.getAttribute('lang') || 'en';
  document.title = getDocumentTitle(
    window.location.pathname,
    initialLang,
    window.location.search,
  );
}

/* ============================================================
   Router Export with AuthProvider
   Wrap router with AuthProvider for authentication context
   ============================================================ */
export { AuthProvider };
