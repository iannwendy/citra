import { useState, useEffect, useRef } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import {
  Sparkles,
  Lock,
  Mail,
  Check,
  CheckCircle2,
  ShieldCheck,
  AlertCircle,
  Loader2,
  X,
} from 'lucide-react';
import { useAuth } from '@/contexts/AuthContext';
import { api } from '@/api/client';
import { validatePasswordClient } from '@/lib/utils';
import { formatUserError, resolveAcademicLang } from '@/lib/academicTaxonomy';
import { isCommonWeakPassword } from '@/components/AuthSplitShell';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Alert, AlertDescription } from '@/components/ui/alert';
import { useModalA11y } from '@/hooks/useModalA11y';

export function GoogleOnboardingModal() {
  const { t, i18n } = useTranslation();
  const lang = resolveAcademicLang(i18n.resolvedLanguage || i18n.language);
  const location = useLocation();
  const { user, refreshUser } = useAuth();

  const [open, setOpen] = useState(false);
  const [username, setUsername] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [privacyConsent, setPrivacyConsent] = useState(false);
  const [consentShake, setConsentShake] = useState(false);
  const [saving, setSaving] = useState(false);
  const [sendingEmail, setSendingEmail] = useState(false);
  const submittingRef = useRef(false);
  const [errorState, setErrorState] = useState<
    | { kind: 'i18n'; key: string }
    | { kind: 'bilingual'; vi: string; en: string }
    | { kind: 'pw'; password: string }
    | { kind: 'api'; err: unknown; fallbackVi: string; fallbackEn: string }
    | null
  >(null);
  const [emailSentTarget, setEmailSentTarget] = useState<string | null>(null);

  const error = !errorState
    ? ''
    : errorState.kind === 'i18n'
      ? t(errorState.key)
      : errorState.kind === 'bilingual'
        ? lang === 'vi'
          ? errorState.vi
          : errorState.en
        : errorState.kind === 'pw'
          ? validatePasswordClient(errorState.password, lang).error ||
            (lang === 'vi' ? 'Mật khẩu không hợp lệ.' : 'Invalid password.')
          : formatUserError(
              errorState.err,
              lang,
              lang === 'vi' ? errorState.fallbackVi : errorState.fallbackEn,
            );

  const emailSentMsg = emailSentTarget
    ? lang === 'vi'
      ? `Đã gửi liên kết đặt mật khẩu tới ${emailSentTarget}!`
      : `Password setup link sent to ${emailSentTarget}!`
    : '';

  const requiresPrivacyConsent = Boolean(user && !user.privacy_consented_at);

  useEffect(() => {
    if (!user?.needs_onboarding) {
      setOpen(false);
      return;
    }
    // Don't cover the Profile, Privacy Policy, or Terms of Service page
    if (
      location.pathname === '/profile' ||
      location.pathname === '/privacy' ||
      location.pathname === '/terms'
    ) {
      setOpen(false);
      return;
    }
    const dismissKey = `google_onboarding_dismissed_${user.id}`;
    if (sessionStorage.getItem(dismissKey) === '1' && user.privacy_consented_at) {
      setOpen(false);
      return;
    }
    setUsername(user.username || '');
    setPrivacyConsent(Boolean(user.privacy_consented_at));
    setOpen(true);
  }, [user, location.pathname]);

  const dismiss = () => {
    if (user) sessionStorage.setItem(`google_onboarding_dismissed_${user.id}`, '1');
    setOpen(false);
  };
  const { dialogProps, titleId } = useModalA11y<HTMLDivElement>(open && !!user, dismiss);

  if (!open || !user) return null;

  const handleDismiss = dismiss;

  const handleSendEmailLink = async () => {
    if (sendingEmail) return;
    setErrorState(null);
    setEmailSentTarget(null);
    setSendingEmail(true);
    try {
      await api.sendPasswordSetupEmail(lang);
      setEmailSentTarget(user.email || user.username);
    } catch (err) {
      setErrorState({
        kind: 'api',
        err,
        fallbackVi: 'Không thể gửi email. Vui lòng thử lại.',
        fallbackEn: 'Could not send email. Please try again.',
      });
    } finally {
      setSendingEmail(false);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submittingRef.current) return;
    setErrorState(null);

    const trimmedUsername = username.trim();
    if (
      trimmedUsername.length < 3 ||
      trimmedUsername.length > 50 ||
      !/^[a-zA-Z0-9._-]+$/.test(trimmedUsername) ||
      /^[._-]|[._-]$/.test(trimmedUsername) ||
      trimmedUsername.includes('..')
    ) {
      setErrorState({
        kind: 'bilingual',
        vi: 'Tên đăng nhập dài 3–50 ký tự, chỉ dùng chữ không dấu, số và . _ - (không đặt ký tự đặc biệt ở đầu/cuối).',
        en: "Use 3–50 letters, numbers, dots, underscores, or hyphens — don't start or end with a symbol.",
      });
      return;
    }

    if (newPassword) {
      const pwCheck = validatePasswordClient(newPassword, lang);
      if (!pwCheck.valid) {
        setErrorState({ kind: 'pw', password: newPassword });
        return;
      }
      if (isCommonWeakPassword(newPassword)) {
        setErrorState({
          kind: 'bilingual',
          vi: 'Mật khẩu này quá phổ biến và dễ đoán. Vui lòng chọn mật khẩu mạnh hơn.',
          en: 'This password is too common. Please choose a stronger password.',
        });
        return;
      }
      if (newPassword !== confirmPassword) {
        setErrorState({
          kind: 'bilingual',
          vi: 'Mật khẩu xác nhận không khớp.',
          en: 'Passwords do not match.',
        });
        return;
      }
    }

    if (requiresPrivacyConsent && !privacyConsent) {
      setErrorState({ kind: 'i18n', key: 'privacyCompliance.consentRequiredError' });
      setConsentShake(false);
      window.requestAnimationFrame(() => setConsentShake(true));
      return;
    }

    submittingRef.current = true;
    setSaving(true);
    try {
      await api.updateMe({
        username: trimmedUsername,
        complete_onboarding: true,
        ...(requiresPrivacyConsent || privacyConsent
          ? { privacy_consent: true, privacy_policy_version: '1.0' }
          : {}),
      });
      if (newPassword) {
        await api.changeMyPassword({
          new_password: newPassword,
        });
      }
      await refreshUser();
      setOpen(false);
    } catch (err) {
      setErrorState({
        kind: 'api',
        err,
        fallbackVi: 'Không thể lưu thiết lập. Vui lòng thử lại.',
        fallbackEn: 'Failed to save setup. Please try again.',
      });
    } finally {
      submittingRef.current = false;
      setSaving(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 backdrop-blur-sm p-4"
      data-testid="google-onboarding-modal"
    >
      <div
        {...dialogProps}
        className="relative w-full max-w-lg rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 shadow-2xl overflow-hidden outline-none"
      >
        {/* Top gradient bar */}
        <div className="h-1.5 w-full bg-gradient-to-r from-indigo-600 via-indigo-500 to-emerald-500" />

        <button
          type="button"
          onClick={handleDismiss}
          className="absolute right-4 top-4 p-1.5 rounded-lg text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors"
          aria-label={t('common.close')}
        >
          <X className="h-4 w-4" />
        </button>

        <div className="p-6 space-y-5">
          <div>
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-indigo-50 dark:bg-indigo-950/80 border border-indigo-200/70 dark:border-indigo-800/70 text-[11px] font-mono font-semibold text-indigo-700 dark:text-indigo-300 mb-2.5">
              <Sparkles className="h-3.5 w-3.5" />
              {lang === 'vi'
                ? 'THIẾT LẬP TÀI KHOẢN GOOGLE LẦN ĐẦU'
                : 'FIRST-TIME GOOGLE ACCOUNT SETUP'}
            </span>
            <h2 id={titleId} className="font-display text-xl font-bold text-slate-900 dark:text-slate-100">
              {lang === 'vi'
                ? 'Hoàn tất hồ sơ CITRA của bạn'
                : 'Complete your CITRA profile'}
            </h2>
            <p className="text-xs sm:text-sm text-slate-500 dark:text-slate-400 mt-1">
              {lang === 'vi'
                ? `Xin chào ${user.full_name || user.username}! Hãy chọn tên đăng nhập (@username) của bạn và thiết lập mật khẩu (tùy chọn).`
                : `Welcome ${user.full_name || user.username}! Choose your custom @username and optionally set a CITRA password.`}
            </p>
          </div>

          {error && (
            <Alert variant="destructive" className="rounded-xl">
              <AlertCircle className="h-4 w-4" />
              <AlertDescription>{error}</AlertDescription>
            </Alert>
          )}

          {emailSentMsg && (
            <Alert variant="success" className="rounded-xl">
              <CheckCircle2 className="h-4 w-4" />
              <AlertDescription>{emailSentMsg}</AlertDescription>
            </Alert>
          )}

          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <Label htmlFor="onboarding-username" className="input-label">
                {lang === 'vi'
                  ? 'Tên đăng nhập (@username) — Đặt 1 lần duy nhất'
                  : 'Username (@handle) — One-time customization'}
              </Label>
              <div className="relative mt-1.5">
                <span className="absolute left-3.5 top-1/2 -translate-y-1/2 text-slate-400 font-mono text-sm select-none">
                  @
                </span>
                <Input
                  id="onboarding-username"
                  type="text"
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  maxLength={50}
                  required
                  className="pl-8 rounded-xl font-mono"
                  placeholder={lang === 'vi' ? 'vd_minh_nguyen' : 'e.g. alex_chen'}
                  data-testid="onboarding-username-input"
                />
              </div>
              <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-1">
                {lang === 'vi'
                  ? '3–50 ký tự (chữ cái, số, dấu chấm, gạch dưới, gạch ngang).'
                  : '3–50 characters (letters, numbers, dots, underscores, hyphens).'}
              </p>
            </div>

            <div className="rounded-xl bg-slate-50 dark:bg-slate-800/50 border border-slate-200/80 dark:border-slate-800 p-3.5 space-y-3">
              <div className="flex items-center justify-between gap-2 flex-wrap">
                <span className="text-xs font-semibold text-slate-800 dark:text-slate-200 flex items-center gap-1.5">
                  <Lock className="h-3.5 w-3.5 text-indigo-600 dark:text-indigo-400" />
                  {lang === 'vi'
                    ? 'Đặt mật khẩu đăng nhập (Tùy chọn)'
                    : 'Set a CITRA password (Optional)'}
                </span>
                {user.email && (
                  <button
                    type="button"
                    onClick={handleSendEmailLink}
                    disabled={sendingEmail}
                    className="inline-flex items-center gap-1 text-[11px] font-medium text-indigo-600 dark:text-indigo-400 hover:underline disabled:opacity-50"
                  >
                    {sendingEmail ? (
                      <Loader2 className="h-3 w-3 animate-spin" />
                    ) : (
                      <Mail className="h-3 w-3" />
                    )}
                    {lang === 'vi'
                      ? 'Gửi liên kết đặt mật khẩu qua email'
                      : 'Send setup link to email'}
                  </button>
                )}
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <Label htmlFor="onboarding-new-password" className="sr-only">
                    {lang === 'vi' ? 'Mật khẩu mới' : 'New password'}
                  </Label>
                  <Input
                    id="onboarding-new-password"
                    type="password"
                    autoComplete="new-password"
                    value={newPassword}
                    onChange={(e) => setNewPassword(e.target.value)}
                    minLength={8}
                    maxLength={128}
                    className="rounded-xl text-sm"
                    placeholder={
                      lang === 'vi'
                        ? 'Mật khẩu mới (tối thiểu 8 ký tự)'
                        : 'New password (min 8 chars)'
                    }
                  />
                </div>
                <div>
                  <Label htmlFor="onboarding-confirm-password" className="sr-only">
                    {lang === 'vi' ? 'Xác nhận mật khẩu mới' : 'Confirm new password'}
                  </Label>
                  <Input
                    id="onboarding-confirm-password"
                    type="password"
                    autoComplete="new-password"
                    value={confirmPassword}
                    onChange={(e) => setConfirmPassword(e.target.value)}
                    maxLength={128}
                    className="rounded-xl text-sm"
                    placeholder={
                      lang === 'vi'
                        ? 'Nhập lại mật khẩu mới'
                        : 'Confirm new password'
                    }
                  />
                </div>
              </div>
              <p className="text-[11px] text-slate-500 dark:text-slate-400">
                {lang === 'vi'
                  ? `Nếu bỏ trống, bạn vẫn có thể đặt mật khẩu sau trong trang Hồ sơ hoặc qua liên kết đã gửi tới ${user.email}.`
                  : `If left blank, you can still set a password anytime on your Profile page or via the link sent to ${user.email}.`}
              </p>
            </div>

            {requiresPrivacyConsent && (
              <div
                className={`rounded-[12px] border p-3.5 transition-all duration-200 ${
                  privacyConsent
                    ? 'bg-emerald-50/75 dark:bg-emerald-950/35 border-emerald-300/90 dark:border-emerald-800/80'
                    : 'bg-[#F4F2EC]/80 dark:bg-[#1E1C17]/80 border-[#E7E3D9] dark:border-[#332F26]'
                } ${consentShake ? 'animate-error-shake border-red-400 dark:border-red-700' : ''}`}
              >
                <label className="flex items-start gap-3 cursor-pointer select-none group">
                  <span className="relative mt-0.5 flex h-[18px] w-[18px] shrink-0 items-center justify-center">
                    <input
                      type="checkbox"
                      checked={privacyConsent}
                      onChange={(e) => {
                        setPrivacyConsent(e.target.checked);
                        setConsentShake(false);
                        if (e.target.checked && error) setErrorState(null);
                      }}
                      data-testid="onboarding-privacy-consent-checkbox"
                      className="peer sr-only"
                    />
                    <span
                      className={`flex h-[18px] w-[18px] items-center justify-center rounded-[5px] border transition-all duration-200 peer-focus-visible:ring-2 peer-focus-visible:ring-offset-1 peer-focus-visible:ring-[#1C1A15] dark:peer-focus-visible:ring-[#FBFAF6] ${
                        privacyConsent
                          ? 'bg-[#1C1A15] border-[#1C1A15] text-[#FBFAF6] dark:bg-[#FBFAF6] dark:border-[#FBFAF6] dark:text-[#1C1A15]'
                          : 'bg-white dark:bg-[#141310] border-[#D4CFC3] dark:border-[#3F3A30] group-hover:border-[#1C1A15] dark:group-hover:border-[#FBFAF6]'
                      }`}
                    >
                      {privacyConsent && (
                        <Check className="h-3 w-3 stroke-[2.75] animate-icon-pop" />
                      )}
                    </span>
                  </span>
                  <span className="font-solva-sans text-[12px] leading-[18.5px] text-[#56524A] dark:text-[#A8A296]">
                    <span className="inline-flex items-center gap-1 font-mono text-[10px] font-semibold uppercase tracking-wider text-[#1C1A15] dark:text-[#FBFAF6] mr-1.5">
                      <ShieldCheck className="h-3 w-3 text-emerald-600 dark:text-emerald-400 shrink-0" />
                      <span>91/2025/QH15</span>
                    </span>
                    {t('privacyCompliance.consentCheckboxPrefix')}
                    <Link
                      to="/privacy"
                      target="_blank"
                      rel="noopener noreferrer"
                      className="font-medium text-[#1C1A15] dark:text-[#FBFAF6] underline underline-offset-4 decoration-[#1C1A15]/40 dark:decoration-[#FBFAF6]/40 hover:opacity-80 transition-opacity"
                    >
                      {t('privacyCompliance.policyLinkLabel')}
                    </Link>
                    {lang === 'vi' ? ' và ' : ' and '}
                    <Link
                      to="/terms"
                      target="_blank"
                      rel="noopener noreferrer"
                      className="font-medium text-[#1C1A15] dark:text-[#FBFAF6] underline underline-offset-4 decoration-[#1C1A15]/40 dark:decoration-[#FBFAF6]/40 hover:opacity-80 transition-opacity"
                    >
                      {lang === 'vi' ? 'Điều khoản Dịch vụ' : 'Terms of Service'}
                    </Link>
                    {t('privacyCompliance.consentCheckboxSuffix')}
                  </span>
                </label>
              </div>
            )}

            <div className="flex items-center justify-end gap-2.5 pt-2">
              <Button
                type="button"
                variant="outline"
                onClick={handleDismiss}
                className="rounded-xl text-xs sm:text-sm"
              >
                {lang === 'vi' ? 'Để sau (Đổi trong Hồ sơ)' : 'Later in Profile'}
              </Button>
              <Button
                type="submit"
                disabled={saving}
                className="gap-2 rounded-xl text-xs sm:text-sm"
                data-testid="onboarding-save-btn"
              >
                {saving ? (
                  <>
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    {lang === 'vi' ? 'Đang lưu...' : 'Saving...'}
                  </>
                ) : (
                  <>
                    <CheckCircle2 className="h-3.5 w-3.5" />
                    {lang === 'vi' ? 'Hoàn tất thiết lập' : 'Save & Continue'}
                  </>
                )}
              </Button>
            </div>
          </form>
        </div>
      </div>
    </div>
  );
}
