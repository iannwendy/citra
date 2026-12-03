import { useState, useEffect, useRef } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import {
  useAuth,
  useDemoMode,
  resolveSafeAuthRedirect,
  buildAuthFunnelSearch,
} from '@/contexts/AuthContext';
import { api } from '@/api/client';
import { formatUserError, resolveAcademicLang } from '@/lib/academicTaxonomy';
import { AuthSplitShell } from '@/components/AuthSplitShell';
import { GoogleAuthButton } from '@/components/GoogleAuthButton';
import {
  Eye,
  EyeOff,
  AlertCircle,
  AlertTriangle,
  ArrowRight,
  Lock,
  User,
  KeyRound,
  Check,
  CheckCircle2,
  Mail,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import {
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
} from '@/components/ui/card';
import { Alert, AlertDescription } from '@/components/ui/alert';
import { IconSwap, useErrorShake } from '@/components/ui/transitions';

type LoginErrorState =
  | { kind: 'i18n'; key: string }
  | {
      kind: 'api';
      err: unknown;
      fallbackKey?: string;
      fallbackVi?: string;
      fallbackEn?: string;
    }
  | { kind: 'text'; text: string }
  | null;

function getRedirectNotice(
  redirectTarget: string | null,
  lang: 'vi' | 'en',
): string | null {
  if (!redirectTarget) return null;
  if (redirectTarget.startsWith('/billing/checkout')) {
    const qs = redirectTarget.includes('?') ? redirectTarget.split('?')[1] : '';
    const params = new URLSearchParams(qs);
    const plan = (params.get('plan') || '').toLowerCase();
    const billing = (params.get('billing') || '').toLowerCase();
    const planLabel = plan === 'ultra' ? 'CITRA Ultra' : plan === 'pro' ? 'CITRA Pro' : 'CITRA';
    const cycleLabelVi = billing === 'monthly' ? 'theo tháng' : 'theo năm';
    const cycleLabelEn = billing === 'monthly' ? 'Monthly' : 'Annual';
    if (plan === 'pro' || plan === 'ultra') {
      return lang === 'vi'
        ? `Đăng nhập để tiếp tục nâng cấp gói ${planLabel} (${cycleLabelVi}).`
        : `Sign in to continue upgrading to ${planLabel} (${cycleLabelEn}).`;
    }
    return lang === 'vi'
      ? 'Đăng nhập để tiếp tục hoàn tất thanh toán gói cước của bạn.'
      : 'Sign in to continue to checkout.';
  }
  return lang === 'vi'
    ? 'Đăng nhập để tiếp tục truy cập trang bạn vừa chọn.'
    : 'Sign in to continue where you left off.';
}

export function LoginPage() {
  const { t, i18n } = useTranslation();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const { login, clearSessionExpired } = useAuth();
  const backendDemoMode = useDemoMode();
  const isDemoMode = backendDemoMode || import.meta.env.VITE_DEMO_MODE === 'true';

  // [EDGE-05]: Consume transient sessionExpired flag once /login has mounted so
  // subsequent guest navigation does not falsely re-append ?reason=expired.
  useEffect(() => {
    clearSessionExpired?.();
  }, [clearSessionExpired]);

  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [rememberMe, setRememberMe] = useState(true);
  const [showPassword, setShowPassword] = useState(false);
  const [focusedField, setFocusedField] = useState<'username' | 'password' | null>(null);
  const [invalidField, setInvalidField] = useState<
    'username' | 'password' | 'credentials' | null
  >(null);
  const [capsLockOn, setCapsLockOn] = useState(false);
  const [errorState, setErrorState] = useState<LoginErrorState>(null);
  const [needsActivation, setNeedsActivation] = useState(false);
  const [resending, setResending] = useState(false);
  const [resentSuccessKey, setResentSuccessKey] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [copiedDemo, setCopiedDemo] = useState(false);
  const [mounted, setMounted] = useState(false);
  const submittingRef = useRef(false);
  const { isShaking, triggerError: triggerShake } = useErrorShake();

  useEffect(() => {
    const raf = window.requestAnimationFrame(() => setMounted(true));
    return () => window.cancelAnimationFrame(raf);
  }, []);

  const lang = resolveAcademicLang(i18n.language);
  const activatedParam = searchParams.get('activated') === '1';
  const resetParam = searchParams.get('reset') === '1';
  const sessionExpiredParam = searchParams.get('reason') === 'expired';
  const safeRedirect = resolveSafeAuthRedirect(searchParams);
  const funnelSearch = buildAuthFunnelSearch(searchParams);
  const redirectNotice = getRedirectNotice(safeRedirect, lang);
  const isEmailFormat = username.includes('@');

  // Derive localized error dynamically so live EN<->VI switches re-translate immediately ([AUTH-04])
  const error = !errorState
    ? ''
    : errorState.kind === 'i18n'
      ? t(errorState.key)
      : errorState.kind === 'text'
        ? errorState.text
        : formatUserError(
            errorState.err,
            lang,
            errorState.fallbackKey
              ? t(errorState.fallbackKey)
              : lang === 'vi'
                ? errorState.fallbackVi
                : errorState.fallbackEn,
          );
  const resentSuccess = resentSuccessKey ? t(resentSuccessKey) : '';

  const handleFillDemo = () => {
    setUsername('admin');
    setPassword('admin123');
    setErrorState(null);
    setInvalidField(null);
    setNeedsActivation(false);
    setResentSuccessKey(null);
    setCopiedDemo(true);
    window.setTimeout(() => setCopiedDemo(false), 1800);
  };

  const handlePasswordKeyEvent = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (typeof e.getModifierState === 'function') {
      setCapsLockOn(e.getModifierState('CapsLock'));
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submittingRef.current) return;

    setErrorState(null);
    setInvalidField(null);
    setNeedsActivation(false);
    setResentSuccessKey(null);

    if (!username.trim()) {
      triggerShake();
      setInvalidField('username');
      setErrorState({ kind: 'i18n', key: 'auth.loginMissingIdentifier' });
      return;
    }

    if (!password) {
      triggerShake();
      setInvalidField('password');
      setErrorState({ kind: 'i18n', key: 'auth.loginMissingPassword' });
      return;
    }

    submittingRef.current = true;
    setLoading(true);

    try {
      if (rememberMe) {
        await login(username.trim(), password);
      } else {
        await login(username.trim(), password, { rememberMe: false });
      }
      navigate(safeRedirect ?? '/dashboard');
    } catch (err) {
      triggerShake();
      const rawMsg = err instanceof Error ? err.message : '';
      if (rawMsg.includes('ACCOUNT_NOT_ACTIVATED')) {
        // [AUTH-09] Do not mark inputs red when account simply awaits email activation
        setInvalidField(null);
        setNeedsActivation(true);
        setErrorState({ kind: 'i18n', key: 'auth.accountNotActivatedDesc' });
      } else if (rawMsg.includes('ACCOUNT_DEACTIVATED')) {
        setInvalidField('credentials');
        setErrorState({
          kind: 'api',
          err: rawMsg.replace('ACCOUNT_DEACTIVATED: ', ''),
          fallbackKey: 'auth.loginError',
        });
      } else {
        setInvalidField('credentials');
        setErrorState({
          kind: 'api',
          err,
          fallbackKey: 'auth.loginError',
        });
      }
    } finally {
      submittingRef.current = false;
      setLoading(false);
    }
  };

  const handleResendActivation = async () => {
    if (!username.trim() || resending) return;
    setResending(true);
    setResentSuccessKey(null);
    try {
      await api.resendActivation(username.trim(), lang);
      setResentSuccessKey('auth.activationResentSuccess');
      setErrorState(null);
      setNeedsActivation(false);
    } catch (err) {
      setErrorState({
        kind: 'api',
        err,
        fallbackVi: 'Không thể gửi lại email kích hoạt. Vui lòng thử lại sau.',
        fallbackEn: 'Failed to resend activation email. Please try again.',
      });
    } finally {
      setResending(false);
    }
  };

  const usernameInvalid =
    Boolean(error) &&
    (invalidField === 'username' || invalidField === 'credentials');
  const passwordInvalid =
    Boolean(error) &&
    (invalidField === 'password' || invalidField === 'credentials');

  const getSolvaInputBorderClasses = (invalid: boolean) =>
    invalid
      ? 'is-error border-red-600 dark:border-red-400 focus-visible:ring-2 focus-visible:ring-red-600/20 dark:focus-visible:ring-red-400/25 focus-visible:border-red-600 dark:focus-visible:border-red-400 placeholder:text-[#78736A] dark:placeholder:text-[#969084]'
      : 'border-[#E7E3D9] dark:border-[#332F26] focus-visible:ring-2 focus-visible:ring-[#1C1A15]/15 dark:focus-visible:ring-[#FBFAF6]/20 focus-visible:border-[#1C1A15] dark:focus-visible:border-[#FBFAF6] placeholder:text-[#78736A] dark:placeholder:text-[#969084]';

  return (
    <AuthSplitShell>
      <Card
        style={{
          backgroundColor: 'var(--solva-card-elevated)',
          borderColor: 'var(--solva-border)',
        }}
        className="solva-glass-ring p-0 overflow-hidden border rounded-[18px] transition-all duration-300"
      >
        {/* Top Solva Editorial Hairline Accent */}
        <div
          style={{
            background:
              'linear-gradient(90deg, var(--solva-ink) 0%, #10B981 55%, var(--solva-border) 100%)',
          }}
          className="h-[3px] w-full opacity-85"
        />

        <CardHeader className="space-y-2.5 pb-4 sm:pb-5 pt-5 sm:pt-6 px-5 sm:px-7">
          {/* Eyebrow Row */}
          <div className="flex flex-wrap items-center justify-between gap-x-2 gap-y-1.5">
            <div
              style={{
                backgroundColor: 'var(--solva-surface)',
                borderColor: 'var(--solva-border)',
                color: 'var(--solva-ink)',
              }}
              className="inline-flex items-center gap-1.5 px-2 sm:px-2.5 py-1 rounded-[6px] border font-mono text-[10px] uppercase tracking-wider font-semibold whitespace-nowrap shrink-0"
            >
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse shrink-0" />
              <Lock className="h-3 w-3 shrink-0 opacity-80" />
              <span>{t('auth.loginTitle')}</span>
            </div>

            <span
              style={{ color: 'var(--solva-muted)' }}
              className="inline-flex items-center gap-1 font-solva-sans text-[11px] shrink-0"
            >
              {isDemoMode ? (
                <>
                  <AlertTriangle className="h-3.5 w-3.5 text-amber-600 dark:text-amber-400 shrink-0" />
                  <span>
                    {lang === 'vi' ? 'Môi trường Demo' : 'Public Demo'}
                  </span>
                </>
              ) : (
                <>
                  <ShieldCheck className="h-3.5 w-3.5 text-emerald-600 dark:text-emerald-400 shrink-0" />
                  <span>
                    {lang === 'vi' ? 'Bảo mật dữ liệu · Riêng tư' : 'Private & Secure'}
                  </span>
                </>
              )}
            </span>
          </div>

          {/* Sentient Light Editorial Semantic H1 ([AUTH-05]) */}
          <h1
            style={{
              color: 'var(--solva-ink)',
              opacity: mounted ? 1 : 0.01,
              transform: mounted ? 'translate3d(0, 0, 0)' : 'translate3d(0, 12px, 0)',
              transition:
                'opacity 520ms cubic-bezier(0.22, 1, 0.36, 1), transform 520ms cubic-bezier(0.22, 1, 0.36, 1)',
            }}
            className={`font-solva-serif font-light text-[30px] sm:text-[34px] pt-0.5 ${
              lang === 'vi'
                ? 'leading-[1.15] tracking-[-0.03em]'
                : 'leading-[1.08] tracking-[-0.04em]'
            }`}
          >
            {t('auth.welcomeBack').normalize('NFC')}
          </h1>

          <CardDescription
            style={{ color: 'var(--solva-muted)' }}
            className="font-solva-sans text-[14px] sm:text-[15px] leading-relaxed"
          >
            {t('auth.signInSubtitle')}
          </CardDescription>
        </CardHeader>

        <CardContent className="px-5 sm:px-7 pb-5 sm:pb-6">
          {/* Public Demo Environment Notice (Decision #1, [SEC-01]) */}
          {isDemoMode && (
            <Alert
              role="status"
              data-testid="login-public-demo-banner"
              className="mb-4 px-3.5 py-2.5 rounded-[12px] border-amber-300/90 dark:border-amber-800/80 bg-amber-50/90 dark:bg-amber-950/45 text-amber-900 dark:text-amber-200 flex items-start gap-2.5 [&>svg]:static [&>svg]:mt-0.5 [&>svg]:shrink-0 [&>svg~*]:pl-0 [&>svg+div]:translate-y-0"
            >
              <AlertTriangle className="h-4 w-4 text-amber-600 dark:text-amber-400" />
              <AlertDescription className="text-xs sm:text-[13px] font-medium text-amber-900 dark:text-amber-200">
                {lang === 'vi'
                  ? 'Môi trường Demo Công khai — Không tải lên luận văn mật'
                  : 'Public Demo — Do not upload confidential theses'}
              </AlertDescription>
            </Alert>
          )}

          {/* Session Expired Notice ([EDGE-05]) */}
          {sessionExpiredParam && !error && !activatedParam && !resetParam && !resentSuccess && (
            <Alert
              role="status"
              data-testid="login-session-expired-banner"
              className="mb-4 px-3.5 py-2.5 rounded-[12px] border-amber-300/90 dark:border-amber-800/80 bg-amber-50/85 dark:bg-amber-950/40 text-amber-900 dark:text-amber-200 flex items-start gap-2.5 [&>svg]:static [&>svg]:mt-0.5 [&>svg]:shrink-0 [&>svg~*]:pl-0 [&>svg+div]:translate-y-0"
            >
              <AlertCircle className="h-4 w-4 text-amber-600 dark:text-amber-400" />
              <AlertDescription className="text-xs sm:text-sm font-medium text-amber-900 dark:text-amber-200">
                {lang === 'vi'
                  ? 'Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại để tiếp tục.'
                  : 'Your session has expired. Please sign in again to continue.'}
              </AlertDescription>
            </Alert>
          )}
          {/* Preserved Redirect Intent Banner */}
          {redirectNotice && !error && !activatedParam && !resetParam && !resentSuccess && (
            <Alert
              data-testid="login-redirect-banner"
              className="mb-4 px-3.5 py-2.5 rounded-[12px] border-[#E7E3D9] dark:border-[#332F26] bg-[#F4F2EC] dark:bg-[#1E1C17] flex items-start gap-2.5 [&>svg]:static [&>svg]:mt-0.5 [&>svg]:shrink-0 [&>svg~*]:pl-0 [&>svg+div]:translate-y-0"
            >
              <Sparkles className="h-4 w-4 text-emerald-600 dark:text-emerald-400" />
              <AlertDescription
                style={{ color: 'var(--solva-ink)' }}
                className="text-xs sm:text-sm font-medium"
              >
                {redirectNotice}
              </AlertDescription>
            </Alert>
          )}

          {/* Activated or Password Reset Success Banner */}
          {(activatedParam || resetParam || resentSuccess) && !error && (
            <Alert className="mb-4 px-3.5 py-2.5 rounded-[12px] border-emerald-500/30 bg-emerald-500/10 text-emerald-900 dark:text-emerald-200 animate-debugger-switch flex items-start gap-2.5 [&>svg]:static [&>svg]:mt-0.5 [&>svg]:shrink-0 [&>svg~*]:pl-0 [&>svg+div]:translate-y-0">
              <CheckCircle2 className="h-4 w-4 text-emerald-600 dark:text-emerald-400" />
              <AlertDescription className="text-xs sm:text-sm font-medium text-emerald-900 dark:text-emerald-200">
                {resentSuccess
                  ? resentSuccess
                  : activatedParam
                    ? t('auth.activatedBanner')
                    : t('auth.passwordResetBanner')}
              </AlertDescription>
            </Alert>
          )}

          {/* Error Message */}
          {error && (
            <Alert
              id="login-form-error"
              variant="destructive"
              className="mb-4 px-3.5 py-2.5 rounded-[12px] animate-error-shake flex items-start gap-2.5 [&>svg]:static [&>svg]:mt-0.5 [&>svg]:shrink-0 [&>svg~*]:pl-0 [&>svg+div]:translate-y-0"
            >
              <AlertCircle className="h-4 w-4" />
              <AlertDescription className="text-xs sm:text-sm font-medium">
                {error}
              </AlertDescription>
            </Alert>
          )}

          {/* Login Form (Contains ZERO <button><svg> before #password Eye toggle) */}
          <form onSubmit={handleSubmit} noValidate className="space-y-4">
            {/* Email or Username Input */}
            <div className="space-y-1.5">
              <div className="flex items-center justify-between gap-2">
                <Label
                  htmlFor="username"
                  style={{ color: 'var(--solva-ink)' }}
                  className="font-mono text-[11px] font-semibold uppercase tracking-wider"
                >
                  {t('auth.emailOrUsername')}
                </Label>
                {username.trim().length > 0 && (
                  <span
                    style={{
                      backgroundColor: 'var(--solva-surface)',
                      borderColor: 'var(--solva-border)',
                      color: 'var(--solva-muted)',
                    }}
                    className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[9px] font-mono font-semibold border whitespace-nowrap"
                  >
                    <span className="w-1.5 h-1.5 rounded-full bg-emerald-500" />
                    {isEmailFormat
                      ? 'EMAIL'
                      : lang === 'vi'
                        ? 'TÊN ĐĂNG NHẬP'
                        : 'USERNAME'}
                  </span>
                )}
              </div>

              <div className="relative">
                <div
                  style={{
                    color:
                      focusedField === 'username'
                        ? 'var(--solva-ink)'
                        : 'var(--solva-muted)',
                  }}
                  className="pointer-events-none z-10 absolute left-3.5 top-1/2 -translate-y-1/2 transition-colors duration-200"
                >
                  {isEmailFormat ? (
                    <Mail className="h-4 w-4" />
                  ) : (
                    <User className="h-4 w-4" />
                  )}
                </div>
                <Input
                  id="username"
                  type="text"
                  value={username}
                  aria-invalid={usernameInvalid}
                  aria-describedby={usernameInvalid ? 'login-form-error' : undefined}
                  onFocus={() => setFocusedField('username')}
                  onBlur={() => setFocusedField(null)}
                  onChange={(e) => {
                    setUsername(e.target.value);
                    if (errorState) setErrorState(null);
                    if (invalidField) setInvalidField(null);
                  }}
                  required
                  autoComplete="username"
                  style={{
                    backgroundColor:
                      focusedField === 'username'
                        ? 'var(--solva-card-elevated)'
                        : 'var(--solva-surface)',
                    color: 'var(--solva-ink)',
                  }}
                  className={`t-input ${getSolvaInputBorderClasses(usernameInvalid)} ${isShaking ? 'is-shaking' : ''} h-11 pl-10 rounded-[11px] font-solva-sans text-[14px] transition-all duration-200`}
                  placeholder={t('auth.emailOrUsernamePlaceholder')}
                />
              </div>
            </div>

            {/* Password Input (Tab order: #username -> #password -> Show toggle -> Keep signed in -> Forgot password [AUTH-03]) */}
            <div className="space-y-1.5">
              <div className="flex items-center justify-between gap-2">
                <Label
                  htmlFor="password"
                  style={{ color: 'var(--solva-ink)' }}
                  className="font-mono text-[11px] font-semibold uppercase tracking-wider"
                >
                  {t('auth.password')}
                </Label>
                {capsLockOn && (
                  <span className="px-1.5 py-0.5 rounded bg-amber-500/15 text-amber-700 dark:text-amber-300 border border-amber-500/25 font-mono text-[9px] font-semibold whitespace-nowrap">
                    CAPS LOCK
                  </span>
                )}
              </div>

              <div className="relative">
                <div
                  style={{
                    color:
                      focusedField === 'password'
                        ? 'var(--solva-ink)'
                        : 'var(--solva-muted)',
                  }}
                  className="pointer-events-none z-10 absolute left-3.5 top-1/2 -translate-y-1/2 transition-colors duration-200"
                >
                  <KeyRound className="h-4 w-4" />
                </div>
                <Input
                  id="password"
                  type={showPassword ? 'text' : 'password'}
                  value={password}
                  aria-invalid={passwordInvalid}
                  aria-describedby={passwordInvalid ? 'login-form-error' : undefined}
                  onFocus={() => setFocusedField('password')}
                  onBlur={() => {
                    setFocusedField(null);
                    setCapsLockOn(false);
                  }}
                  onKeyDown={handlePasswordKeyEvent}
                  onKeyUp={handlePasswordKeyEvent}
                  onChange={(e) => {
                    setPassword(e.target.value);
                    if (errorState) setErrorState(null);
                    if (invalidField) setInvalidField(null);
                  }}
                  required
                  autoComplete="current-password"
                  style={{
                    backgroundColor:
                      focusedField === 'password'
                        ? 'var(--solva-card-elevated)'
                        : 'var(--solva-surface)',
                    color: 'var(--solva-ink)',
                  }}
                  className={`t-input ${getSolvaInputBorderClasses(passwordInvalid)} ${isShaking ? 'is-shaking' : ''} h-11 pl-10 pr-11 rounded-[11px] font-solva-sans text-[14px] transition-all duration-200`}
                  placeholder={
                    lang === 'vi'
                      ? 'Nhập mật khẩu của bạn'
                      : 'Enter your password'
                  }
                />
                {/* IMPORTANT: First <button> with <svg> in DOM for E2E test compatibility */}
                <button
                  type="button"
                  onClick={() => setShowPassword(!showPassword)}
                  aria-label={
                    lang === 'vi'
                      ? showPassword
                        ? 'Ẩn mật khẩu'
                        : 'Hiện mật khẩu'
                      : showPassword
                        ? 'Hide password'
                        : 'Show password'
                  }
                  title={
                    lang === 'vi'
                      ? showPassword
                        ? 'Ẩn mật khẩu'
                        : 'Hiện mật khẩu'
                      : showPassword
                        ? 'Hide password'
                        : 'Show password'
                  }
                  style={{ color: 'var(--solva-muted)' }}
                  className="z-10 absolute right-2.5 top-1/2 -translate-y-1/2 p-1.5 rounded-[8px] hover:bg-[#ECE9E0] dark:hover:bg-[#29261F] hover:text-[#1C1A15] dark:hover:text-[#FBFAF6] transition-colors cursor-pointer"
                >
                  <IconSwap
                    active={showPassword}
                    iconA={<Eye className="h-4 w-4" />}
                    iconB={<EyeOff className="h-4 w-4" />}
                  />
                </button>
              </div>

              {/* Lab-safe session persistence toggle ([AUTH-11]) + Forgot Password link ([AUTH-03]) */}
              <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                <label
                  htmlFor="remember-me"
                  style={{ color: 'var(--solva-muted)' }}
                  className="inline-flex items-center gap-2 text-xs font-solva-sans cursor-pointer select-none"
                >
                  <input
                    id="remember-me"
                    data-testid="login-remember-me"
                    type="checkbox"
                    checked={rememberMe}
                    onChange={(e) => setRememberMe(e.target.checked)}
                    className="h-3.5 w-3.5 rounded border-[#D4CFC3] dark:border-[#3F3A30] accent-[#1C1A15] dark:accent-[#FBFAF6] cursor-pointer"
                  />
                  <span>
                    {lang === 'vi'
                      ? 'Duy trì đăng nhập trên thiết bị này'
                      : 'Keep me signed in on this device'}
                  </span>
                </label>

                <Link
                  to="/forgot-password"
                  style={{ color: 'var(--solva-muted)' }}
                  className="font-solva-sans text-xs font-medium hover:text-[#1C1A15] dark:hover:text-[#FBFAF6] hover:underline underline-offset-4 transition-colors"
                >
                  {t('auth.forgotPasswordLink')}
                </Link>
              </div>
            </div>

            {/* Resend Activation Action Box (placed after #password toggle in DOM) */}
            {needsActivation && (
              <div className="rounded-[12px] bg-amber-500/10 border border-amber-500/25 p-3.5 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-2.5 animate-debugger-switch">
                <div className="text-xs text-amber-900 dark:text-amber-200 font-medium">
                  {t('auth.accountNotActivatedTitle')}
                </div>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={resending}
                  onClick={handleResendActivation}
                  className="h-8 px-3 text-xs font-semibold border-amber-400/60 dark:border-amber-700 text-amber-900 dark:text-amber-100 hover:bg-amber-500/15 cursor-pointer shrink-0"
                >
                  <Mail className="h-3.5 w-3.5 mr-1.5" />
                  <span>
                    {resending
                      ? t('auth.resendingActivation')
                      : t('auth.resendActivationBtn')}
                  </span>
                </Button>
              </div>
            )}

            {/* Primary Solva Vertical Slot-Roll Submit Button */}
            <button
              type="submit"
              disabled={loading}
              style={{
                backgroundColor: 'var(--solva-btn-bg)',
                color: 'var(--solva-btn-fg)',
              }}
              className="group relative w-full h-[46px] px-5 rounded-[11px] font-solva-sans text-[14px] font-medium flex items-center justify-center gap-2 shadow-sm hover:shadow-md transition-[transform,box-shadow,opacity] duration-200 active:scale-[0.985] disabled:opacity-55 disabled:pointer-events-none cursor-pointer select-none mt-2"
            >
              {loading ? (
                <>
                  <div className="h-4 w-4 border-2 border-current/30 border-t-current rounded-full animate-spin" />
                  <span>{lang === 'vi' ? 'Đang đăng nhập...' : 'Signing in...'}</span>
                </>
              ) : (
                <span className="relative h-[22px] overflow-hidden flex flex-col items-center">
                  <span className="flex flex-col transition-transform duration-300 ease-[cubic-bezier(0.22,1,0.36,1)] group-hover:-translate-y-[22px]">
                    <span className="h-[22px] flex items-center justify-center whitespace-nowrap gap-2">
                      <span>{t('auth.signIn')}</span>
                      <ArrowRight className="h-4 w-4 transition-transform duration-200 group-hover:translate-x-0.5" />
                    </span>
                    <span
                      className="h-[22px] flex items-center justify-center whitespace-nowrap gap-2"
                      aria-hidden="true"
                    >
                      <span>{t('auth.signIn')}</span>
                      <ArrowRight className="h-4 w-4 translate-x-0.5" />
                    </span>
                  </span>
                </span>
              )}
            </button>
          </form>

          {/* Google OAuth Sign-In (placed after form so #password Eye toggle remains first SVG button) */}
          <GoogleAuthButton
            redirectTo={safeRedirect}
            rememberMe={rememberMe}
            onError={(msg) => {
              setInvalidField(null);
              if (!msg) setErrorState(null);
            }}
            onErrorDetail={(rawErr) => {
              setInvalidField(null);
              if (!rawErr) {
                setErrorState(null);
                return;
              }
              if (typeof rawErr === 'object' && 'key' in rawErr) {
                setErrorState({ kind: 'i18n', key: String((rawErr as { key: unknown }).key) });
              } else {
                setErrorState({
                  kind: 'api',
                  err: rawErr,
                  fallbackKey: 'auth.googleLoginError',
                });
              }
            }}
            disabled={loading}
          />

          {/* Create Account Link */}
          <div
            style={{
              borderColor: 'var(--solva-border)',
              color: 'var(--solva-muted)',
            }}
            className="mt-5 pt-4 border-t text-center font-solva-sans text-xs sm:text-sm"
          >
            <span>{t('auth.noAccountPrompt')} </span>
            <Link
              to={`/register${funnelSearch}`}
              style={{ color: 'var(--solva-ink)' }}
              className="font-semibold underline underline-offset-4 decoration-[#1C1A15]/35 dark:decoration-[#FBFAF6]/35 hover:decoration-current transition-colors"
            >
              {t('auth.createAccountLink')}
            </Link>
          </div>
        </CardContent>

        {/* Demo Credentials Dock (Interactive Role Workspace Quick-Fill) */}
        {import.meta.env.VITE_DEMO_MODE === 'true' && (
          <CardFooter
            style={{
              backgroundColor: 'var(--solva-surface)',
              borderColor: 'var(--solva-border)',
            }}
            className="px-5 sm:px-7 py-3.5 border-t flex flex-col items-stretch gap-2.5"
          >
            <div className="flex items-center justify-between gap-2">
              <div
                style={{ color: 'var(--solva-ink)' }}
                className="flex items-center gap-1.5 text-xs font-solva-sans font-semibold"
              >
                <KeyRound className="h-3.5 w-3.5 shrink-0 opacity-80" />
                <span>{t('auth.demoCredentials')}</span>
              </div>
              <button
                type="button"
                onClick={handleFillDemo}
                style={{
                  backgroundColor: 'var(--solva-card-elevated)',
                  borderColor: 'var(--solva-border)',
                  color: 'var(--solva-ink)',
                }}
                className="inline-flex items-center gap-1.5 h-7 px-2.5 text-[11px] font-mono font-semibold rounded-[7px] border hover:opacity-85 transition-opacity cursor-pointer shrink-0 shadow-sm"
              >
                {copiedDemo ? (
                  <>
                    <Check className="h-3 w-3 text-emerald-600 dark:text-emerald-400" />
                    <span>{lang === 'vi' ? 'Đã điền' : 'Filled'}</span>
                  </>
                ) : (
                  <span>{lang === 'vi' ? 'Điền nhanh' : 'Quick Fill'}</span>
                )}
              </button>
            </div>

            <div className="grid grid-cols-2 gap-2 font-mono">
              <div
                style={{
                  backgroundColor: 'var(--solva-card-elevated)',
                  borderColor: 'var(--solva-border)',
                }}
                className="px-3 py-2 rounded-[9px] border flex flex-col gap-0.5"
              >
                <span
                  style={{ color: 'var(--solva-muted)' }}
                  className="text-[10px] uppercase tracking-wider"
                >
                  {t('auth.username')}
                </span>
                <span
                  style={{ color: 'var(--solva-ink)' }}
                  className="text-xs font-semibold"
                >
                  admin
                </span>
              </div>
              <div
                style={{
                  backgroundColor: 'var(--solva-card-elevated)',
                  borderColor: 'var(--solva-border)',
                }}
                className="px-3 py-2 rounded-[9px] border flex flex-col gap-0.5"
              >
                <span
                  style={{ color: 'var(--solva-muted)' }}
                  className="text-[10px] uppercase tracking-wider"
                >
                  {t('auth.password')}
                </span>
                <span
                  style={{ color: 'var(--solva-ink)' }}
                  className="text-xs font-semibold"
                >
                  admin123
                </span>
              </div>
            </div>
          </CardFooter>
        )}
      </Card>
    </AuthSplitShell>
  );
}
