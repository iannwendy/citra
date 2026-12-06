import { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { encodeQrMatrix } from '@/lib/qrCode';
import { copyTextToClipboard } from '@/lib/clipboard';
import { toSafeInternalPath, toSafePaymentRedirectUrl } from '@/lib/utils';
import { formatUserError, resolveAcademicLang } from '@/lib/academicTaxonomy';
import { isDemoEvaluatorMode } from '@/lib/productFacts';
import {
  ArrowLeft,
  Lock,
  ShieldCheck,
  CreditCard,
  CheckCircle2,
  Sparkles,
  Loader2,
  AlertCircle,
  Tag,
  X,
  Check,
  ChevronDown,
  Globe,
  QrCode,
  Building2,
  KeyRound,
  ExternalLink,
  Copy,
  Gift,
  Wallet,
} from 'lucide-react';
import {
  api,
  type BillingCycle,
  type CheckoutSessionDetails,
  type VNPayMode,
  type VNPayPaymentUrlResponse,
} from '@/api/client';
import { useAuth } from '@/contexts/AuthContext';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { useExitPresence } from '@/hooks/useExitPresence';
import { useModalA11y } from '@/hooks/useModalA11y';

/* ============================================================
   CITRA — VNPay Secure Checkout Experience (v3.0)
   Pure VNPay-Only & $0 Promo Waiver Checkout:
   - VNPay Gateway (All TMN-enabled methods — omits bank code)
   - Domestic ATM / NAPAS 9-bank picker (NCB default in sandbox)
   - International Card via VNPay Gateway
   - 1-Click $0.00 Promo Waiver activation (e.g. VIP100)
   - Monthly <-> Annual billing cycle switcher in Order Summary
   - Collapsible NCB Sandbox Test Card helper with 1-click Copy (hidden in live)
   ============================================================ */

type VNPayChannel = 'gateway' | 'atm' | 'intcard';

/** Format MM/YY issue date input for local sandbox modal */
function formatIssueDateInput(raw: string): string {
  const digits = raw.replace(/\D/g, '').slice(0, 4);
  if (digits.length >= 3) {
    return `${digits.slice(0, 2)}/${digits.slice(2)}`;
  }
  return digits;
}

/** Validate MM/YY expiration date against current calendar month/year */
export function isValidExpiry(expiry: string): boolean {
  const match = /^(\d{2})\/(\d{2})$/.exec(expiry.trim());
  if (!match) return false;
  const month = parseInt(match[1], 10);
  const year2 = parseInt(match[2], 10);
  if (month < 1 || month > 12) return false;
  const fullYear = 2000 + year2;
  const now = new Date();
  const currentYear = now.getFullYear();
  const currentMonth = now.getMonth() + 1;
  if (fullYear < currentYear || fullYear > currentYear + 25) return false;
  if (fullYear === currentYear && month < currentMonth) return false;
  return true;
}

function VNPayLogo({ active = true }: { active?: boolean }) {
  return (
    <span
      className={`inline-flex items-center justify-center px-2 py-0.5 rounded-md border text-[10px] font-black tracking-tight select-none transition-all ${
        active
          ? 'bg-white dark:bg-slate-900 border-[#005BAA]/40 dark:border-sky-400/40 shadow-sm'
          : 'bg-slate-100 dark:bg-slate-800 border-slate-200 dark:border-slate-700 opacity-65'
      }`}
      title="VNPAY Payment Gateway"
    >
      <span className="text-[#ED1C24] font-black">VN</span>
      <span className="text-[#005BAA] dark:text-[#3898FF] font-black">PAY</span>
    </span>
  );
}

/** Format integer VND amount with dot thousands separator (e.g. 500.000 ₫) */
export function formatVnd(amountVnd: number): string {
  const rounded = Math.round(amountVnd || 0);
  return `${rounded.toString().replace(/\B(?=(\d{3})+(?!\d))/g, '.')} ₫`;
}

/** 9 verified domestic ATM / NAPAS banks supported on VNPay */
const VNPAY_BANKS_UI = [
  { code: 'NCB', short: 'NCB', name_vi: 'NH Quốc Dân (NCB)', name_en: 'NCB Bank' },
  { code: 'VIETCOMBANK', short: 'VCB', name_vi: 'Vietcombank', name_en: 'Vietcombank' },
  { code: 'TECHCOMBANK', short: 'TCB', name_vi: 'Techcombank', name_en: 'Techcombank' },
  { code: 'BIDV', short: 'BIDV', name_vi: 'BIDV', name_en: 'BIDV' },
  { code: 'VIETINBANK', short: 'CTG', name_vi: 'VietinBank', name_en: 'VietinBank' },
  { code: 'MBBANK', short: 'MB', name_vi: 'MB Bank', name_en: 'MB Bank' },
  { code: 'ACB', short: 'ACB', name_vi: 'ACB', name_en: 'ACB' },
  { code: 'VPBANK', short: 'VPB', name_vi: 'VPBank', name_en: 'VPBank' },
  { code: 'TPBANK', short: 'TPB', name_vi: 'TPBank', name_en: 'TPBank' },
] as const;

/** Official VNPay Sandbox NCB test credentials (live-verified on sandbox.vnpaytest.vn) */
const VNPAY_SANDBOX_SUCCESS_CARD = {
  cardNumber: '9704198526191432198',
  cardHolder: 'NGUYEN VAN A',
  issueDate: '07/15',
  otp: '123456',
} as const;

const VNPAY_SANDBOX_ERROR_CARDS = {
  insufficientFunds51: '9704195798459170488',
  lockedCard12: '9704193370791314',
} as const;

function sanitizeCheckoutFeature(feature: string, lang: 'vi' | 'en', planTier: string): string {
  if (/serpapi/i.test(feature) || /google scholar fallback/i.test(feature)) {
    return lang === 'vi'
      ? 'Mở rộng tìm kiếm trên Google Scholar cho sách in & tài liệu hiếm'
      : 'Extended Google Scholar lookup for books & rare sources';
  }
  if (/auto-?fix\s+studio/i.test(feature)) {
    return lang === 'vi'
      ? 'Tự động sửa & chuẩn hóa trích dẫn 1 chạm'
      : '1-Click Auto-Fix & Citation Formatting';
  }
  if (lang === 'vi') {
    if (/document\s+inspector/i.test(feature)) {
      return 'Trình đọc đối chiếu trang PDF & đánh dấu vị trí trích dẫn';
    }
    if (/deep\s+neural\s+sentence-?bert/i.test(feature)) {
      return 'Đối chiếu ngữ nghĩa sâu giữa câu trích dẫn và tài liệu gốc (Việt ↔ Anh)';
    }
    if (/batch\s+check/i.test(feature)) {
      return 'Tải lên & kiểm tra đồng thời tối đa 10 bản thảo PDF/DOCX';
    }
    if (/batch\s+upload/i.test(feature)) {
      return 'Tải lên & kiểm tra đồng thời tối đa 50 bản thảo PDF/DOCX';
    }
    if (/override\s+verdict/i.test(feature)) {
      return 'Không giới hạn lớp học, sinh viên & quyền giảng viên duyệt kết luận';
    }
    if (/class\s+zip/i.test(feature)) {
      return 'Xuất báo cáo tổng hợp cả lớp (.ZIP) & bảng thống kê CSV';
    }
  }
  if (
    /unlimited\s+citations?/i.test(feature) ||
    /không giới hạn\s+(?:số lượng\s+)?trích dẫn/i.test(feature)
  ) {
    return lang === 'vi'
      ? 'Tối đa 2.000 trích dẫn / bài (hạn mức hợp lý)'
      : 'Up to 2,000 citations / paper (fair-use cap)';
  }
  if (
    planTier === 'ultra' &&
    (/unlimited\s+(?:uploads|checks|pdf|manuscripts)/i.test(feature) ||
      /không giới hạn\s+(?:lượt|tài liệu|bản thảo|tải)/i.test(feature))
  ) {
    return lang === 'vi'
      ? 'Lên đến 1.000 lượt kiểm tra/tháng'
      : 'Up to 1,000 manuscript checks / month';
  }
  return feature;
}

export interface ResolvedVNPayCheckoutState {
  enabled: boolean;
  mode: VNPayMode;
  isSandbox: boolean;
}

export function resolveVNPayCheckoutState(
  details: CheckoutSessionDetails | null,
  isSandboxMode: boolean,
): ResolvedVNPayCheckoutState {
  if (!details) {
    return { enabled: false, mode: 'disabled', isSandbox: false };
  }

  const explicitEnabled =
    details.vnpay_enabled !== undefined
      ? Boolean(details.vnpay_enabled)
      : details.vnpay?.enabled !== undefined
        ? Boolean(details.vnpay.enabled)
        : details.supported_payment_methods
          ? details.supported_payment_methods.includes('vnpay')
          : true;

  const rawMode = details.vnpay_mode ?? details.vnpay?.mode;
  let mode: VNPayMode;
  if (!explicitEnabled || rawMode === 'disabled') {
    mode = 'disabled';
  } else if (
    rawMode === 'live' ||
    rawMode === 'sandbox' ||
    rawMode === 'simulated_sandbox'
  ) {
    mode = rawMode;
  } else {
    mode = isSandboxMode ? 'simulated_sandbox' : 'sandbox';
  }

  const enabled = explicitEnabled && mode !== 'disabled';
  const isSandbox = enabled && (mode === 'sandbox' || mode === 'simulated_sandbox');
  return { enabled, mode, isSandbox };
}

function formatCheckoutPlanName(
  planTier: string,
  planName: string,
  lang: 'vi' | 'en',
): string {
  if (lang !== 'vi') return planName;
  const normalizedTier = planTier.toLowerCase();
  if (normalizedTier === 'pro') return 'Gói CITRA Pro';
  if (normalizedTier === 'ultra') return 'Gói CITRA Ultra';
  return planName.startsWith('Gói ') ? planName : `Gói ${planName}`;
}

function formatBillingCycleLabel(cycle: string, lang: 'vi' | 'en'): string {
  if (cycle === 'annual') {
    return lang === 'vi' ? 'Theo năm' : 'Annual';
  }
  return lang === 'vi' ? 'Theo tháng' : 'Monthly';
}

function formatPromoError(
  err: unknown,
  lang: 'vi' | 'en',
  usdToVndRate: number,
): string {
  const raw =
    typeof err === 'string'
      ? err
      : err instanceof Error
        ? err.message
        : err && typeof err === 'object' && 'detail' in err
          ? String((err as { detail?: unknown }).detail ?? '')
          : '';

  if (/(?:exactly\s+6|4[–-]16)\s+(?:uppercase\s+)?alphanumeric/i.test(raw)) {
    return lang === 'vi'
      ? 'Mã giảm giá phải gồm 4–16 ký tự chữ và số (A–Z, 0–9).'
      : 'Promo code must be 4–16 uppercase alphanumeric characters (A-Z, 0-9).';
  }

  if (lang === 'vi') {
    if (/was\s+not\s+found/i.test(raw)) {
      return 'Mã giảm giá không tồn tại. Vui lòng kiểm tra lại.';
    }
    if (/currently\s+inactive/i.test(raw)) {
      return 'Mã giảm giá này hiện chưa được kích hoạt.';
    }
    if (/has\s+expired/i.test(raw)) {
      return 'Mã giảm giá này đã hết hạn sử dụng.';
    }
    const tierMatch = raw.match(/only\s+valid\s+for\s+the\s+citra\s+(\w+)\s+plan/i);
    if (tierMatch) {
      return `Mã giảm giá này chỉ áp dụng cho gói CITRA ${tierMatch[1]}.`;
    }
    const cycleMatch = raw.match(/only\s+valid\s+for\s+(monthly|annual)\s+billing/i);
    if (cycleMatch) {
      return `Mã giảm giá này chỉ áp dụng cho chu kỳ thanh toán ${
        cycleMatch[1].toLowerCase() === 'annual' ? 'theo năm' : 'theo tháng'
      }.`;
    }
    const minMatch = raw.match(/minimum\s+order\s+of\s+\$?([\d.,]+)/i);
    if (minMatch) {
      const minUsd = Number.parseFloat(minMatch[1].replace(/,/g, ''));
      if (Number.isFinite(minUsd)) {
        return `Mã giảm giá này yêu cầu đơn hàng tối thiểu ${formatVnd(minUsd * usdToVndRate)} ($${minUsd.toFixed(2)} USD).`;
      }
    }
    if (/maximum\s+redemption\s+limit/i.test(raw)) {
      return 'Mã giảm giá này đã hết lượt sử dụng.';
    }
    if (/already\s+used\s+promo\s+code/i.test(raw)) {
      return 'Bạn đã sử dụng mã giảm giá này trước đó.';
    }
  }

  return formatUserError(
    err,
    lang,
    lang === 'vi'
      ? 'Mã giảm giá không tồn tại hoặc đã hết hạn.'
      : 'Promo code not found or expired.',
  );
}

function renderPromoErrorText(msg: string) {
  const match = msg.match(/^(.*?)(\(A[–-]Z,\s*0[–-]9\))(.*)$/);
  if (!match) return msg;
  return (
    <>
      {match[1]}
      <span className="whitespace-nowrap">{match[2]}</span>
      {match[3]}
    </>
  );
}

export function StripeDemoCheckoutPage() {
  const { t, i18n } = useTranslation();
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const { refreshUser } = useAuth();
  const lang = resolveAcademicLang(i18n.language);

  const sessionId = searchParams.get('session_id') || '';
  const planParam = (searchParams.get('plan') || '').toLowerCase();
  const billingParam = (searchParams.get('billing') || '').toLowerCase();

  const [details, setDetails] = useState<CheckoutSessionDetails | null>(null);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [switchingCycle, setSwitchingCycle] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [mobileFeaturesOpen, setMobileFeaturesOpen] = useState(false);

  // VNPay Payment Gateway channel state
  const [vnpayChannel, setVnpayChannel] = useState<VNPayChannel>('atm');
  const [vnpayBankCode, setVnpayBankCode] = useState<string>('NCB');
  const [vnpayGatewayData, setVnpayGatewayData] = useState<VNPayPaymentUrlResponse | null>(null);
  const [vnpayModalOpen, setVnpayModalOpen] = useState(false);
  const vnpayModalPresence = useExitPresence(vnpayModalOpen && Boolean(vnpayGatewayData), 150);
  const vnpayDialog = useModalA11y<HTMLDivElement>(vnpayModalOpen, () => setVnpayModalOpen(false), {
    disableEscape: submitting,
  });

  // Local VNPay sandbox simulator modal fields (only used when external_redirect === false)
  const [vnpayModalTab, setVnpayModalTab] = useState<'atm' | 'qr'>('atm');
  const [vnpayCardNumber, setVnpayCardNumber] = useState('');
  const [vnpayCardHolder, setVnpayCardHolder] = useState('');
  const [vnpayIssueDate, setVnpayIssueDate] = useState('');
  const [vnpayOtpCode, setVnpayOtpCode] = useState('');
  const [vnpayModalError, setVnpayModalError] = useState<string | null>(null);

  // Copy feedback for NCB Sandbox Test Card Helper
  const [copiedField, setCopiedField] = useState<string | null>(null);

  // Promo code state (4–16 character alphanumeric)
  const [promoInput, setPromoInput] = useState('');
  const [promoLoading, setPromoLoading] = useState(false);
  const [promoError, setPromoError] = useState<string | null>(null);
  const [promoSuccessMsg, setPromoSuccessMsg] = useState<string | null>(null);

  // Post-Payment Loading & "Welcome to Plan" Celebration Overlay State
  const [celebrationStage, setCelebrationStage] = useState<
    null | 'verifying' | 'provisioning' | 'welcome'
  >(null);
  const [celebrationGateway, setCelebrationGateway] = useState<'vnpay' | 'promo_waiver'>('vnpay');

  const runPostPaymentCelebration = async (
    gateway: 'vnpay' | 'promo_waiver',
    targetUrl: string,
  ) => {
    const isTestEnv =
      typeof import.meta !== 'undefined' && import.meta.env?.MODE === 'test';
    const stepMs = isTestEnv ? 12 : 620;

    setCelebrationGateway(gateway);
    setCelebrationStage('verifying');
    await new Promise((resolve) => setTimeout(resolve, stepMs));
    setCelebrationStage('provisioning');
    await new Promise((resolve) => setTimeout(resolve, stepMs));
    setCelebrationStage('welcome');
    await new Promise((resolve) => setTimeout(resolve, isTestEnv ? 12 : 950));
    navigate(targetUrl);
  };

  useEffect(() => {
    let active = true;

    if (!sessionId) {
      if (planParam === 'pro' || planParam === 'ultra') {
        setLoading(true);
        setError(null);
        const cycle = billingParam === 'monthly' ? 'monthly' : 'annual';
        api
          .createCheckoutSession({
            plan_tier: planParam,
            billing_cycle: cycle,
          })
          .then((session) => {
            if (!active) return;
            const safeUrl = toSafePaymentRedirectUrl(session.checkout_url);
            const safeInternal = toSafeInternalPath(session.checkout_url, {
              requiredPrefix: '/billing/',
            });
            if (safeUrl) {
              window.location.href = safeUrl;
            } else if (safeInternal) {
              navigate(safeInternal, { replace: true });
            } else {
              setError(
                lang === 'vi'
                  ? 'Không thể mở phiên thanh toán. Vui lòng thử lại từ trang Bảng giá.'
                  : 'Unable to open checkout session. Please try again from Pricing.',
              );
              setLoading(false);
            }
          })
          .catch((err) => {
            if (!active) return;
            setError(
              formatUserError(
                err,
                lang,
                lang === 'vi'
                  ? 'Không thể khởi tạo phiên thanh toán. Vui lòng thử lại từ trang Bảng giá.'
                  : 'Unable to start checkout session. Please try again from Pricing.',
              ),
            );
            setLoading(false);
          });
        return () => {
          active = false;
        };
      }

      setError(
        lang === 'vi'
          ? 'Không tìm thấy phiên thanh toán. Vui lòng chọn gói cước từ trang Bảng giá.'
          : 'Checkout session not found. Please select a plan from the Pricing page.',
      );
      setLoading(false);
      return;
    }

    setLoading(true);
    setError(null);
    api
      .getCheckoutSessionDetails(sessionId)
      .then((res) => {
        if (!active) return;
        const nextSandbox =
          isDemoEvaluatorMode() || res.payment_mode === 'stripe_demo';
        const nextVnpayState = resolveVNPayCheckoutState(res, nextSandbox);
        if (nextVnpayState.mode === 'live') {
          setVnpayChannel('gateway');
        } else if (nextVnpayState.isSandbox) {
          setVnpayChannel('atm');
          setVnpayBankCode('NCB');
        }
        setDetails(res);
        setLoading(false);
      })
      .catch((err) => {
        if (!active) return;
        setError(
          formatUserError(
            err,
            lang,
            lang === 'vi'
              ? 'Không tìm thấy phiên thanh toán. Vui lòng bắt đầu lại từ trang Bảng giá.'
              : 'Checkout session not found. Please start again from Pricing.',
          ),
        );
        setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [sessionId, planParam, billingParam, lang, navigate]);

  const isSandboxMode =
    isDemoEvaluatorMode() || details?.payment_mode === 'stripe_demo';
  const vnpayState = resolveVNPayCheckoutState(details, isSandboxMode);

  const detailsSessionId = details?.session_id ?? '';

  // Choose optimal default VNPay channel once session loads:
  // - Live mode -> 'gateway' (VNPay Gateway All Methods, omits bank_code)
  // - Sandbox mode -> 'atm' with 'NCB' pre-selected for 1-click sandbox testing
  useEffect(() => {
    if (!detailsSessionId) return;
    if (vnpayState.mode === 'live') {
      setVnpayChannel('gateway');
    } else if (vnpayState.isSandbox) {
      setVnpayChannel('atm');
      setVnpayBankCode('NCB');
    }
  }, [detailsSessionId, vnpayState.mode, vnpayState.isSandbox]);

  const handleSelectVNPayChannel = (nextChannel: VNPayChannel) => {
    setVnpayChannel(nextChannel);
    if (nextChannel === 'atm' && !VNPAY_BANKS_UI.some((b) => b.code === vnpayBankCode)) {
      setVnpayBankCode('NCB');
    }
    setError(null);
    setVnpayModalError(null);
  };

  const handleCopySandboxValue = async (key: string, value: string) => {
    await copyTextToClipboard(value);
    setCopiedField(key);
    window.setTimeout(() => {
      setCopiedField((prev) => (prev === key ? null : prev));
    }, 1800);
  };

  const handleSwitchBillingCycle = async (nextCycle: BillingCycle) => {
    if (!details || switchingCycle || submitting || promoLoading) return;
    if (details.billing_cycle === nextCycle) return;
    if (details.plan_tier !== 'pro' && details.plan_tier !== 'ultra') return;

    setSwitchingCycle(true);
    setError(null);
    setPromoError(null);
    setPromoSuccessMsg(null);

    try {
      let nextSession;
      let promoCleared = false;
      try {
        nextSession = await api.createCheckoutSession({
          plan_tier: details.plan_tier,
          billing_cycle: nextCycle,
          promo_code: details.promo_code ?? null,
        });
      } catch (firstErr) {
        if (!details.promo_code) {
          throw firstErr;
        }
        // Retry without promo code if the existing promo is restricted to the previous cycle (e.g. VIP100 monthly-only)
        nextSession = await api.createCheckoutSession({
          plan_tier: details.plan_tier,
          billing_cycle: nextCycle,
          promo_code: null,
        });
        promoCleared = true;
      }

      if (promoCleared) {
        setPromoError(
          lang === 'vi'
            ? `Mã ${details.promo_code} không áp dụng cho chu kỳ mới và đã được gỡ tự động.`
            : `Promo code ${details.promo_code} does not apply to the new cycle and was cleared.`,
        );
      }

      const safeInternal =
        toSafeInternalPath(nextSession.checkout_url, {
          requiredPrefix: '/billing/',
        }) || `/billing/checkout?session_id=${encodeURIComponent(nextSession.session_id)}`;
      navigate(safeInternal, { replace: true });
    } catch (err) {
      setError(
        formatUserError(
          err,
          lang,
          lang === 'vi'
            ? 'Không thể đổi chu kỳ thanh toán lúc này. Vui lòng thử lại.'
            : 'Unable to switch billing cycle right now. Please try again.',
        ),
      );
    } finally {
      setSwitchingCycle(false);
    }
  };

  const handleApplyPromoCode = async (codeOverride?: string) => {
    if (!sessionId || switchingCycle) return;
    const targetCode = (codeOverride ?? promoInput).trim().toUpperCase();
    const activeRate = details?.usd_to_vnd_rate ?? details?.vnpay?.usd_to_vnd_rate ?? 25000;
    if (!targetCode) {
      setPromoError(
        lang === 'vi'
          ? 'Vui lòng nhập mã giảm giá.'
          : 'Please enter a promo code.',
      );
      setPromoSuccessMsg(null);
      return;
    }

    if (!/^[A-Z0-9]{4,16}$/.test(targetCode)) {
      setPromoError(
        lang === 'vi'
          ? 'Mã giảm giá phải gồm 4–16 ký tự chữ và số (A–Z, 0–9).'
          : 'Promo code must be 4–16 uppercase alphanumeric characters (A-Z, 0-9).',
      );
      setPromoSuccessMsg(null);
      return;
    }

    setPromoLoading(true);
    setPromoError(null);
    setPromoSuccessMsg(null);
    try {
      const updated = await api.applyCheckoutSessionPromo(sessionId, targetCode);
      setDetails(updated);
      setPromoInput('');
      const updatedRate = updated.usd_to_vnd_rate ?? updated.vnpay?.usd_to_vnd_rate ?? activeRate;
      const updatedDiscountUsd = updated.discount_usd ?? 0;
      const updatedDiscountVnd =
        updated.discount_vnd ?? Math.round(updatedDiscountUsd * updatedRate);
      setPromoSuccessMsg(
        lang === 'vi'
          ? `Đã áp dụng mã ${updated.promo_code}: Giảm -${formatVnd(updatedDiscountVnd)} (-$${updatedDiscountUsd.toFixed(2)} USD)!`
          : `Applied code ${updated.promo_code}: Saved -$${updatedDiscountUsd.toFixed(2)} USD!`,
      );
    } catch (err) {
      setPromoError(formatPromoError(err, lang, activeRate));
    } finally {
      setPromoLoading(false);
    }
  };

  const handleRemovePromoCode = async () => {
    if (!sessionId || switchingCycle) return;
    setPromoLoading(true);
    setPromoError(null);
    setPromoSuccessMsg(null);
    try {
      const updated = await api.applyCheckoutSessionPromo(sessionId, null);
      setDetails(updated);
    } catch (err) {
      setPromoError(
        formatUserError(
          err,
          lang,
          lang === 'vi'
            ? 'Không thể gỡ mã giảm giá. Vui lòng thử lại.'
            : 'Failed to remove promo code.',
        ),
      );
    } finally {
      setPromoLoading(false);
    }
  };

  const handleConfirmPromoWaiver = async () => {
    if (!sessionId || submitting || switchingCycle) return;
    setSubmitting(true);
    setError(null);
    try {
      await api.verifyCheckoutSession({
        session_id: sessionId,
        payment_method: 'promo_waiver',
        card_brand: 'promo_waiver',
      });
      await refreshUser();
      await runPostPaymentCelebration(
        'promo_waiver',
        `/billing/success?session_id=${encodeURIComponent(sessionId)}`,
      );
    } catch (err) {
      setError(
        formatUserError(
          err,
          lang,
          lang === 'vi'
            ? 'Không thể kích hoạt gói ưu đãi miễn phí. Vui lòng thử lại.'
            : 'Unable to activate free promo plan. Please try again.',
        ),
      );
      setSubmitting(false);
    }
  };

  const handleLaunchVNPayGateway = async (
    overrideBankCode?: string | null,
    overrideChannel?: VNPayChannel,
  ) => {
    if (!sessionId || !vnpayState.enabled || submitting || switchingCycle) return;
    setError(null);
    setVnpayModalError(null);
    setSubmitting(true);

    const activeChannel = overrideChannel ?? vnpayChannel;
    const effectiveBankCode =
      overrideBankCode !== undefined
        ? overrideBankCode || undefined
        : activeChannel === 'gateway'
          ? undefined
          : activeChannel === 'intcard'
            ? 'INTCARD'
            : vnpayBankCode || 'NCB';

    try {
      const payload: {
        session_id: string;
        bank_code?: string | null;
        locale: 'vn' | 'en';
        return_url: string;
      } = {
        session_id: sessionId,
        locale: lang === 'vi' ? 'vn' : 'en',
        return_url: `${window.location.origin}/billing/success?session_id=${encodeURIComponent(sessionId)}`,
      };
      if (effectiveBankCode) {
        payload.bank_code = effectiveBankCode;
      }

      const res = await api.createVNPayPaymentUrl(payload);
      setVnpayGatewayData(res);
      setVnpayModalTab('atm');
      const safeRedirectUrl = toSafePaymentRedirectUrl(res.payment_url);
      if (res.external_redirect) {
        if (!safeRedirectUrl) {
          setError(
            lang === 'vi'
              ? 'Liên kết cổng thanh toán VNPay không hợp lệ. Vui lòng thử lại.'
              : 'Invalid VNPay payment redirect URL. Please try again.',
          );
          return;
        }
        window.location.href = safeRedirectUrl;
        return;
      }
      setVnpayModalOpen(true);
    } catch (err) {
      setError(
        formatUserError(
          err,
          lang,
          lang === 'vi'
            ? 'Không thể kết nối cổng thanh toán VNPay. Vui lòng thử lại.'
            : 'Failed to connect to VNPay gateway. Please try again.',
        ),
      );
    } finally {
      setSubmitting(false);
    }
  };

  const handleAutofillVNPayTestCard = (scenario: '00' | '51' | '12') => {
    setVnpayModalError(null);
    setVnpayBankCode('NCB');
    setVnpayCardHolder(VNPAY_SANDBOX_SUCCESS_CARD.cardHolder);
    setVnpayIssueDate(VNPAY_SANDBOX_SUCCESS_CARD.issueDate);
    setVnpayOtpCode(VNPAY_SANDBOX_SUCCESS_CARD.otp);
    if (scenario === '00') {
      setVnpayCardNumber(VNPAY_SANDBOX_SUCCESS_CARD.cardNumber);
    } else if (scenario === '51') {
      setVnpayCardNumber(VNPAY_SANDBOX_ERROR_CARDS.insufficientFunds51);
    } else {
      setVnpayCardNumber(VNPAY_SANDBOX_ERROR_CARDS.lockedCard12);
    }
  };

  const handleConfirmVNPayAuthorize = async () => {
    if (!sessionId) return;
    setVnpayModalError(null);
    setSubmitting(true);

    try {
      const res = await api.authorizeVNPaySandbox({
        session_id: sessionId,
        bank_code: vnpayModalTab === 'qr' ? 'VNPAYQR' : vnpayBankCode || 'NCB',
        payment_channel:
          vnpayModalTab === 'qr'
            ? 'qr'
            : vnpayChannel === 'intcard'
              ? 'intcard'
              : 'atm',
        card_number: vnpayCardNumber,
        card_holder: vnpayCardHolder,
        issue_date: vnpayIssueDate,
        otp_code: vnpayOtpCode,
      });

      if (!res.is_success) {
        const msg = lang === 'vi' ? res.message_vi : res.message_en;
        setVnpayModalError(
          res.vnp_response_code
            ? lang === 'vi'
              ? `${msg} (Mã lỗi: ${res.vnp_response_code})`
              : `${msg} (Error code: ${res.vnp_response_code})`
            : msg,
        );
        setSubmitting(false);
        return;
      }

      await refreshUser();
      setVnpayModalOpen(false);
      const safeReturnUrl =
        toSafeInternalPath(res.return_url, { requiredPrefix: '/billing/' }) ||
        `/billing/success?session_id=${encodeURIComponent(sessionId)}`;
      await runPostPaymentCelebration('vnpay', safeReturnUrl);
    } catch (err) {
      setVnpayModalError(
        formatUserError(
          err,
          lang,
          lang === 'vi'
            ? 'Xác thực giao dịch VNPay thất bại. Vui lòng thử lại.'
            : 'VNPay transaction authorization failed. Please try again.',
        ),
      );
      setSubmitting(false);
    }
  };

  if (loading) {
    return (
      <div className="min-h-[70vh] flex flex-col items-center justify-center gap-3">
        <Loader2 className="h-8 w-8 animate-spin text-[#005BAA] dark:text-sky-400" />
        <p className="text-sm font-mono text-slate-500">
          {lang === 'vi'
            ? 'Đang kết nối cổng thanh toán bảo mật VNPay...'
            : 'Connecting to CITRA × VNPay Secure Checkout...'}
        </p>
      </div>
    );
  }

  if (!details) {
    return (
      <div className="max-w-lg mx-auto my-12 p-6 rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 text-center space-y-4">
        <AlertCircle className="h-10 w-10 text-red-500 mx-auto" />
        <h2 className="font-display text-xl font-bold text-slate-900 dark:text-white">
          {lang === 'vi' ? 'Phiên thanh toán không hợp lệ' : 'Invalid Checkout Session'}
        </h2>
        <p className="text-sm text-slate-600 dark:text-slate-400">{error}</p>
        <Button asChild className="rounded-xl bg-indigo-600 text-white">
          <Link to="/pricing">{lang === 'vi' ? 'Quay lại Bảng giá' : 'Return to Pricing'}</Link>
        </Button>
      </div>
    );
  }

  const rawFeatures = lang === 'vi' ? details.features_vi : details.features_en;
  const features = rawFeatures.map((f) =>
    sanitizeCheckoutFeature(f, lang, details.plan_tier),
  );
  const displayMerchantName =
    !details.merchant_name || /SourceLogic/i.test(details.merchant_name)
      ? lang === 'vi'
        ? 'CITRA Việt Nam'
        : 'CITRA'
      : details.merchant_name;
  const showEvaluatorPromoHints = isDemoEvaluatorMode();
  const displayPlanName = formatCheckoutPlanName(
    details.plan_tier,
    details.plan_name,
    lang,
  );
  const billingCycleLabel = formatBillingCycleLabel(details.billing_cycle, lang);
  const subtotalUsd = details.subtotal_usd ?? details.amount_usd;
  const discountUsd = details.discount_usd ?? 0;
  const usdToVndRate = details.usd_to_vnd_rate ?? details.vnpay?.usd_to_vnd_rate ?? 25000;
  const amountVnd = details.amount_vnd ?? Math.round(details.amount_usd * usdToVndRate);
  const subtotalVnd = Math.round(subtotalUsd * usdToVndRate);
  const discountVnd = details.discount_vnd ?? Math.round(discountUsd * usdToVndRate);
  const annualSavingsVnd = Math.round((details.annual_savings_usd ?? 0) * usdToVndRate);
  const monthlyEquivalentVnd = Math.round(
    (details.monthly_equivalent_usd ?? 0) * usdToVndRate,
  );
  const isPromoWaiver =
    details.amount_usd <= 0 || details.payment_mode === 'promo_waiver';

  return (
    <div
      className="max-w-6xl mx-auto rounded-3xl overflow-hidden border border-slate-200 dark:border-slate-800 shadow-2xl bg-white dark:bg-slate-900 my-2 sm:my-4"
      data-testid="stripe-demo-checkout-page"
    >
      <div className="grid grid-cols-1 lg:grid-cols-12 min-h-[620px]">
        {/* ============================================================
            LEFT COLUMN — Order Summary, Billing Cycle Switcher & Promo Code
            ============================================================ */}
        <div
          className="lg:col-span-5 bg-[#F4F2EC]/90 dark:bg-slate-950 text-slate-900 dark:text-white border-b lg:border-b-0 lg:border-r border-[#E7E3D9] dark:border-slate-800 p-5 sm:p-8 flex flex-col justify-between relative overflow-hidden transition-colors"
          data-testid="checkout-order-summary-panel"
        >
          <div className="space-y-5 relative z-10">
            {/* Back link & Security Badge */}
            <div className="flex items-center justify-between gap-2 flex-wrap">
              <Link
                to="/pricing?canceled=1"
                className="inline-flex items-center gap-2 text-xs font-medium text-slate-600 hover:text-slate-900 dark:text-slate-300 dark:hover:text-white transition-colors"
              >
                <ArrowLeft className="h-4 w-4" />
                <span className="w-[24px] h-[24px] rounded-[6px] bg-white dark:bg-[#1E1C17] border border-[#E7E3D9] dark:border-[#332F26] shadow-sm flex items-center justify-center p-0.5 shrink-0">
                  <img
                    src="/citra-logo.png"
                    alt="CITRA Logo"
                    width={15}
                    height={15}
                    className="object-contain select-none dark:brightness-150 dark:drop-shadow-[0_0_2px_rgba(255,255,255,0.45)]"
                  />
                </span>
                <span className="font-solva-sans text-sm font-medium tracking-[-0.02em] text-slate-900 dark:text-white">
                  {displayMerchantName}
                </span>
              </Link>
              <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-md bg-emerald-50 dark:bg-emerald-950/60 border border-emerald-200/90 dark:border-emerald-800/70 text-emerald-800 dark:text-emerald-300 font-mono text-[10px] font-semibold uppercase tracking-wider">
                <Lock className="h-3 w-3 shrink-0" />
                {vnpayState.isSandbox
                  ? lang === 'vi'
                    ? 'Chế độ thử nghiệm'
                    : 'Sandbox Mode'
                  : lang === 'vi'
                    ? 'Bảo mật thanh toán'
                    : 'Secure Checkout'}
              </span>
            </div>

            {/* Plan Title, Billing Cycle Switcher & Price */}
            <div className="space-y-2.5 pt-0.5">
              <div className="flex items-center justify-between gap-2 flex-wrap">
                <p className="text-[11px] font-mono uppercase tracking-wider font-semibold text-[#005BAA] dark:text-sky-300">
                  {lang === 'vi'
                    ? `ĐĂNG KÝ GÓI ${details.billing_cycle === 'annual' ? 'THEO NĂM (-20%)' : 'THEO THÁNG'}`
                    : `SUBSCRIBE TO ${details.billing_cycle.toUpperCase()} PLAN`}
                </p>

                {/* Monthly <-> Annual Cycle Switcher */}
                {(details.plan_tier === 'pro' || details.plan_tier === 'ultra') && (
                  <div
                    role="group"
                    aria-label={lang === 'vi' ? 'Chọn chu kỳ thanh toán' : 'Select billing cycle'}
                    data-testid="checkout-cycle-switcher"
                    className="inline-flex items-center p-0.5 rounded-xl bg-white/95 dark:bg-slate-900 border border-[#E7E3D9] dark:border-slate-700 shadow-sm"
                  >
                    <button
                      type="button"
                      data-testid="checkout-cycle-monthly"
                      aria-pressed={details.billing_cycle === 'monthly'}
                      disabled={switchingCycle || submitting || promoLoading}
                      onClick={() => void handleSwitchBillingCycle('monthly')}
                      className={`px-2.5 py-1 rounded-lg text-[11px] font-semibold transition-all cursor-pointer disabled:opacity-60 disabled:cursor-not-allowed ${
                        details.billing_cycle === 'monthly'
                          ? 'bg-[#005BAA] dark:bg-sky-700 text-white shadow-sm'
                          : 'text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white'
                      }`}
                    >
                      {lang === 'vi' ? 'Tháng' : 'Monthly'}
                    </button>
                    <button
                      type="button"
                      data-testid="checkout-cycle-annual"
                      aria-pressed={details.billing_cycle === 'annual'}
                      disabled={switchingCycle || submitting || promoLoading}
                      onClick={() => void handleSwitchBillingCycle('annual')}
                      className={`px-2.5 py-1 rounded-lg text-[11px] font-semibold transition-all inline-flex items-center gap-1 cursor-pointer disabled:opacity-60 disabled:cursor-not-allowed ${
                        details.billing_cycle === 'annual'
                          ? 'bg-[#005BAA] dark:bg-sky-700 text-white shadow-sm'
                          : 'text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white'
                      }`}
                    >
                      <span>{lang === 'vi' ? 'Năm' : 'Annual'}</span>
                      <span
                        className={`text-[9px] font-mono px-1 rounded ${
                          details.billing_cycle === 'annual'
                            ? 'bg-black/20 text-white'
                            : 'bg-emerald-100 dark:bg-emerald-950 text-emerald-700 dark:text-emerald-300'
                        }`}
                      >
                        -20%
                      </span>
                    </button>
                  </div>
                )}
              </div>

              <h1 className="font-solva-serif font-normal text-2xl sm:text-3xl tracking-tight text-slate-900 dark:text-white">
                {displayPlanName}
              </h1>

              {lang === 'vi' ? (
                <>
                  <div className="flex items-baseline gap-2.5 pt-0.5 flex-wrap">
                    <span
                      className="font-display text-3xl sm:text-4xl font-bold text-slate-900 dark:text-white whitespace-nowrap"
                      data-testid="checkout-amount-display"
                    >
                      {formatVnd(amountVnd)}
                    </span>
                    {discountVnd > 0 && (
                      <span className="text-base font-mono text-slate-400 dark:text-slate-500 line-through whitespace-nowrap">
                        {formatVnd(subtotalVnd)}
                      </span>
                    )}
                    <span className="text-xs text-slate-500 dark:text-slate-400 font-mono whitespace-nowrap">
                      / {details.billing_cycle === 'annual' ? 'năm' : 'tháng'}
                    </span>
                  </div>
                  <div
                    className="inline-flex items-center gap-2 px-2.5 py-1 rounded-lg bg-sky-50 dark:bg-sky-500/15 border border-sky-200/90 dark:border-sky-400/30 text-[#005BAA] dark:text-sky-200 text-xs font-mono font-medium flex-wrap"
                    data-testid="checkout-vnd-amount-display"
                  >
                    <VNPayLogo active />
                    <span>≈ ${details.amount_usd.toFixed(2)} USD</span>
                    <span className="text-[10px] text-sky-700/80 dark:text-sky-300/80">
                      (1 USD = {formatVnd(usdToVndRate)})
                    </span>
                  </div>
                </>
              ) : (
                <>
                  <div className="flex items-baseline gap-2.5 pt-0.5 flex-wrap">
                    <span
                      className="font-display text-4xl sm:text-5xl font-bold text-slate-900 dark:text-white"
                      data-testid="checkout-amount-display"
                    >
                      ${details.amount_usd.toFixed(2)}
                    </span>
                    {discountUsd > 0 && (
                      <span className="text-lg font-mono text-slate-400 dark:text-slate-500 line-through">
                        ${subtotalUsd.toFixed(2)}
                      </span>
                    )}
                    <span className="text-xs text-slate-500 dark:text-slate-400 font-mono">
                      USD / {details.billing_cycle === 'annual' ? 'year' : 'month'}
                    </span>
                  </div>
                  <div
                    className="inline-flex items-center gap-2 px-2.5 py-1 rounded-lg bg-sky-50 dark:bg-sky-500/15 border border-sky-200/90 dark:border-sky-400/30 text-[#005BAA] dark:text-sky-200 text-xs font-mono font-medium flex-wrap"
                    data-testid="checkout-vnd-amount-display"
                  >
                    {vnpayState.enabled && <VNPayLogo active />}
                    <span>≈ {formatVnd(amountVnd)}</span>
                    <span className="text-[10px] text-sky-700/80 dark:text-sky-300/80">
                      (1 USD = {formatVnd(usdToVndRate)})
                    </span>
                  </div>
                </>
              )}

              {details.billing_cycle === 'annual' && (
                <div className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-emerald-50 dark:bg-emerald-500/20 border border-emerald-200/90 dark:border-emerald-400/30 text-emerald-700 dark:text-emerald-300 text-xs font-mono font-medium">
                  <Sparkles className="h-3.5 w-3.5 shrink-0" />
                  <span>
                    {lang === 'vi'
                      ? `Chỉ ${formatVnd(monthlyEquivalentVnd)}/tháng · Tiết kiệm ${formatVnd(annualSavingsVnd)}/năm`
                      : `Only $${details.monthly_equivalent_usd}/mo · Save $${details.annual_savings_usd}/yr`}
                  </span>
                </div>
              )}
            </div>

            {/* Promo Code Box */}
            <div
              className="p-3.5 rounded-2xl bg-white/95 dark:bg-slate-900/90 border border-[#E7E3D9] dark:border-slate-800 shadow-sm space-y-2.5"
              data-testid="checkout-promo-section"
            >
              <div className="flex items-center justify-between">
                <span className="text-[11px] font-mono uppercase tracking-wider font-semibold text-slate-700 dark:text-slate-300 flex items-center gap-1.5">
                  <Tag className="h-3.5 w-3.5 text-[#005BAA] dark:text-sky-400" />
                  {lang === 'vi' ? 'Mã giảm giá' : 'Promo Code'}
                </span>
              </div>

              {details.promo_code ? (
                <div
                  className="flex items-center justify-between gap-2 p-2.5 rounded-xl bg-emerald-50 dark:bg-emerald-500/15 border border-emerald-200 dark:border-emerald-500/30 text-emerald-800 dark:text-emerald-300"
                  data-testid="checkout-applied-promo-badge"
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="px-2 py-0.5 rounded bg-emerald-700 text-white dark:bg-emerald-500/25 font-mono text-xs font-bold tracking-wider dark:text-emerald-200">
                        {details.promo_code}
                      </span>
                      <span className="text-xs font-mono font-semibold text-emerald-700 dark:text-emerald-300">
                        {lang === 'vi'
                          ? `-${formatVnd(discountVnd)} (-$${discountUsd.toFixed(2)})`
                          : `-$${discountUsd.toFixed(2)} USD`}
                      </span>
                    </div>
                    {details.promo_details?.description && (
                      <p className="text-[11px] text-emerald-700/80 dark:text-emerald-300/80 truncate mt-0.5">
                        {details.promo_details.description}
                      </p>
                    )}
                  </div>
                  <button
                    type="button"
                    data-testid="checkout-promo-remove-btn"
                    disabled={promoLoading || switchingCycle}
                    onClick={handleRemovePromoCode}
                    className="p-1.5 rounded-lg hover:bg-emerald-200/60 dark:hover:bg-emerald-500/20 text-emerald-700 dark:text-emerald-300 hover:text-emerald-950 dark:hover:text-white transition-colors cursor-pointer shrink-0"
                    title={lang === 'vi' ? 'Gỡ mã giảm giá' : 'Remove promo code'}
                    aria-label={lang === 'vi' ? 'Gỡ mã giảm giá' : 'Remove promo code'}
                  >
                    <X className="h-4 w-4" />
                  </button>
                </div>
              ) : (
                <div className="space-y-2">
                  <div className="flex gap-2">
                    <Input
                      value={promoInput}
                      onChange={(e) => {
                        setPromoInput(
                          e.target.value
                            .toUpperCase()
                            .replace(/[^A-Z0-9_-]/g, '')
                            .slice(0, 32),
                        );
                        setPromoError(null);
                      }}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter') {
                          e.preventDefault();
                          void handleApplyPromoCode();
                        }
                      }}
                      maxLength={32}
                      placeholder={
                        lang === 'vi'
                          ? 'Nhập mã ưu đãi'
                          : 'Enter promo code'
                      }
                      data-testid="checkout-promo-input"
                      className="h-9 bg-[#FBFAF6] dark:bg-slate-950 border-slate-300 dark:border-slate-700 text-slate-900 dark:text-white font-mono text-xs uppercase tracking-wider placeholder:font-sans placeholder:normal-case placeholder:tracking-normal placeholder:text-slate-400 dark:placeholder:text-slate-500 rounded-xl"
                    />
                    <Button
                      type="button"
                      size="sm"
                      disabled={promoLoading || switchingCycle}
                      data-testid="checkout-promo-apply-btn"
                      onClick={() => void handleApplyPromoCode()}
                      className="h-9 px-3.5 rounded-xl bg-[#005BAA] hover:bg-[#004A8F] text-white text-xs font-semibold shrink-0 cursor-pointer"
                    >
                      {promoLoading ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      ) : lang === 'vi' ? (
                        'Áp dụng'
                      ) : (
                        'Apply'
                      )}
                    </Button>
                  </div>

                  {/* Neutral Demo Promo Chips (only in explicit evaluator demo mode) */}
                  {showEvaluatorPromoHints && (
                    <div className="flex items-center gap-1.5 flex-wrap pt-0.5">
                      <span className="text-[10px] font-mono text-slate-500 dark:text-slate-400">
                        {lang === 'vi' ? 'Thử nhanh:' : 'Try:'}
                      </span>
                      {[
                        { code: 'CITRA2', label: '-20%' },
                        {
                          code: 'SAVE10',
                          label: lang === 'vi' ? `-${formatVnd(10 * usdToVndRate)}` : '-$10',
                        },
                      ].map((chip) => (
                        <button
                          key={chip.code}
                          type="button"
                          data-testid={`quick-promo-${chip.code}`}
                          onClick={() => {
                            setPromoInput(chip.code);
                            void handleApplyPromoCode(chip.code);
                          }}
                          className="px-2 py-0.5 rounded-md bg-[#F4F2EC] hover:bg-sky-50 dark:bg-slate-800/90 dark:hover:bg-sky-950 border border-slate-300/90 hover:border-[#005BAA] dark:border-slate-700 dark:hover:border-sky-500/50 text-[10px] font-mono text-slate-700 hover:text-[#005BAA] dark:text-slate-300 dark:hover:text-sky-200 transition-colors cursor-pointer"
                        >
                          {chip.code} ({chip.label})
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              )}

              {promoError && (
                <p
                  className="text-[11px] text-red-600 dark:text-red-400 flex items-center gap-1.5 pt-0.5"
                  data-testid="checkout-promo-error"
                >
                  <AlertCircle className="h-3.5 w-3.5 shrink-0" />
                  <span>{renderPromoErrorText(promoError)}</span>
                </p>
              )}

              {promoSuccessMsg && !promoError && (
                <p
                  className="text-[11px] text-emerald-700 dark:text-emerald-400 flex items-center gap-1.5 pt-0.5"
                  data-testid="checkout-promo-success"
                >
                  <Check className="h-3.5 w-3.5 shrink-0" />
                  <span>{promoSuccessMsg}</span>
                </p>
              )}
            </div>

            {/* Line Items Summary */}
            <div className="space-y-2.5 pt-3 border-t border-[#E7E3D9] dark:border-slate-800 text-xs">
              <div className="flex items-center justify-between gap-2 text-slate-600 dark:text-slate-300">
                <span>
                  {displayPlanName} ({billingCycleLabel})
                </span>
                <span
                  className="font-mono font-medium text-slate-900 dark:text-slate-200 whitespace-nowrap"
                  data-testid="checkout-subtotal-display"
                >
                  {lang === 'vi' ? formatVnd(subtotalVnd) : `$${subtotalUsd.toFixed(2)}`}
                </span>
              </div>
              {details.annual_savings_usd > 0 && (
                <div className="flex items-center justify-between gap-2 text-emerald-700 dark:text-emerald-400 font-medium">
                  <span>
                    {lang === 'vi'
                      ? 'Ưu đãi chu kỳ năm (-20%)'
                      : 'Annual Billing Discount (20%)'}
                  </span>
                  <span className="font-mono text-right">
                    {lang === 'vi'
                      ? `Đã áp dụng ưu đãi (-${formatVnd(annualSavingsVnd)})`
                      : `Included (-$${details.annual_savings_usd}.00)`}
                  </span>
                </div>
              )}
              {discountUsd > 0 && (
                <div
                  className="flex items-center justify-between gap-2 text-emerald-700 dark:text-emerald-400 font-medium"
                  data-testid="checkout-discount-row"
                >
                  <span>
                    {lang === 'vi' ? 'Mã giảm giá' : 'Promo Code'} (
                    {details.promo_code})
                  </span>
                  <span className="font-mono whitespace-nowrap">
                    {lang === 'vi' ? `-${formatVnd(discountVnd)}` : `-$${discountUsd.toFixed(2)}`}
                  </span>
                </div>
              )}
              <div className="flex items-center justify-between gap-2 pt-3 border-t border-[#E7E3D9] dark:border-slate-800 text-sm font-bold text-slate-900 dark:text-white">
                <span>
                  {lang === 'vi' ? 'Tổng thanh toán hôm nay' : 'Total due today'}
                </span>
                <span
                  className="font-mono whitespace-nowrap"
                  data-testid="checkout-total-due-display"
                >
                  {lang === 'vi'
                    ? formatVnd(amountVnd)
                    : `$${details.amount_usd.toFixed(2)} USD`}
                </span>
              </div>
              <div className="flex items-center justify-between gap-2 text-xs text-[#005BAA] dark:text-sky-300 font-mono font-medium">
                <span>
                  {lang === 'vi'
                    ? 'Quy đổi tham chiếu (USD):'
                    : vnpayState.enabled
                      ? 'VNPay Gateway Equivalent (VND):'
                      : 'Estimated Equivalent (VND):'}
                </span>
                <span data-testid="checkout-total-vnd-line" className="whitespace-nowrap">
                  {lang === 'vi' ? (
                    <>
                      ${details.amount_usd.toFixed(2)} USD
                      {discountUsd > 0 ? ` (-$${discountUsd.toFixed(2)})` : ''}
                    </>
                  ) : (
                    <>
                      {formatVnd(amountVnd)}
                      {discountVnd > 0 ? ` (-${formatVnd(discountVnd)})` : ''}
                    </>
                  )}
                </span>
              </div>
            </div>

            {/* Included Highlights — collapsible on mobile (<lg) so VNPay & CTA sit high on 375px screens */}
            <div className="space-y-2 pt-1">
              <button
                type="button"
                aria-expanded={mobileFeaturesOpen}
                onClick={() => setMobileFeaturesOpen((prev) => !prev)}
                className="lg:hidden w-full flex items-center justify-between gap-2 py-1.5 text-[11px] font-mono uppercase tracking-wider font-semibold text-slate-600 dark:text-slate-300 cursor-pointer"
              >
                <span>
                  {lang === 'vi'
                    ? `Quyền lợi kích hoạt ngay (${features.length})`
                    : `Instant activation includes (${features.length})`}
                </span>
                <ChevronDown
                  className={`h-3.5 w-3.5 transition-transform duration-200 ${
                    mobileFeaturesOpen ? 'rotate-180' : ''
                  }`}
                />
              </button>
              <p className="hidden lg:block text-[11px] font-mono uppercase tracking-wider font-semibold text-slate-500 dark:text-slate-400">
                {lang === 'vi'
                  ? 'Quyền lợi kích hoạt ngay:'
                  : 'Instant activation includes:'}
              </p>
              <ul
                className={`${
                  mobileFeaturesOpen ? 'block' : 'hidden'
                } lg:block space-y-1.5 text-xs text-slate-700 dark:text-slate-300`}
              >
                {features.map((f) => (
                  <li key={f} className="flex items-start gap-2">
                    <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600 dark:text-emerald-400 shrink-0 mt-0.5" />
                    <span>{f}</span>
                  </li>
                ))}
              </ul>
            </div>
          </div>

          <div className="pt-5 mt-5 border-t border-[#E7E3D9] dark:border-slate-800/80 flex items-center justify-between text-[11px] text-slate-500 dark:text-slate-400 relative z-10 flex-wrap gap-2">
            <span className="flex items-center gap-1.5">
              <Lock className="h-3.5 w-3.5 text-emerald-600 dark:text-emerald-400" />
              {lang === 'vi' ? 'Xử lý bởi' : 'Powered by'}{' '}
              <strong className="text-[#005BAA] dark:text-sky-300">VNPAY</strong>
            </span>
            <span className="font-mono text-[10px]">
              {lang === 'vi' ? 'Bảo mật chuẩn ngân hàng' : 'Bank-grade security'}
            </span>
          </div>
        </div>

        {/* ============================================================
            RIGHT COLUMN — Pure VNPay-Only Gateway OR $0 Promo Waiver
            ============================================================ */}
        <div className="lg:col-span-7 p-5 sm:p-8 lg:p-10 flex flex-col justify-center">
          <div className="max-w-lg mx-auto w-full space-y-5">
            {/* Header */}
            <div className="space-y-1">
              <div className="flex items-center justify-between gap-2 flex-wrap">
                <h2 className="font-display text-xl sm:text-2xl font-bold text-slate-900 dark:text-white">
                  {isPromoWaiver
                    ? lang === 'vi'
                      ? 'Kích hoạt gói ưu đãi miễn phí'
                      : 'Free Plan Activation'
                    : lang === 'vi'
                      ? 'Thanh toán bảo mật qua VNPay'
                      : 'CITRA × VNPay Secure Checkout'}
                </h2>
                {!isPromoWaiver && (
                  <div className="flex items-center gap-1.5">
                    <VNPayLogo active={vnpayState.enabled} />
                    {vnpayState.isSandbox && (
                      <span
                        data-testid="vnpay-sandbox-badge"
                        className="inline-flex items-center px-2 py-0.5 rounded-md bg-amber-50 dark:bg-amber-950/70 border border-amber-300/90 dark:border-amber-700/80 text-amber-800 dark:text-amber-300 font-mono text-[10px] font-bold uppercase tracking-wider"
                      >
                        {t('checkout.vnpaySandboxBadge')}
                      </span>
                    )}
                  </div>
                )}
              </div>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                {lang === 'vi'
                  ? `Tài khoản nhận gói: ${details.customer_email}`
                  : `Subscribing account: ${details.customer_email}`}
              </p>
            </div>

            {error && (
              <div
                className="p-3 rounded-xl bg-red-50 dark:bg-red-950/50 border border-red-200 dark:border-red-800 text-xs text-red-700 dark:text-red-300 flex items-center gap-2"
                data-testid="checkout-error-banner"
              >
                <AlertCircle className="h-4 w-4 shrink-0" />
                <span>{error}</span>
              </div>
            )}

            {isPromoWaiver ? (
              /* ============================================================
                 1-CLICK $0.00 PROMO WAIVER ACTIVATION PANEL (e.g. VIP100)
                 ============================================================ */
              <div
                className="p-5 sm:p-6 rounded-2xl border-2 border-emerald-400/60 dark:border-emerald-700/70 bg-gradient-to-b from-emerald-50/80 to-white dark:from-emerald-950/30 dark:to-slate-950 space-y-4"
                data-testid="promo-waiver-panel"
              >
                <div className="flex items-start gap-3">
                  <div className="w-11 h-11 rounded-2xl bg-emerald-500/15 dark:bg-emerald-500/20 border border-emerald-400/40 text-emerald-700 dark:text-emerald-300 flex items-center justify-center shrink-0">
                    <Gift className="h-5 w-5" />
                  </div>
                  <div className="space-y-1 min-w-0">
                    <div className="flex items-center gap-2 flex-wrap">
                      <h3 className="font-display text-base font-bold text-slate-900 dark:text-white">
                        {lang === 'vi'
                          ? 'Miễn phí 100% với mã ưu đãi'
                          : '100% Covered by Promo Waiver'}
                      </h3>
                      {details.promo_code && (
                        <span className="px-2 py-0.5 rounded-md bg-emerald-700 text-white font-mono text-[10px] font-bold tracking-wider">
                          {details.promo_code}
                        </span>
                      )}
                    </div>
                    <p className="text-xs text-slate-600 dark:text-slate-300 leading-relaxed">
                      {lang === 'vi'
                        ? 'Đơn hàng của bạn có tổng thanh toán 0 ₫. Không cần chuyển hướng sang cổng thanh toán VNPay — nhấn nút bên dưới để kích hoạt gói ngay lập tức.'
                        : 'Your order total is $0.00 (0 ₫). No VNPay redirect is required — click below to activate your upgraded plan immediately.'}
                    </p>
                  </div>
                </div>

                <div className="p-3 rounded-xl bg-white dark:bg-slate-900/90 border border-emerald-200/80 dark:border-emerald-800/70 flex items-center justify-between text-xs">
                  <span className="text-slate-600 dark:text-slate-300 font-medium">
                    {lang === 'vi' ? 'Tổng thanh toán:' : 'Total due today:'}
                  </span>
                  <span className="font-mono text-base font-bold text-emerald-700 dark:text-emerald-300">
                    {lang === 'vi' ? '0 ₫ ($0.00)' : '$0.00 (0 ₫)'}
                  </span>
                </div>

                <Button
                  type="button"
                  disabled={submitting || switchingCycle}
                  data-testid="promo-waiver-activate-btn"
                  onClick={() => void handleConfirmPromoWaiver()}
                  className="w-full h-12 rounded-xl bg-emerald-700 hover:bg-emerald-800 text-white font-semibold text-sm shadow-lg cursor-pointer"
                >
                  {submitting ? (
                    <>
                      <Loader2 className="h-4 w-4 animate-spin mr-2" />
                      {lang === 'vi'
                        ? 'Đang kích hoạt gói miễn phí...'
                        : 'Activating free plan...'}
                    </>
                  ) : (
                    <>
                      <Sparkles className="h-4 w-4 mr-2" />
                      {lang === 'vi'
                        ? `Kích hoạt miễn phí ngay · ${displayPlanName}`
                        : `Activate Free Plan · ${details.plan_name}`}
                    </>
                  )}
                </Button>
              </div>
            ) : !vnpayState.enabled ? (
              /* ============================================================
                 VNPAY DISABLED / TEMPORARILY UNAVAILABLE STATE
                 ============================================================ */
              <div
                className="p-5 sm:p-6 rounded-2xl border border-amber-300/80 dark:border-amber-800/70 bg-amber-50/70 dark:bg-amber-950/30 space-y-4"
                data-testid="vnpay-unavailable-panel"
              >
                <div className="flex items-start gap-3">
                  <div className="w-10 h-10 rounded-xl bg-amber-100 dark:bg-amber-900/60 border border-amber-300 dark:border-amber-700 text-amber-800 dark:text-amber-300 flex items-center justify-center shrink-0">
                    <AlertCircle className="h-5 w-5" />
                  </div>
                  <div className="space-y-1">
                    <div className="flex items-center gap-2 flex-wrap">
                      <h3 className="font-display text-base font-bold text-slate-900 dark:text-white">
                        {lang === 'vi' ? 'Cổng thanh toán VNPay' : 'VNPay Payment Gateway'}
                      </h3>
                      <span
                        data-testid="vnpay-unavailable-badge"
                        className="px-2 py-0.5 rounded-md bg-amber-100 dark:bg-amber-900/70 border border-amber-300 dark:border-amber-700 text-amber-900 dark:text-amber-200 font-mono text-[10px] font-bold uppercase"
                      >
                        {t('checkout.vnpayUnavailableBadge')}
                      </span>
                    </div>
                    <p className="text-xs text-slate-700 dark:text-slate-300 leading-relaxed">
                      {t('checkout.vnpayTemporarilyDisabled')}
                    </p>
                  </div>
                </div>
                <Button
                  type="button"
                  disabled
                  data-testid="vnpay-launch-gateway-btn"
                  className="w-full h-12 rounded-xl bg-slate-300 dark:bg-slate-800 text-slate-600 dark:text-slate-400 font-semibold text-sm cursor-not-allowed"
                >
                  {t('checkout.vnpayUnavailableBadge')}
                </Button>
              </div>
            ) : (
              /* ============================================================
                 PURE VNPAY PAYMENT PANEL (3 VERIFIED CHANNELS, ZERO CODE 76)
                 ============================================================ */
              <div
                className="p-4 sm:p-5 rounded-2xl border border-[#005BAA]/30 dark:border-sky-400/35 bg-gradient-to-b from-sky-50/70 to-white dark:from-slate-900 dark:to-slate-950 space-y-4"
                data-testid="vnpay-tab-panel"
              >
                {/* Header & Amount in VND */}
                <div className="flex items-start justify-between gap-2 pb-3 border-b border-slate-200/80 dark:border-slate-700/80">
                  <div className="flex items-center gap-2.5 min-w-0">
                    <div
                      className="w-10 h-10 rounded-xl bg-white dark:bg-slate-950 border border-sky-200/90 dark:border-sky-400/35 shadow-sm flex items-center justify-center shrink-0"
                      data-testid="vnpay-panel-logo-badge"
                    >
                      <span className="font-sans font-black text-[10px] tracking-tighter leading-none select-none">
                        <span className="text-[#ED1C24]">VN</span>
                        <span className="text-[#005BAA] dark:text-sky-300">PAY</span>
                      </span>
                    </div>
                    <div className="min-w-0">
                      <h3 className="font-display text-sm sm:text-base font-bold text-slate-900 dark:text-white">
                        {lang === 'vi'
                          ? 'Cổng thanh toán VNPAY'
                          : 'VNPAY Payment Gateway'}
                      </h3>
                      <p className="text-[11px] text-slate-600 dark:text-slate-300">
                        {lang === 'vi'
                          ? 'Hỗ trợ 40+ Ngân hàng Việt Nam (ATM/NAPAS, Ví VNPay & Thẻ quốc tế qua VNPay)'
                          : 'Supports 40+ Vietnamese banks via VNPay Gateway, Domestic ATM & International Cards'}
                      </p>
                    </div>
                  </div>
                </div>

                {/* ONE concise amber SANDBOX status strip (strictly hidden in live mode) */}
                {vnpayState.isSandbox && (
                  <div
                    data-testid="vnpay-sandbox-hint"
                    className="rounded-xl bg-amber-50/90 dark:bg-amber-950/45 border border-amber-300/80 dark:border-amber-800/70 px-3 py-2 text-[11px] leading-relaxed text-amber-950 dark:text-amber-200 flex items-center gap-2"
                  >
                    <ShieldCheck className="h-4 w-4 text-amber-700 dark:text-amber-300 shrink-0" />
                    <span>{t('checkout.vnpaySandboxHint')}</span>
                  </div>
                )}

                {/* VND Settlement Breakdown Box */}
                <div className="p-3 rounded-xl bg-sky-50/90 dark:bg-slate-950/90 border border-sky-200/80 dark:border-slate-700 text-slate-900 dark:text-white flex items-center justify-between gap-2 flex-wrap">
                  <div>
                    <span className="text-[10px] font-mono uppercase tracking-wider text-slate-600 dark:text-slate-300 block">
                      {lang === 'vi'
                        ? 'Số tiền thanh toán qua VNPay (VND)'
                        : 'VNPay Settlement Amount (VND)'}
                    </span>
                    <span
                      className="font-display text-xl sm:text-2xl font-bold text-emerald-700 dark:text-emerald-300"
                      data-testid="vnpay-panel-amount-vnd"
                    >
                      {formatVnd(amountVnd)}
                    </span>
                  </div>
                  <div className="text-right font-mono text-[11px] text-slate-600 dark:text-slate-200">
                    <div>
                      ${details.amount_usd.toFixed(2)} USD × {formatVnd(usdToVndRate)}
                    </div>
                  </div>
                </div>

                {/* 3 Verified VNPay Channels (zero VNPAYQR Code-76 button) */}
                <div className="space-y-1.5">
                  <Label className="text-xs font-semibold text-slate-900 dark:text-slate-100">
                    {lang === 'vi'
                      ? '1. Chọn kênh thanh toán VNPay:'
                      : '1. Select VNPay Payment Channel:'}
                  </Label>
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                    {/* Channel 1: VNPay Gateway (All Methods — omits bank_code) */}
                    <button
                      type="button"
                      data-testid="vnpay-channel-gateway"
                      aria-pressed={vnpayChannel === 'gateway'}
                      onClick={() => handleSelectVNPayChannel('gateway')}
                      className={`min-h-[44px] p-2.5 rounded-xl border text-left transition-all cursor-pointer ${
                        vnpayChannel === 'gateway'
                          ? 'border-[#005BAA] dark:border-sky-400 bg-sky-50/90 dark:bg-sky-950/80 text-[#005BAA] dark:text-sky-100 ring-1 ring-[#005BAA]/30 dark:ring-sky-400/40'
                          : 'border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900/90 text-slate-700 dark:text-slate-200 hover:border-sky-400/70'
                      }`}
                    >
                      <div className="flex items-center justify-between mb-1 gap-1">
                        <Wallet className="h-4 w-4 text-[#ED1C24] dark:text-rose-400 shrink-0" />
                        <span className="text-[9px] font-mono uppercase px-1.5 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-200 whitespace-nowrap">
                          {lang === 'vi' ? 'Tất cả' : 'All Methods'}
                        </span>
                      </div>
                      <p className="text-xs font-bold">
                        {lang === 'vi' ? 'Cổng VNPay' : 'VNPay Gateway'}
                      </p>
                      <p className="text-[10px] text-slate-600 dark:text-slate-300">
                        {lang === 'vi' ? 'Mọi kênh trên VNPay' : 'Choose on VNPay'}
                      </p>
                    </button>

                    {/* Channel 2: Domestic ATM / NAPAS Bank Card */}
                    <button
                      type="button"
                      data-testid="vnpay-channel-atm"
                      aria-pressed={vnpayChannel === 'atm'}
                      onClick={() => handleSelectVNPayChannel('atm')}
                      className={`min-h-[44px] p-2.5 rounded-xl border text-left transition-all cursor-pointer ${
                        vnpayChannel === 'atm'
                          ? 'border-[#005BAA] dark:border-sky-400 bg-sky-50/90 dark:bg-sky-950/80 text-[#005BAA] dark:text-sky-100 ring-1 ring-[#005BAA]/30 dark:ring-sky-400/40'
                          : 'border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900/90 text-slate-700 dark:text-slate-200 hover:border-sky-400/70'
                      }`}
                    >
                      <div className="flex items-center justify-between mb-1 gap-1">
                        <Building2 className="h-4 w-4 text-[#005BAA] dark:text-sky-300 shrink-0" />
                        <span className="text-[9px] font-mono uppercase px-1.5 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-200 whitespace-nowrap">
                          ATM / NAPAS
                        </span>
                      </div>
                      <p className="text-xs font-bold">
                        {lang === 'vi' ? 'Thẻ ATM nội địa' : 'Domestic ATM Card'}
                      </p>
                      <p className="text-[10px] text-slate-600 dark:text-slate-300">
                        {lang === 'vi' ? 'NCB, VCB, TCB, BIDV...' : '40+ Vietnam Banks'}
                      </p>
                    </button>

                    {/* Channel 3: International Card via VNPay */}
                    <button
                      type="button"
                      data-testid="vnpay-channel-intcard"
                      aria-pressed={vnpayChannel === 'intcard'}
                      onClick={() => handleSelectVNPayChannel('intcard')}
                      className={`min-h-[44px] p-2.5 rounded-xl border text-left transition-all cursor-pointer ${
                        vnpayChannel === 'intcard'
                          ? 'border-[#005BAA] dark:border-sky-400 bg-sky-50/90 dark:bg-sky-950/80 text-[#005BAA] dark:text-sky-100 ring-1 ring-[#005BAA]/30 dark:ring-sky-400/40'
                          : 'border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900/90 text-slate-700 dark:text-slate-200 hover:border-sky-400/70'
                      }`}
                    >
                      <div className="flex items-center justify-between mb-1 gap-1">
                        <Globe className="h-4 w-4 text-indigo-600 dark:text-indigo-300 shrink-0" />
                        <span className="text-[9px] font-mono uppercase px-1.5 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-200 whitespace-nowrap">
                          {lang === 'vi' ? 'Quốc tế' : 'Global'}
                        </span>
                      </div>
                      <p className="text-xs font-bold">
                        {lang === 'vi' ? 'Thẻ quốc tế VNPay' : 'Intl Card via VNPay'}
                      </p>
                      <p className="text-[10px] text-slate-600 dark:text-slate-300">
                        {lang === 'vi' ? 'Xử lý qua cổng VNPay' : 'Direct via VNPay'}
                      </p>
                    </button>
                  </div>
                </div>

                {/* 9-Bank Picker Grid (for Domestic ATM channel, >=44px mobile tap targets) */}
                {vnpayChannel === 'atm' && (
                  <div className="space-y-1.5" data-testid="vnpay-bank-picker">
                    <div className="flex items-center justify-between gap-2 flex-wrap">
                      <Label className="text-xs font-semibold text-slate-900 dark:text-slate-100">
                        {lang === 'vi'
                          ? '2. Chọn ngân hàng thanh toán:'
                          : '2. Select Issuing Bank:'}
                      </Label>
                      {vnpayState.isSandbox && (
                        <span className="text-[10px] font-mono text-amber-700 dark:text-amber-300">
                          {lang === 'vi'
                            ? 'Khuyên dùng NCB cho thẻ test'
                            : 'Use NCB for sandbox test card'}
                        </span>
                      )}
                    </div>
                    <div className="grid grid-cols-3 gap-2">
                      {VNPAY_BANKS_UI.map((bank) => {
                        const selected = vnpayBankCode === bank.code;
                        return (
                          <button
                            key={bank.code}
                            type="button"
                            data-testid={`vnpay-bank-${bank.code}`}
                            aria-pressed={selected}
                            onClick={() => {
                              setVnpayBankCode(bank.code);
                              setError(null);
                            }}
                            title={lang === 'vi' ? bank.name_vi : bank.name_en}
                            className={`min-h-[44px] py-2 px-2.5 rounded-xl border text-left transition-all cursor-pointer flex items-center justify-between gap-1 ${
                              selected
                                ? 'border-[#005BAA] dark:border-sky-400 bg-[#005BAA] dark:bg-sky-700 text-white font-bold shadow-sm'
                                : 'border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900/90 text-slate-700 dark:text-slate-200 hover:border-sky-400'
                            }`}
                          >
                            <div className="min-w-0">
                              <span className="text-xs font-mono block truncate leading-tight">
                                {bank.short}
                              </span>
                              <span
                                className={`text-[9px] block truncate leading-tight ${
                                  selected
                                    ? 'text-sky-100'
                                    : 'text-slate-500 dark:text-slate-400'
                                }`}
                              >
                                {lang === 'vi' ? bank.name_vi : bank.name_en}
                              </span>
                            </div>
                            {selected && <Check className="h-3.5 w-3.5 shrink-0" />}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                )}

                {/* ONE Collapsible NCB Sandbox Test Card Helper with 1-Click Copy (STRICTLY hidden in live mode) */}
                {vnpayState.isSandbox && (
                  <details
                    data-testid="vnpay-sandbox-card-helper"
                    className="group rounded-xl bg-slate-50/95 dark:bg-slate-900/90 border border-slate-200/90 dark:border-slate-700 px-3.5 py-2.5 text-[11px] text-slate-700 dark:text-slate-200"
                  >
                    <summary className="list-none [&::-webkit-details-marker]:hidden flex items-center justify-between gap-2 font-semibold cursor-pointer select-none min-h-[28px]">
                      <span className="inline-flex items-center gap-1.5">
                        <CreditCard className="h-3.5 w-3.5 text-[#005BAA] dark:text-sky-300 shrink-0" />
                        <span>
                          {lang === 'vi'
                            ? 'Thẻ Test NCB Sandbox (nhấn để sao chép)'
                            : 'NCB Sandbox Test Card (click to copy)'}
                        </span>
                      </span>
                      <ChevronDown className="h-3.5 w-3.5 text-slate-400 transition-transform duration-200 group-open:rotate-180 shrink-0" />
                    </summary>

                    <div className="pt-2.5 mt-2 border-t border-slate-200/80 dark:border-slate-700/80 space-y-2.5">
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5">
                        {[
                          {
                            id: 'card',
                            testId: 'copy-sandbox-card',
                            label: lang === 'vi' ? 'Số thẻ NCB' : 'Card Number',
                            value: VNPAY_SANDBOX_SUCCESS_CARD.cardNumber,
                          },
                          {
                            id: 'holder',
                            testId: 'copy-sandbox-holder',
                            label: lang === 'vi' ? 'Chủ thẻ' : 'Cardholder',
                            value: VNPAY_SANDBOX_SUCCESS_CARD.cardHolder,
                          },
                          {
                            id: 'issue',
                            testId: 'copy-sandbox-issue',
                            label: lang === 'vi' ? 'Ngày phát hành' : 'Issue Date',
                            value: VNPAY_SANDBOX_SUCCESS_CARD.issueDate,
                          },
                          {
                            id: 'otp',
                            testId: 'copy-sandbox-otp',
                            label: 'OTP',
                            value: VNPAY_SANDBOX_SUCCESS_CARD.otp,
                          },
                        ].map((item) => {
                          const isCopied = copiedField === item.id;
                          return (
                            <div
                              key={item.id}
                              className="flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-lg bg-white dark:bg-slate-950 border border-slate-200/80 dark:border-slate-800"
                            >
                              <div className="min-w-0">
                                <span className="block text-[9.5px] uppercase tracking-wider text-slate-500 dark:text-slate-400">
                                  {item.label}
                                </span>
                                <span className="font-mono text-[11px] font-semibold text-slate-900 dark:text-slate-100 select-all">
                                  {item.value}
                                </span>
                              </div>
                              <button
                                type="button"
                                data-testid={item.testId}
                                onClick={() => void handleCopySandboxValue(item.id, item.value)}
                                aria-label={
                                  lang === 'vi'
                                    ? `Sao chép ${item.label}`
                                    : `Copy ${item.label}`
                                }
                                className={`inline-flex items-center gap-1 px-2 py-1 rounded-md text-[10px] font-medium border transition-colors cursor-pointer shrink-0 ${
                                  isCopied
                                    ? 'bg-emerald-50 dark:bg-emerald-950/60 border-emerald-300 dark:border-emerald-700 text-emerald-700 dark:text-emerald-300'
                                    : 'bg-slate-50 dark:bg-slate-900 border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300 hover:border-[#005BAA] hover:text-[#005BAA] dark:hover:text-sky-300'
                                }`}
                              >
                                {isCopied ? (
                                  <>
                                    <Check className="h-3 w-3" />
                                    <span>{lang === 'vi' ? 'Đã chép' : 'Copied'}</span>
                                  </>
                                ) : (
                                  <>
                                    <Copy className="h-3 w-3" />
                                    <span>{lang === 'vi' ? 'Chép' : 'Copy'}</span>
                                  </>
                                )}
                              </button>
                            </div>
                          );
                        })}
                      </div>

                      {/* Live-verified error scenario test cards */}
                      <div className="pt-2 border-t border-slate-200/70 dark:border-slate-800 space-y-1.5">
                        <p className="text-[10px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                          {lang === 'vi'
                            ? 'Thẻ kiểm thử kịch bản lỗi (Sandbox)'
                            : 'Error Scenario Test Cards (Sandbox)'}
                        </p>
                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5">
                          {[
                            {
                              id: 'card-51',
                              testId: 'copy-sandbox-card-51',
                              label:
                                lang === 'vi'
                                  ? 'Mã 51 · Thiếu số dư'
                                  : 'Code 51 · Insufficient funds',
                              value: VNPAY_SANDBOX_ERROR_CARDS.insufficientFunds51,
                            },
                            {
                              id: 'card-12',
                              testId: 'copy-sandbox-card-12',
                              label:
                                lang === 'vi'
                                  ? 'Mã 12 · Thẻ bị khóa'
                                  : 'Code 12 · Card locked',
                              value: VNPAY_SANDBOX_ERROR_CARDS.lockedCard12,
                            },
                          ].map((errCard) => {
                            const isCopied = copiedField === errCard.id;
                            return (
                              <div
                                key={errCard.id}
                                className="flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-lg bg-white dark:bg-slate-950 border border-slate-200/80 dark:border-slate-800"
                              >
                                <div className="min-w-0">
                                  <span className="block text-[9.5px] text-amber-800 dark:text-amber-300 font-medium">
                                    {errCard.label}
                                  </span>
                                  <span className="font-mono text-[10.5px] text-slate-800 dark:text-slate-200 select-all">
                                    {errCard.value}
                                  </span>
                                </div>
                                <button
                                  type="button"
                                  data-testid={errCard.testId}
                                  onClick={() =>
                                    void handleCopySandboxValue(errCard.id, errCard.value)
                                  }
                                  aria-label={
                                    lang === 'vi'
                                      ? `Sao chép ${errCard.label}`
                                      : `Copy ${errCard.label}`
                                  }
                                  className={`inline-flex items-center gap-1 px-2 py-1 rounded-md text-[10px] font-medium border transition-colors cursor-pointer shrink-0 ${
                                    isCopied
                                      ? 'bg-emerald-50 dark:bg-emerald-950/60 border-emerald-300 dark:border-emerald-700 text-emerald-700 dark:text-emerald-300'
                                      : 'bg-slate-50 dark:bg-slate-900 border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300 hover:border-[#005BAA] hover:text-[#005BAA] dark:hover:text-sky-300'
                                  }`}
                                >
                                  {isCopied ? (
                                    <Check className="h-3 w-3" />
                                  ) : (
                                    <Copy className="h-3 w-3" />
                                  )}
                                </button>
                              </div>
                            );
                          })}
                        </div>
                      </div>
                    </div>
                  </details>
                )}

                {/* Primary VNPay CTA */}
                <Button
                  type="button"
                  disabled={submitting || switchingCycle}
                  data-testid="vnpay-launch-gateway-btn"
                  onClick={() => void handleLaunchVNPayGateway()}
                  className="w-full h-12 rounded-xl bg-gradient-to-r from-[#005BAA] to-[#0072CE] hover:from-[#004A8F] hover:to-[#005BAA] text-white font-semibold text-sm shadow-lg cursor-pointer"
                >
                  {submitting ? (
                    <>
                      <Loader2 className="h-4 w-4 animate-spin mr-2" />
                      {lang === 'vi'
                        ? 'Đang kết nối cổng thanh toán VNPay...'
                        : 'Opening VNPay Gateway...'}
                    </>
                  ) : (
                    <>
                      <Lock className="h-4 w-4 mr-2" />
                      {lang === 'vi'
                        ? `Thanh toán qua VNPay · ${formatVnd(amountVnd)}`
                        : `Pay with VNPay · ${formatVnd(amountVnd)} ($${details.amount_usd.toFixed(2)})`}
                    </>
                  )}
                </Button>
              </div>
            )}

            {/* Sensitive Payment Data Notice (DLCN-02, Luật 91/2025/QH15 & NĐ 356/2025/NĐ-CP) */}
            <div
              data-testid="checkout-sensitive-data-notice"
              className="rounded-[14px] border border-[#E7E3D9] dark:border-[#332F26] bg-[#F4F2EC]/85 dark:bg-[#1E1C17]/80 p-3.5 flex items-start gap-3 font-solva-sans text-[11.5px] leading-[18px] text-[#56524A] dark:text-[#A8A296]"
            >
              <span className="mt-0.5 inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-[7px] bg-white dark:bg-[#141310] border border-[#E7E3D9] dark:border-[#332F26] text-[#1C1A15] dark:text-[#FBFAF6] shadow-sm">
                <Lock className="h-3.5 w-3.5" />
              </span>
              <div className="min-w-0">
                <span className="font-medium text-[#1C1A15] dark:text-[#FBFAF6]">
                  {t('privacyCompliance.checkoutSensitiveTitle')}:{' '}
                </span>
                {t('privacyCompliance.checkoutSensitiveBody')}{' '}
                <Link
                  to="/privacy#sensitive-data"
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 font-medium text-[#1C1A15] dark:text-[#FBFAF6] underline underline-offset-4 decoration-[#1C1A15]/40 dark:decoration-[#FBFAF6]/40 hover:opacity-75 transition-opacity"
                >
                  <span>{t('privacyCompliance.policyLinkLabel')}</span>
                  <ExternalLink className="h-3 w-3" />
                </Link>
                .
              </div>
            </div>

            <p className="text-[11px] text-center text-slate-500 flex items-center justify-center gap-1.5">
              <ShieldCheck className="h-3.5 w-3.5 text-emerald-500 shrink-0" />
              {lang === 'vi'
                ? 'Bảo mật thanh toán chuẩn ngân hàng qua VNPay: Không lưu số thẻ hay mã OTP. Nâng cấp tức thì.'
                : 'Bank-grade VNPay checkout security: Card numbers and OTP are never stored. Instant upgrade.'}
            </p>
          </div>
        </div>
      </div>

      {/* ============================================================
          LOCAL VNPAY SANDBOX SIMULATOR MODAL
          Rendered ONLY when backend returns external_redirect === false
          (local dev / automated unit tests; disabled in production).
          ============================================================ */}
      {vnpayModalPresence.mounted &&
        vnpayGatewayData &&
        typeof document !== 'undefined' &&
        createPortal(
          <div
            data-phase={vnpayModalPresence.phase}
            className={`fixed inset-0 z-[100] bg-black/70 backdrop-blur-sm flex items-end sm:items-center justify-center p-0 sm:p-4 transition-opacity duration-150 ${
              vnpayModalPresence.phase === 'closing' ? 'opacity-0 pointer-events-none' : 'opacity-100'
            }`}
            data-testid="vnpay-gateway-modal"
            onClick={(e) => {
              if (e.target === e.currentTarget && !submitting) {
                setVnpayModalOpen(false);
              }
            }}
          >
            <div
              {...vnpayDialog.dialogProps}
              className={`w-full max-w-lg max-h-[92dvh] overflow-y-auto rounded-t-3xl sm:rounded-3xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 shadow-2xl p-5 sm:p-6 pb-[max(1.5rem,env(safe-area-inset-bottom))] space-y-4 outline-none transition-transform duration-150 ${
                vnpayModalPresence.phase === 'closing' ? 'scale-95' : 'scale-100'
              }`}
            >
              {/* Mobile Drag Handle Pill */}
              <div className="sm:hidden w-10 h-1.5 rounded-full bg-slate-200 dark:bg-slate-700 mx-auto -mt-1 mb-1" />

              {/* VNPay Gateway Header */}
              <div className="flex items-center justify-between pb-3 border-b border-slate-200 dark:border-slate-800">
                <div className="flex items-center gap-2.5">
                  <div className="px-2.5 py-1.5 rounded-xl bg-white dark:bg-slate-950 border border-slate-200 dark:border-slate-800 shadow-sm font-black text-xs tracking-tight flex items-center gap-0.5">
                    <span className="text-[#ED1C24]">VN</span>
                    <span className="text-[#005BAA] dark:text-[#3898FF]">PAY</span>
                    <span className="ml-1 text-[9px] font-mono text-emerald-700 dark:text-emerald-400">
                      {vnpayState.isSandbox ? t('checkout.vnpaySandboxBadge') : 'GATEWAY'}
                    </span>
                  </div>
                  <div>
                    <h3
                      id={vnpayDialog.titleId}
                      className="font-display text-sm sm:text-base font-bold text-slate-900 dark:text-white"
                    >
                      {lang === 'vi'
                        ? 'Thanh toán qua VNPAY'
                        : 'Pay with VNPAY'}
                    </h3>
                    <p className="text-[11px] font-mono text-slate-500">
                      {lang === 'vi' ? 'Mã đơn hàng:' : 'Order ID:'}{' '}
                      <strong
                        className="text-slate-800 dark:text-slate-200"
                        data-testid="vnpay-modal-txn-ref"
                      >
                        {vnpayGatewayData.vnp_txn_ref}
                      </strong>
                    </p>
                  </div>
                </div>
                <button
                  type="button"
                  data-testid="vnpay-modal-close-btn"
                  disabled={submitting}
                  onClick={() => setVnpayModalOpen(false)}
                  aria-label={lang === 'vi' ? 'Đóng cổng thanh toán VNPay' : 'Close VNPay modal'}
                  className="p-1.5 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-800 text-slate-500 cursor-pointer"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>

              {/* Order Amount Summary */}
              <div
                className="p-3.5 rounded-2xl bg-[#F4F2EC]/90 dark:bg-slate-950 border border-[#E7E3D9] dark:border-slate-800 text-slate-900 dark:text-white space-y-2 text-xs"
                data-testid="vnpay-signature-inspector"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-slate-600 dark:text-slate-400">
                    {lang === 'vi' ? 'Số tiền thanh toán:' : 'Payment Amount:'}
                  </span>
                  <span
                    className="font-display text-lg font-bold text-emerald-700 dark:text-emerald-400"
                    data-testid="vnpay-modal-amount-vnd"
                  >
                    {formatVnd(vnpayGatewayData.amount_vnd)}
                  </span>
                </div>
              </div>

              {/* Modal Payment Mode Switcher: ATM Card vs VNPAY-QR */}
              <div className="grid grid-cols-2 gap-2 p-1 rounded-xl bg-slate-100 dark:bg-slate-800">
                <button
                  type="button"
                  data-testid="vnpay-modal-tab-atm"
                  onClick={() => {
                    setVnpayModalTab('atm');
                    setVnpayModalError(null);
                  }}
                  className={`py-2 px-3 rounded-lg text-xs font-semibold flex items-center justify-center gap-1.5 transition-all cursor-pointer ${
                    vnpayModalTab === 'atm'
                      ? 'bg-white dark:bg-slate-900 text-[#005BAA] dark:text-sky-400 shadow-sm'
                      : 'text-slate-600 dark:text-slate-400'
                  }`}
                >
                  <Building2 className="h-3.5 w-3.5" />
                  <span>
                    {lang === 'vi'
                      ? `Thẻ ATM (${vnpayBankCode || 'NCB'})`
                      : `ATM Card (${vnpayBankCode || 'NCB'})`}
                  </span>
                </button>
                <button
                  type="button"
                  data-testid="vnpay-modal-tab-qr"
                  onClick={() => {
                    setVnpayModalTab('qr');
                    setVnpayModalError(null);
                  }}
                  className={`py-2 px-3 rounded-lg text-xs font-semibold flex items-center justify-center gap-1.5 transition-all cursor-pointer ${
                    vnpayModalTab === 'qr'
                      ? 'bg-white dark:bg-slate-900 text-[#ED1C24] dark:text-rose-400 shadow-sm'
                      : 'text-slate-600 dark:text-slate-400'
                  }`}
                >
                  <QrCode className="h-3.5 w-3.5" />
                  <span>{lang === 'vi' ? 'Quét mã VNPAY-QR' : 'Scan VNPAY-QR'}</span>
                </button>
              </div>

              {vnpayModalError && (
                <div
                  className="p-3 rounded-xl bg-red-50 dark:bg-red-950/60 border border-red-200 dark:border-red-800 text-xs text-red-700 dark:text-red-300 flex items-start gap-2"
                  data-testid="vnpay-modal-error"
                >
                  <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
                  <span>{vnpayModalError}</span>
                </div>
              )}

              {vnpayModalTab === 'atm' ? (
                <div className="space-y-3">
                  {/* 1-Click Test Card Helper (only in Sandbox mode) */}
                  {vnpayState.isSandbox && (
                    <div className="space-y-1.5">
                      <span className="text-[11px] font-semibold text-slate-600 dark:text-slate-300 block">
                        {lang === 'vi'
                          ? 'Chế độ thử nghiệm — điền nhanh thẻ mẫu:'
                          : 'Test mode — quick-fill sample card:'}
                      </span>
                      <div className="grid grid-cols-3 gap-1.5">
                        <button
                          type="button"
                          data-testid="vnpay-testcard-00"
                          onClick={() => handleAutofillVNPayTestCard('00')}
                          className={`py-1.5 px-2 rounded-lg text-[11px] font-medium border transition-all cursor-pointer ${
                            vnpayCardNumber === VNPAY_SANDBOX_SUCCESS_CARD.cardNumber
                              ? 'bg-emerald-700 text-white border-emerald-700'
                              : 'bg-slate-50 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border-slate-200 dark:border-slate-700'
                          }`}
                        >
                          {lang === 'vi' ? '✓ Thành công' : '✓ Approved'}
                        </button>
                        <button
                          type="button"
                          data-testid="vnpay-testcard-51"
                          onClick={() => handleAutofillVNPayTestCard('51')}
                          className={`py-1.5 px-2 rounded-lg text-[11px] font-medium border transition-all cursor-pointer ${
                            vnpayCardNumber === VNPAY_SANDBOX_ERROR_CARDS.insufficientFunds51
                              ? 'bg-amber-700 text-white border-amber-700'
                              : 'bg-slate-50 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border-slate-200 dark:border-slate-700'
                          }`}
                        >
                          {lang === 'vi' ? '⚠ Thiếu số dư' : '⚠ Low balance'}
                        </button>
                        <button
                          type="button"
                          data-testid="vnpay-testcard-12"
                          onClick={() => handleAutofillVNPayTestCard('12')}
                          className={`py-1.5 px-2 rounded-lg text-[11px] font-medium border transition-all cursor-pointer ${
                            vnpayCardNumber === VNPAY_SANDBOX_ERROR_CARDS.lockedCard12
                              ? 'bg-rose-600 text-white border-rose-600'
                              : 'bg-slate-50 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border-slate-200 dark:border-slate-700'
                          }`}
                        >
                          {lang === 'vi' ? '✕ Thẻ bị khóa' : '✕ Locked card'}
                        </button>
                      </div>
                    </div>
                  )}

                  {/* Card Number */}
                  <div className="flex flex-col gap-1">
                    <Label
                      htmlFor="vnpay-card-number"
                      className="text-xs font-semibold flex items-center gap-1 h-4"
                    >
                      {lang === 'vi'
                        ? 'Số thẻ ATM nội địa'
                        : 'Domestic ATM Card Number'}
                    </Label>
                    <Input
                      id="vnpay-card-number"
                      data-testid="vnpay-card-number-input"
                      value={vnpayCardNumber}
                      onChange={(e) =>
                        setVnpayCardNumber(e.target.value.replace(/\D/g, '').slice(0, 19))
                      }
                      placeholder="9704 1985 2619 1432 198"
                      className="font-mono text-sm h-10 rounded-xl"
                    />
                  </div>

                  {/* Card Holder & Issue Date */}
                  <div className="grid grid-cols-2 gap-2.5">
                    <div className="flex flex-col gap-1">
                      <Label
                        htmlFor="vnpay-card-holder"
                        className="text-xs font-semibold flex items-center gap-1 h-4"
                      >
                        {lang === 'vi' ? 'Tên chủ thẻ (Không dấu)' : 'Cardholder Name'}
                      </Label>
                      <Input
                        id="vnpay-card-holder"
                        data-testid="vnpay-card-holder-input"
                        value={vnpayCardHolder}
                        onChange={(e) => setVnpayCardHolder(e.target.value.toUpperCase())}
                        placeholder="NGUYEN VAN A"
                        className="font-mono text-xs h-10 rounded-xl uppercase"
                      />
                    </div>
                    <div className="flex flex-col gap-1">
                      <Label
                        htmlFor="vnpay-issue-date"
                        className="text-xs font-semibold flex items-center gap-1 h-4"
                      >
                        {lang === 'vi' ? 'Ngày phát hành (MM/YY)' : 'Issue Date (MM/YY)'}
                      </Label>
                      <Input
                        id="vnpay-issue-date"
                        data-testid="vnpay-issue-date-input"
                        value={vnpayIssueDate}
                        onChange={(e) => setVnpayIssueDate(formatIssueDateInput(e.target.value))}
                        placeholder="07/15"
                        maxLength={5}
                        className="font-mono text-xs h-10 rounded-xl"
                      />
                    </div>
                  </div>

                  {/* OTP Input */}
                  <div className="flex flex-col gap-1">
                    <div className="flex items-center justify-between h-4">
                      <Label
                        htmlFor="vnpay-otp"
                        className="text-xs font-semibold flex items-center gap-1 h-4"
                      >
                        <KeyRound className="h-3.5 w-3.5 text-[#005BAA]" />
                        {lang === 'vi'
                          ? 'Mã xác thực OTP'
                          : 'OTP Verification Code'}
                      </Label>
                      {vnpayState.isSandbox && (
                        <span className="text-[10px] font-mono text-emerald-700 dark:text-emerald-400">
                          {lang === 'vi' ? 'Mã thử nghiệm: 123456' : 'Test code: 123456'}
                        </span>
                      )}
                    </div>
                    <Input
                      id="vnpay-otp"
                      data-testid="vnpay-otp-input"
                      value={vnpayOtpCode}
                      onChange={(e) =>
                        setVnpayOtpCode(e.target.value.replace(/\D/g, '').slice(0, 8))
                      }
                      placeholder="123456"
                      className="font-mono text-sm tracking-widest h-10 rounded-xl"
                    />
                  </div>
                </div>
              ) : (
                /* VNPAY-QR / VietQR Interactive Scanner View (local simulator only) */
                <div
                  className="p-4 rounded-2xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200 dark:border-slate-800 text-center space-y-3"
                  data-testid="vnpay-qr-scanner-view"
                >
                  <div className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-sky-100 dark:bg-sky-950 text-[#005BAA] dark:text-sky-300 text-[11px] font-semibold">
                    <QrCode className="h-3.5 w-3.5" />
                    <span>{lang === 'vi' ? 'Quét mã VietQR · VNPAY-QR' : 'Scan VietQR · VNPAY-QR'}</span>
                  </div>

                  {/* Real ISO/IEC 18004 QR Code Frame */}
                  <div className="w-44 h-44 mx-auto p-2.5 rounded-2xl bg-white border-2 border-[#005BAA] shadow-md flex flex-col items-center justify-center relative">
                    {(() => {
                      const rawUrl = vnpayGatewayData?.payment_url ?? '';
                      const qrPayload =
                        rawUrl && new TextEncoder().encode(rawUrl).length <= 390
                          ? rawUrl
                          : `vnpay://pay?order=${encodeURIComponent(
                              vnpayGatewayData?.vnp_txn_ref || sessionId,
                            )}&amount=${encodeURIComponent(
                              String(vnpayGatewayData?.vnp_amount || 0),
                            )}`;
                      const qrMatrix = encodeQrMatrix(qrPayload);
                      const quietZone = 2;
                      const viewSize = qrMatrix.length + quietZone * 2;
                      return (
                        <svg
                          data-testid="vnpay-iso-qr-svg"
                          viewBox={`0 0 ${viewSize} ${viewSize}`}
                          shapeRendering="crispEdges"
                          className="w-full h-full text-slate-900"
                          aria-label="VNPAY-QR Code"
                        >
                          <rect x="0" y="0" width={viewSize} height={viewSize} fill="#ffffff" />
                          {qrMatrix.map((row, rIdx) =>
                            row.map((cell, cIdx) =>
                              cell === 1 ? (
                                <rect
                                  key={`${rIdx}-${cIdx}`}
                                  x={cIdx + quietZone}
                                  y={rIdx + quietZone}
                                  width={1}
                                  height={1}
                                  fill="#0f172a"
                                />
                              ) : null,
                            ),
                          )}
                        </svg>
                      );
                    })()}
                    <div className="absolute inset-0 flex items-center justify-center pointer-events-none">
                      <span className="px-1.5 py-0.5 rounded bg-white border border-[#005BAA] text-[9px] font-black shadow-sm">
                        <span className="text-[#ED1C24]">VN</span>
                        <span className="text-[#005BAA]">PAY</span>
                      </span>
                    </div>
                  </div>

                  <p className="text-xs text-slate-600 dark:text-slate-400 max-w-xs mx-auto">
                    {vnpayState.isSandbox
                      ? lang === 'vi'
                        ? 'Đây là cổng thanh toán thử nghiệm — nhấn nút bên dưới để xác nhận thanh toán không trừ tiền thật.'
                        : 'This is a sandbox checkout — click below to confirm the test QR payment with no real charge.'
                      : lang === 'vi'
                        ? 'Mở ứng dụng ngân hàng để quét mã VNPAY-QR, sau đó nhấn xác nhận bên dưới.'
                        : 'Open your banking app to scan the VNPAY-QR code, then click confirm below.'}
                  </p>
                </div>
              )}

              {/* Action Buttons */}
              <div className="pt-1 space-y-2">
                <Button
                  type="button"
                  disabled={submitting}
                  data-testid="vnpay-confirm-pay-btn"
                  onClick={() => void handleConfirmVNPayAuthorize()}
                  className="w-full h-12 rounded-xl bg-gradient-to-r from-[#005BAA] to-[#0072CE] hover:from-[#004A8F] hover:to-[#005BAA] text-white font-semibold text-sm shadow-lg cursor-pointer"
                >
                  {submitting ? (
                    <>
                      <Loader2 className="h-4 w-4 animate-spin mr-2" />
                      {lang === 'vi'
                        ? 'Đang xác thực giao dịch & kích hoạt gói...'
                        : 'Verifying Payment & Activating Plan...'}
                    </>
                  ) : (
                    <>
                      <CheckCircle2 className="h-4 w-4 mr-2" />
                      {vnpayModalTab === 'qr'
                        ? lang === 'vi'
                          ? `Xác nhận thanh toán VNPAY-QR · ${formatVnd(vnpayGatewayData.amount_vnd)}`
                          : `Confirm VNPAY-QR Payment · ${formatVnd(vnpayGatewayData.amount_vnd)}`
                        : lang === 'vi'
                          ? `Xác nhận OTP & Thanh toán ${formatVnd(vnpayGatewayData.amount_vnd)}`
                          : `Verify OTP & Pay ${formatVnd(vnpayGatewayData.amount_vnd)}`}
                    </>
                  )}
                </Button>
                <button
                  type="button"
                  data-testid="vnpay-cancel-btn"
                  disabled={submitting}
                  onClick={() => setVnpayModalOpen(false)}
                  className="w-full text-xs font-medium text-slate-500 hover:text-slate-800 dark:text-slate-400 dark:hover:text-slate-200 py-1 cursor-pointer text-center"
                >
                  {lang === 'vi' ? 'Hủy giao dịch VNPay' : 'Cancel Transaction'}
                </button>
              </div>
            </div>
          </div>,
          document.body,
        )}

      {/* ============================================================
          POST-PAYMENT LOADING & "WELCOME TO PLAN" CELEBRATION OVERLAY
          ============================================================ */}
      {celebrationStage &&
        typeof document !== 'undefined' &&
        createPortal(
          <div
            className="fixed inset-0 z-[120] bg-[#FBFAF6]/[0.92] dark:bg-[#141310]/[0.92] backdrop-blur-md flex items-center justify-center p-4"
            data-testid="checkout-payment-celebration-overlay"
          >
            <div className="relative w-full max-w-md rounded-3xl bg-white dark:bg-slate-900 border border-[#E7E3D9] dark:border-slate-800 shadow-2xl p-7 sm:p-9 text-center space-y-6 overflow-hidden">
              {/* Ambient Radial Celebration Glow */}
              <div
                className={`pointer-events-none absolute -top-24 left-1/2 -translate-x-1/2 w-72 h-72 rounded-full blur-3xl transition-all duration-700 ${
                  celebrationStage === 'welcome'
                    ? 'bg-emerald-400/25 dark:bg-emerald-500/20 scale-110'
                    : 'bg-sky-400/20 dark:bg-sky-500/15 scale-95'
                }`}
              />

              {/* Visual Stage Icon */}
              <div className="relative z-10 flex items-center justify-center pt-1">
                {celebrationStage !== 'welcome' ? (
                  <div className="relative w-20 h-20 flex items-center justify-center">
                    <div className="absolute inset-0 rounded-full border-2 border-dashed border-[#005BAA]/40 dark:border-sky-400/40 animate-orbital-spin" />
                    <div className="absolute inset-2 rounded-full border-2 border-transparent border-t-emerald-500 border-r-[#005BAA] dark:border-t-emerald-400 dark:border-r-sky-400 animate-orbital-reverse" />
                    <div className="w-12 h-12 rounded-2xl bg-[#F4F2EC] dark:bg-slate-800 border border-[#E7E3D9] dark:border-slate-700 flex items-center justify-center shadow-sm">
                      {celebrationStage === 'verifying' ? (
                        <ShieldCheck className="h-6 w-6 text-[#005BAA] dark:text-sky-400 animate-pulse" />
                      ) : (
                        <Sparkles className="h-6 w-6 text-emerald-600 dark:text-emerald-400 animate-pulse" />
                      )}
                    </div>
                  </div>
                ) : (
                  <div className="relative w-20 h-20 flex items-center justify-center">
                    <div className="w-20 h-20 rounded-3xl bg-emerald-500/15 dark:bg-emerald-500/20 border-2 border-emerald-500/40 text-emerald-600 dark:text-emerald-400 flex items-center justify-center shadow-lg ring-8 ring-emerald-500/10 animate-icon-pop">
                      <svg
                        viewBox="0 0 24 24"
                        fill="none"
                        className="w-10 h-10 stroke-current"
                        strokeWidth={2.6}
                        strokeLinecap="round"
                        strokeLinejoin="round"
                      >
                        <path d="M20 6 9 17l-5-5" className="animate-stroke-draw" />
                      </svg>
                    </div>
                  </div>
                )}
              </div>

              {/* Gateway Badge */}
              <div className="relative z-10">
                <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-[#F4F2EC] dark:bg-slate-800 border border-[#E7E3D9] dark:border-slate-700 text-[11px] font-mono font-bold uppercase tracking-wider text-slate-700 dark:text-slate-200">
                  {celebrationGateway === 'promo_waiver' ? (
                    <>
                      <Gift className="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400" />
                      <span>
                        {lang === 'vi' ? 'MÃ ƯU ĐÃI 100% ĐÃ XÁC NHẬN' : 'PROMO WAIVER VERIFIED'}
                      </span>
                    </>
                  ) : (
                    <>
                      <VNPayLogo active />
                      <span>{lang === 'vi' ? 'VNPAY ĐÃ XÁC THỰC' : 'VNPAY VERIFIED'}</span>
                    </>
                  )}
                </span>
              </div>

              {/* Dynamic Headline & Subtitle */}
              <div className="relative z-10 space-y-2">
                <h2
                  className="font-display text-2xl sm:text-3xl font-bold text-slate-900 dark:text-white tracking-tight"
                  data-testid="celebration-stage-title"
                >
                  {celebrationStage === 'verifying'
                    ? lang === 'vi'
                      ? 'Đang xác thực giao dịch bảo mật...'
                      : 'Verifying Secure Transaction...'
                    : celebrationStage === 'provisioning'
                      ? lang === 'vi'
                        ? `Đang kích hoạt ${displayPlanName}...`
                        : `Setting up your ${details.plan_name} plan...`
                      : lang === 'vi'
                        ? `Chào mừng đến với ${displayPlanName}!`
                        : `Welcome to ${details.plan_name}!`}
                </h2>
                <p className="text-xs sm:text-sm text-slate-600 dark:text-slate-400 max-w-sm mx-auto">
                  {celebrationStage === 'verifying'
                    ? lang === 'vi'
                      ? 'Đang xác nhận giao dịch với hệ thống thanh toán.'
                      : 'Confirming your upgrade with our billing system.'
                    : celebrationStage === 'provisioning'
                      ? lang === 'vi'
                        ? 'Mở khóa hạn mức tải bài viết, xuất báo cáo Word/PDF và 15+ thư viện học thuật.'
                        : 'Unlocking higher check limits, Word/PDF exports, and 15+ academic libraries.'
                      : lang === 'vi'
                        ? 'Tài khoản của bạn đã được nâng cấp thành công. Đang mở biên lai điện tử...'
                        : 'Your workspace is now upgraded. Opening your official payment receipt...'}
                </p>
              </div>

              {/* 3-Step Progress Bar & Milestones */}
              <div className="relative z-10 space-y-3 pt-1">
                <div className="h-2 w-full rounded-full bg-[#ECE9E0] dark:bg-slate-800 overflow-hidden">
                  <div
                    className={`h-full rounded-full transition-all duration-500 ease-out ${
                      celebrationStage === 'welcome'
                        ? 'w-full bg-gradient-to-r from-emerald-500 to-teal-500'
                        : celebrationStage === 'provisioning'
                          ? 'w-2/3 bg-gradient-to-r from-[#005BAA] to-emerald-500'
                          : 'w-1/3 bg-gradient-to-r from-[#005BAA] to-sky-500'
                    }`}
                  />
                </div>
                <div className="grid grid-cols-3 gap-2 text-[10px] font-mono">
                  <span className="text-emerald-600 dark:text-emerald-400 font-semibold">
                    1. {lang === 'vi' ? 'Xác thực' : 'Verified'}
                  </span>
                  <span
                    className={
                      celebrationStage === 'provisioning' || celebrationStage === 'welcome'
                        ? 'text-emerald-600 dark:text-emerald-400 font-semibold'
                        : 'text-slate-400'
                    }
                  >
                    2. {lang === 'vi' ? 'Mở hạn mức' : 'Quotas'}
                  </span>
                  <span
                    className={
                      celebrationStage === 'welcome'
                        ? 'text-emerald-600 dark:text-emerald-400 font-semibold'
                        : 'text-slate-400'
                    }
                  >
                    3. {lang === 'vi' ? 'Sẵn sàng!' : 'Ready!'}
                  </span>
                </div>
              </div>
            </div>
          </div>,
          document.body,
        )}
    </div>
  );
}
