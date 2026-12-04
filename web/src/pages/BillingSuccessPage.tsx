import { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import {
  CheckCircle2,
  Sparkles,
  Upload,
  Settings,
  CreditCard,
  ShieldCheck,
  AlertTriangle,
  ArrowLeft,
  RotateCcw,
  Clock,
  Gift,
} from 'lucide-react';
import {
  api,
  type BillingTransactionItem,
  type CheckoutSessionDetails,
  type SubscriptionSummary,
} from '@/api/client';
import { useAuth } from '@/contexts/AuthContext';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { formatLimit } from '@/lib/quotaDisplay';
import {
  formatLocalizedDateTime,
  formatUserError,
  resolveAcademicLang,
} from '@/lib/academicTaxonomy';
import {
  SCHOLARLY_APIS_LABEL,
  SYMBOLIC_RULES_COUNT,
} from '@/lib/productFacts';
import { Badge } from '@/components/ui/badge';

/* ============================================================
   CITRA — VNPay Billing Success & Receipt Page (v3.0)
   Verifies VNPay ReturnURL callbacks (including Code 24 cancel sync),
   handles plain ?session_id= refreshes safely, & displays unlocked quotas.
   ============================================================ */

type VerificationState =
  | 'verifying'
  | 'verified'
  | 'cancelled'
  | 'pending'
  | 'missing'
  | 'error';

function buildTransactionFromDetails(
  details: CheckoutSessionDetails,
): BillingTransactionItem {
  const idFromInvoice =
    typeof details.invoice_number === 'string' && /^INV-(\d+)$/i.test(details.invoice_number)
      ? Number.parseInt(details.invoice_number.replace(/^INV-/i, ''), 10)
      : 0;
  return {
    id: details.transaction_id ?? idFromInvoice,
    user_id: 0,
    stripe_session_id: details.session_id,
    stripe_payment_intent_id: null,
    plan_tier: details.plan_tier,
    plan_name: details.plan_name.replace(/^CITRA\s+/i, ''),
    billing_cycle: details.billing_cycle,
    subtotal_usd: details.subtotal_usd,
    discount_usd: details.discount_usd,
    promo_code: details.promo_code ?? null,
    amount_usd: details.amount_usd,
    amount_vnd: details.amount_vnd,
    subtotal_vnd: details.subtotal_vnd,
    discount_vnd: details.discount_vnd,
    usd_to_vnd_rate: details.usd_to_vnd_rate,
    currency: details.currency || 'usd',
    status: details.status,
    payment_mode: details.payment_mode,
    payment_method: details.payment_method ?? undefined,
    card_brand: details.card_brand ?? null,
    card_last4: details.card_last4 ?? null,
    vnp_txn_ref: details.vnp_txn_ref ?? details.vnpay?.vnp_txn_ref ?? null,
    vnp_transaction_no: details.vnp_transaction_no ?? null,
    vnp_bank_code: details.vnp_bank_code ?? null,
    vnp_card_type: details.vnp_card_type ?? null,
    vnp_response_code: details.vnp_response_code ?? null,
    created_at: details.created_at ?? null,
    paid_at: details.completed_at ?? details.paid_at ?? null,
  };
}

function formatReceiptPaymentMethod(
  tx: BillingTransactionItem,
  isVNPay: boolean,
  isPromoWaiver: boolean,
  lang: 'vi' | 'en',
): string {
  if (isPromoWaiver) {
    return lang === 'vi' ? 'Miễn phí (Mã ưu đãi 100%)' : 'Promo Waiver (100% Off)';
  }
  if (isVNPay) {
    const rawBank = (
      tx.vnp_bank_code ||
      (tx.card_brand &&
      !['visa', 'mastercard', 'amex', 'jcb', 'vnpay', 'promo_waiver'].includes(
        tx.card_brand.toLowerCase(),
      )
        ? tx.card_brand
        : '')
    ).toUpperCase();
    const cardType = tx.vnp_card_type ? ` (${tx.vnp_card_type.toUpperCase()})` : '';
    return rawBank ? `VNPay · ${rawBank}${cardType}` : 'VNPay';
  }
  // Read-only historical fallback for legacy card / wallet transactions
  const last4 = tx.card_last4 ? ` •••• ${tx.card_last4}` : '';
  const brand = (tx.card_brand || 'CARD').toUpperCase();
  if (tx.payment_method === 'apple_pay') {
    return `APPLE PAY (${brand}${last4})`;
  }
  if (tx.payment_method === 'google_pay') {
    return `GOOGLE PAY (${brand}${last4})`;
  }
  return `${brand}${last4}`;
}

export function BillingSuccessPage() {
  const { i18n } = useTranslation();
  const [searchParams] = useSearchParams();
  const { refreshUser } = useAuth();
  const lang = resolveAcademicLang(i18n.language);

  const sessionId = searchParams.get('session_id') || '';
  const searchKey = searchParams.toString();

  const [loading, setLoading] = useState(true);
  const [verificationState, setVerificationState] =
    useState<VerificationState>('verifying');
  const [errorMessage, setErrorMessage] = useState<string>('');
  const [subscription, setSubscription] = useState<SubscriptionSummary | null>(null);
  const [transaction, setTransaction] = useState<BillingTransactionItem | null>(null);

  // Dynamic <title> synced to current payment verification state & language
  useEffect(() => {
    const titles: Record<VerificationState, { vi: string; en: string }> = {
      verifying: {
        vi: 'CITRA - Đang xác thực thanh toán',
        en: 'CITRA - Verifying Payment',
      },
      verified: {
        vi: 'CITRA - Thanh toán thành công',
        en: 'CITRA - Payment Confirmed',
      },
      cancelled: {
        vi: 'CITRA - Giao dịch đã hủy',
        en: 'CITRA - Payment Cancelled',
      },
      pending: {
        vi: 'CITRA - Chờ hoàn tất thanh toán',
        en: 'CITRA - Payment Pending',
      },
      missing: {
        vi: 'CITRA - Không tìm thấy phiên thanh toán',
        en: 'CITRA - Missing Checkout Session',
      },
      error: {
        vi: 'CITRA - Xác thực thanh toán không thành công',
        en: 'CITRA - Payment Verification Failed',
      },
    };
    document.title = titles[verificationState][lang];
  }, [verificationState, lang]);

  useEffect(() => {
    let active = true;

    async function hydrateFromSessionDetails(details: CheckoutSessionDetails): Promise<boolean> {
      const normalizedStatus = (details.status || '').toLowerCase();
      if (normalizedStatus === 'canceled' || normalizedStatus === 'cancelled' || details.vnp_response_code === '24') {
        if (active) setVerificationState('cancelled');
        return true;
      }
      if (normalizedStatus === 'failed') {
        const failErr = details.vnp_response_code
          ? new Error(`[VNPay Code ${details.vnp_response_code}] Payment failed`)
          : new Error('Payment failed');
        if (active) {
          setErrorMessage(
            formatUserError(
              failErr,
              lang,
              lang === 'vi'
                ? 'Giao dịch thanh toán không thành công. Vui lòng thử thanh toán lại.'
                : 'Your payment did not succeed. Please try checkout again.',
            ),
          );
          setVerificationState('error');
        }
        return true;
      }
      if (normalizedStatus === 'pending' || normalizedStatus === 'open') {
        if (active) setVerificationState('pending');
        return true;
      }
      if (normalizedStatus === 'succeeded') {
        let resolvedTx: BillingTransactionItem | null = buildTransactionFromDetails(details);
        let resolvedSub: SubscriptionSummary | null = null;
        try {
          const verified = await api.verifyCheckoutSession({ session_id: sessionId });
          if (verified?.transaction) resolvedTx = verified.transaction;
          if (verified?.subscription) resolvedSub = verified.subscription;
        } catch {
          try {
            const subRes = await api.getMySubscription();
            resolvedSub = subRes?.subscription ?? null;
            const matched = subRes?.transactions?.find(
              (txItem) => txItem.stripe_session_id === sessionId,
            );
            if (matched) resolvedTx = matched;
          } catch {
            // Keep transaction constructed from checkout-session details
          }
        }
        if (active) {
          setTransaction(resolvedTx);
          setSubscription(resolvedSub);
          setVerificationState('verified');
        }
        await refreshUser();
        return true;
      }
      return false;
    }

    async function finalize() {
      try {
        // Collect any vnp_* parameters if redirected from VNPay ReturnURL
        const vnpParams: Record<string, string> = {};
        searchParams.forEach((value, key) => {
          if (key.startsWith('vnp_')) {
            vnpParams[key] = value;
          }
        });

        const hasSignedVNPayReturn = Boolean(
          vnpParams.vnp_SecureHash && vnpParams.vnp_TxnRef,
        );
        const isExplicitCancel24 = vnpParams.vnp_ResponseCode === '24';

        // 1. Signed VNPay ReturnURL callback — ALWAYS call backend verifyVNPayReturn
        //    (including Code 24 cancellations!) so backend marks DB status="canceled"
        //    idempotently even when VNPay IPN is delayed or unreachable.
        if (hasSignedVNPayReturn) {
          try {
            const vnpRes = await api.verifyVNPayReturn({
              vnp_params: vnpParams,
              session_id: sessionId || null,
            });
            if (isExplicitCancel24 || vnpRes.vnp_response_code === '24') {
              if (active) {
                setVerificationState('cancelled');
              }
              return;
            }
            if (!vnpRes.is_success || vnpRes.status !== 'succeeded') {
              const codePrefix = vnpRes.vnp_response_code
                ? `[VNPay Code ${vnpRes.vnp_response_code}] `
                : '';
              throw new Error(
                `${codePrefix}${
                  (lang === 'vi' ? vnpRes.message_vi : vnpRes.message_en) ||
                  vnpRes.message ||
                  (lang === 'vi'
                    ? 'Giao dịch VNPay không thành công hoặc chữ ký không hợp lệ.'
                    : 'VNPay transaction did not succeed or signature verification failed.')
                }`,
              );
            }
            if (active) {
              setSubscription(vnpRes.subscription ?? null);
              setTransaction(vnpRes.transaction ?? null);
              setVerificationState('verified');
            }
            await refreshUser();
            return;
          } catch (vnpErr) {
            if (isExplicitCancel24) {
              if (active) {
                setVerificationState('cancelled');
              }
              return;
            }
            throw vnpErr;
          }
        }

        // 2. Unsigned explicit cancellation query params (e.g. ?canceled=1 or unsigned Code 24)
        if (isExplicitCancel24 || searchParams.get('canceled') === '1') {
          if (active) {
            setVerificationState('cancelled');
          }
          return;
        }

        // 3. Plain ?session_id=... refresh or bookmark without vnp_* params
        if (sessionId) {
          // For VNPay pending/sandbox/live sessions, inspect GET /checkout-session/{id} first
          // so Paid / Cancelled / Failed / Pending states render accurately and NEVER trigger
          // a misleading "Simulated demo checkout is disabled in production" 403 error.
          if (sessionId.startsWith('cs_vnp_pending_')) {
            const details = await api.getCheckoutSessionDetails(sessionId);
            const handled = await hydrateFromSessionDetails(details);
            if (handled) return;
          }

          try {
            const res = await api.verifyCheckoutSession({ session_id: sessionId });
            if (res.status !== 'succeeded') {
              throw new Error(
                res.message ||
                  (lang === 'vi'
                    ? 'Phiên thanh toán chưa hoàn tất xác thực.'
                    : 'Checkout session has not been verified as paid.'),
              );
            }
            if (active) {
              setSubscription(res.subscription);
              setTransaction(res.transaction);
              setVerificationState('verified');
            }
            await refreshUser();
          } catch (verifyErr) {
            // If verify-session failed with a prod guard / unpaid status, try checkout-session details
            const errStatus =
              verifyErr && typeof verifyErr === 'object' && 'status' in verifyErr
                ? Number((verifyErr as { status?: unknown }).status)
                : 0;
            if (errStatus === 403 || errStatus === 400) {
              try {
                const details = await api.getCheckoutSessionDetails(sessionId);
                const handled = await hydrateFromSessionDetails(details);
                if (handled) return;
              } catch {
                // Fall through to original verification error
              }
            }
            throw verifyErr;
          }
        } else {
          if (active) {
            setVerificationState('missing');
          }
        }
      } catch (err) {
        if (active) {
          setErrorMessage(
            formatUserError(
              err,
              lang,
              lang === 'vi'
                ? 'Không thể xác thực phiên thanh toán. Vui lòng thử lại từ trang Bảng giá.'
                : 'Unable to verify payment session. Please try again from Pricing.',
            ),
          );
          setVerificationState('error');
        }
      } finally {
        if (active) setLoading(false);
      }
    }
    void finalize();
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sessionId, searchKey]);

  const retryCheckoutUrl = sessionId
    ? `/billing/checkout?session_id=${encodeURIComponent(sessionId)}`
    : null;

  if (loading) {
    return (
      <div className="min-h-[65vh] flex flex-col items-center justify-center gap-4 px-4 text-center">
        <div className="relative w-16 h-16 flex items-center justify-center">
          <div className="absolute inset-0 rounded-full border-2 border-dashed border-indigo-500/40 dark:border-sky-400/40 animate-orbital-spin" />
          <div className="absolute inset-1.5 rounded-full border-2 border-transparent border-t-emerald-500 border-r-[#005BAA] animate-orbital-reverse" />
          <Sparkles className="h-6 w-6 text-emerald-600 dark:text-emerald-400 animate-pulse" />
        </div>
        <div className="space-y-1">
          <p className="text-sm font-display font-bold text-slate-900 dark:text-white">
            {lang === 'vi'
              ? 'Đang hoàn tất nâng cấp gói cước...'
              : 'Finalizing your plan upgrade...'}
          </p>
          <p className="text-xs font-mono text-slate-500 dark:text-slate-400">
            {lang === 'vi'
              ? 'Đang xác nhận giao dịch VNPay và mở khóa hạn mức...'
              : 'Confirming your VNPay transaction and unlocking quotas...'}
          </p>
        </div>
      </div>
    );
  }

  if (verificationState === 'pending') {
    return (
      <div
        className="max-w-xl mx-auto py-8 sm:py-12 px-4"
        data-testid="billing-verification-pending"
      >
        <Card className="rounded-3xl border border-sky-200 dark:border-sky-800/80 bg-white dark:bg-slate-900 p-6 sm:p-9 shadow-xl text-center space-y-5">
          <div className="w-16 h-16 rounded-2xl bg-sky-500/15 border border-sky-500/30 text-[#005BAA] dark:text-sky-400 flex items-center justify-center mx-auto">
            <Clock className="h-8 w-8" />
          </div>
          <div className="space-y-2">
            <h1 className="font-display text-xl sm:text-2xl font-bold text-slate-900 dark:text-white">
              {lang === 'vi' ? 'Giao dịch đang chờ thanh toán' : 'Payment awaiting completion'}
            </h1>
            <p className="text-sm text-slate-600 dark:text-slate-400 leading-relaxed">
              {lang === 'vi'
                ? 'Phiên thanh toán VNPay này chưa được hoàn tất. Bạn có thể tiếp tục quay lại cổng VNPay để hoàn thành đơn hàng hoặc chọn lại gói trên trang Bảng giá.'
                : 'This VNPay checkout session has not been paid yet. You can continue to VNPay Checkout to finish your upgrade or return to Pricing.'}
            </p>
          </div>
          <div className="flex flex-col sm:flex-row items-center justify-center gap-3 pt-1">
            {retryCheckoutUrl && (
              <Button
                asChild
                data-testid="billing-continue-checkout-btn"
                className="w-full sm:w-auto rounded-xl bg-gradient-to-r from-[#005BAA] to-[#0072CE] hover:from-[#004A8F] hover:to-[#005BAA] text-white h-10 px-5 font-semibold"
              >
                <Link to={retryCheckoutUrl}>
                  <RotateCcw className="h-4 w-4 mr-2" />
                  {lang === 'vi' ? 'Tiếp tục thanh toán VNPay' : 'Continue to VNPay Checkout'}
                </Link>
              </Button>
            )}
            <Button asChild variant="outline" className="w-full sm:w-auto rounded-xl h-10 px-5">
              <Link to="/pricing">
                <ArrowLeft className="h-4 w-4 mr-2" />
                {lang === 'vi' ? 'Quay lại Bảng giá' : 'Back to Pricing'}
              </Link>
            </Button>
          </div>
        </Card>
      </div>
    );
  }

  if (verificationState === 'cancelled') {
    return (
      <div
        className="max-w-xl mx-auto py-8 sm:py-12 px-4"
        data-testid="billing-verification-cancelled"
      >
        <Card className="rounded-3xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-6 sm:p-9 shadow-xl text-center space-y-5">
          <div className="w-16 h-16 rounded-2xl bg-amber-500/15 border border-amber-500/30 text-amber-600 dark:text-amber-400 flex items-center justify-center mx-auto">
            <AlertTriangle className="h-8 w-8" />
          </div>
          <div className="space-y-2">
            <h1 className="font-display text-xl sm:text-2xl font-bold text-slate-900 dark:text-white">
              {lang === 'vi' ? 'Giao dịch đã được hủy' : 'Payment cancelled'}
            </h1>
            <p className="text-sm text-slate-600 dark:text-slate-400 leading-relaxed">
              {lang === 'vi'
                ? 'Bạn đã hủy giao dịch thanh toán VNPay. Tài khoản của bạn chưa bị trừ phí — bạn có thể thử thanh toán lại hoặc quay về Bảng giá bất cứ lúc nào.'
                : 'You cancelled the VNPay transaction. No charge was made — you can retry payment or return to Pricing whenever you are ready.'}
            </p>
          </div>
          <div className="flex flex-col sm:flex-row items-center justify-center gap-3 pt-1 flex-wrap">
            {retryCheckoutUrl && (
              <Button
                asChild
                data-testid="billing-retry-checkout-btn"
                className="w-full sm:w-auto rounded-xl bg-gradient-to-r from-[#005BAA] to-[#0072CE] hover:from-[#004A8F] hover:to-[#005BAA] text-white h-10 px-5 font-semibold"
              >
                <Link to={retryCheckoutUrl}>
                  <RotateCcw className="h-4 w-4 mr-2" />
                  {lang === 'vi' ? 'Thử thanh toán lại' : 'Try Again'}
                </Link>
              </Button>
            )}
            <Button
              asChild
              variant={retryCheckoutUrl ? 'outline' : 'default'}
              className={
                retryCheckoutUrl
                  ? 'w-full sm:w-auto rounded-xl h-10 px-5'
                  : 'w-full sm:w-auto rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white h-10 px-5 font-semibold'
              }
            >
              <Link to="/pricing">
                <ArrowLeft className="h-4 w-4 mr-2" />
                {lang === 'vi' ? 'Quay lại Bảng giá' : 'Back to Pricing'}
              </Link>
            </Button>
            <Button asChild variant="outline" className="w-full sm:w-auto rounded-xl h-10 px-5">
              <Link to="/settings?tab=billing">
                <Settings className="h-4 w-4 mr-2" />
                {lang === 'vi' ? 'Xem gói hiện tại' : 'Subscription Settings'}
              </Link>
            </Button>
          </div>
        </Card>
      </div>
    );
  }

  if (verificationState === 'missing' || verificationState === 'error') {
    const isMissing = verificationState === 'missing';
    return (
      <div
        className="max-w-xl mx-auto py-8 sm:py-12 px-4"
        data-testid={isMissing ? 'billing-verification-missing' : 'billing-verification-error'}
      >
        <Card className="rounded-3xl border border-amber-300/80 dark:border-amber-800/70 bg-white dark:bg-slate-900 p-6 sm:p-9 shadow-xl text-center space-y-5">
          <div className="w-16 h-16 rounded-2xl bg-amber-500/15 border border-amber-500/30 text-amber-600 dark:text-amber-400 flex items-center justify-center mx-auto">
            <AlertTriangle className="h-8 w-8" />
          </div>
          <div className="space-y-2">
            <h1 className="font-display text-xl sm:text-2xl font-bold text-slate-900 dark:text-white">
              {isMissing
                ? lang === 'vi'
                  ? 'Không tìm thấy phiên thanh toán cần xác nhận'
                  : 'No Active Checkout Session to Verify'
                : lang === 'vi'
                  ? 'Xác thực thanh toán không thành công'
                  : 'Payment Verification Failed'}
            </h1>
            <p className="text-sm text-slate-600 dark:text-slate-400 leading-relaxed">
              {isMissing
                ? lang === 'vi'
                  ? 'Trang biên lai này chỉ hiển thị sau khi hoàn tất thanh toán qua cổng VNPay. Bạn có thể chọn gói nâng cấp tại Bảng giá hoặc xem lịch sử hóa đơn trong Cài đặt.'
                  : 'This receipt page requires a valid VNPay checkout session. Choose a plan on the Pricing page or view existing invoices in Settings.'
                : errorMessage}
            </p>
          </div>
          <div className="flex flex-col sm:flex-row items-center justify-center gap-3 pt-1 flex-wrap">
            {!isMissing && retryCheckoutUrl && (
              <Button
                asChild
                data-testid="billing-retry-checkout-btn"
                className="w-full sm:w-auto rounded-xl bg-gradient-to-r from-[#005BAA] to-[#0072CE] hover:from-[#004A8F] hover:to-[#005BAA] text-white h-10 px-5 font-semibold"
              >
                <Link to={retryCheckoutUrl}>
                  <RotateCcw className="h-4 w-4 mr-2" />
                  {lang === 'vi' ? 'Thử thanh toán lại' : 'Try Again'}
                </Link>
              </Button>
            )}
            <Button
              asChild
              variant={!isMissing && retryCheckoutUrl ? 'outline' : 'default'}
              className={
                !isMissing && retryCheckoutUrl
                  ? 'w-full sm:w-auto rounded-xl h-10 px-5'
                  : 'w-full sm:w-auto rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white h-10 px-5 font-semibold'
              }
            >
              <Link to="/pricing">
                <ArrowLeft className="h-4 w-4 mr-2" />
                {lang === 'vi' ? 'Quay lại Bảng giá' : 'Back to Pricing'}
              </Link>
            </Button>
            <Button asChild variant="outline" className="w-full sm:w-auto rounded-xl h-10 px-5">
              <Link to="/settings?tab=billing">
                <Settings className="h-4 w-4 mr-2" />
                {lang === 'vi' ? 'Xem gói hiện tại' : 'Subscription Settings'}
              </Link>
            </Button>
          </div>
        </Card>
      </div>
    );
  }

  const tier = subscription?.plan_tier || transaction?.plan_tier || 'pro';
  const quota = subscription?.quota;
  const isPromoWaiver =
    transaction?.payment_method === 'promo_waiver' ||
    transaction?.payment_mode === 'promo_waiver' ||
    transaction?.card_brand === 'promo_waiver';
  const isVNPay =
    !isPromoWaiver &&
    (transaction?.payment_method === 'vnpay' ||
      transaction?.payment_mode?.startsWith('vnpay') ||
      Boolean(transaction?.vnp_txn_ref));
  const isVNPaySandbox =
    isVNPay && Boolean(transaction?.payment_mode?.toLowerCase().includes('sandbox'));
  const paidDateStr = formatLocalizedDateTime(
    transaction?.paid_at || transaction?.created_at || null,
    lang,
  );
  const invoiceCode = transaction
    ? transaction.vnp_txn_ref ||
      (transaction.id > 0 ? `INV-${String(transaction.id).padStart(4, '0')}` : '')
    : '';
  const amountVnd =
    transaction?.amount_vnd ??
    Math.round((transaction?.amount_usd ?? 0) * (transaction?.usd_to_vnd_rate ?? 25000));
  const formatVndStr = (v: number) =>
    `${Math.round(v).toString().replace(/\B(?=(\d{3})+(?!\d))/g, '.')} ₫`;

  return (
    <div className="max-w-2xl mx-auto py-6 sm:py-8 space-y-6 animate-hero-reveal" data-testid="billing-success-page">
      <Card className="relative overflow-hidden rounded-3xl border-2 border-emerald-500/40 bg-white dark:bg-slate-900 p-6 sm:p-10 shadow-2xl text-center space-y-6">
        {/* Ambient Celebration Glow */}
        <div className="pointer-events-none absolute -top-28 left-1/2 -translate-x-1/2 w-96 h-64 rounded-full bg-gradient-to-b from-emerald-400/20 via-sky-400/10 to-transparent blur-3xl" />

        {/* Animated Stroke-Draw Checkmark Badge */}
        <div className="relative z-10 flex items-center justify-center pt-1">
          <div className="w-20 h-20 rounded-3xl bg-emerald-500/15 dark:bg-emerald-500/20 border-2 border-emerald-500/40 text-emerald-600 dark:text-emerald-400 flex items-center justify-center mx-auto ring-8 ring-emerald-500/10 shadow-lg animate-icon-pop">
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

        <div className="relative z-10 space-y-2.5">
          <div className="inline-flex items-center gap-1.5 px-3.5 py-1 rounded-full bg-emerald-50 dark:bg-emerald-950/80 border border-emerald-200 dark:border-emerald-800 text-xs font-mono font-bold text-emerald-700 dark:text-emerald-300 shadow-sm">
            {isPromoWaiver ? (
              <Gift className="h-3.5 w-3.5" />
            ) : (
              <Sparkles className="h-3.5 w-3.5" />
            )}
            {isPromoWaiver
              ? lang === 'vi'
                ? 'KÍCH HOẠT THÀNH CÔNG · MÃ ƯU ĐÃI 100%'
                : 'ACTIVATED · PROMO WAIVER'
              : isVNPay
                ? lang === 'vi'
                  ? 'THANH TOÁN THÀNH CÔNG · ĐÃ XÁC NHẬN QUA VNPAY'
                  : 'PAYMENT CONFIRMED · VNPAY'
                : lang === 'vi'
                  ? 'THANH TOÁN THÀNH CÔNG · ĐÃ XÁC NHẬN'
                  : 'PAYMENT CONFIRMED'}
          </div>
          <h1 className="font-display text-2xl sm:text-4xl font-bold text-slate-900 dark:text-white tracking-tight">
            {lang === 'vi'
              ? `Chào mừng bạn đến với CITRA ${tier.toUpperCase()}!`
              : `Welcome to CITRA ${tier.toUpperCase()}!`}
          </h1>
          <p className="text-sm text-slate-600 dark:text-slate-400 max-w-lg mx-auto">
            {lang === 'vi'
              ? 'Tài khoản của bạn đã được nâng cấp ngay lập tức. Toàn bộ hạn mức tải tài liệu, xuất báo cáo PDF/DOCX và các chuyên trang phân tích sâu đã sẵn sàng.'
              : 'Your account has been upgraded immediately. All elevated upload quotas, PDF/DOCX exports, and deep verification tabs are now unlocked.'}
          </p>

          {/* Celebratory Unlocked Feature Pills */}
          <div className="flex items-center justify-center gap-2 flex-wrap pt-1">
            <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-[#F4F2EC] dark:bg-slate-800 border border-[#E7E3D9] dark:border-slate-700 text-[11px] font-mono font-semibold text-slate-700 dark:text-slate-200">
              <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600 dark:text-emerald-400" />
              {lang === 'vi' ? 'Xuất PDF & DOCX' : 'PDF & DOCX Export'}
            </span>
            <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-[#F4F2EC] dark:bg-slate-800 border border-[#E7E3D9] dark:border-slate-700 text-[11px] font-mono font-semibold text-slate-700 dark:text-slate-200">
              <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600 dark:text-emerald-400" />
              {lang === 'vi'
                ? `${SCHOLARLY_APIS_LABEL} Thư viện học thuật`
                : `${SCHOLARLY_APIS_LABEL} Academic Libraries`}
            </span>
            <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-[#F4F2EC] dark:bg-slate-800 border border-[#E7E3D9] dark:border-slate-700 text-[11px] font-mono font-semibold text-slate-700 dark:text-slate-200">
              <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600 dark:text-emerald-400" />
              {lang === 'vi'
                ? `${SYMBOLIC_RULES_COUNT}+ Tiêu chí đối chiếu`
                : `${SYMBOLIC_RULES_COUNT}+ Verification Criteria`}
            </span>
          </div>
        </div>

        {/* Receipt Summary Box */}
        {transaction && (
          <div
            className="rounded-2xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200/80 dark:border-slate-800 p-4 text-left space-y-2.5 text-xs"
            data-testid="billing-receipt-box"
          >
            <div className="flex items-center justify-between gap-2 flex-wrap font-mono text-slate-500 pb-2 border-b border-slate-200 dark:border-slate-700">
              <span>
                {isPromoWaiver
                  ? lang === 'vi'
                    ? 'BIÊN LAI KÍCH HOẠT GÓI ƯU ĐÃI'
                    : 'PROMO WAIVER RECEIPT'
                  : isVNPay
                    ? lang === 'vi'
                      ? 'BIÊN LAI THANH TOÁN VNPAY'
                      : 'VNPAY PAYMENT RECEIPT'
                    : lang === 'vi'
                      ? 'BIÊN LAI THANH TOÁN'
                      : 'PAYMENT RECEIPT'}
              </span>
              <div className="flex items-center gap-1.5">
                {isVNPaySandbox && (
                  <Badge
                    variant="outline"
                    data-testid="receipt-vnpay-sandbox-badge"
                    className="bg-amber-50 text-amber-800 border-amber-300 dark:bg-amber-950/60 dark:text-amber-300 dark:border-amber-700 text-[10px] font-bold uppercase"
                  >
                    SANDBOX
                  </Badge>
                )}
                <Badge
                  variant="outline"
                  className="bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-950/60 dark:text-emerald-300 dark:border-emerald-800 text-[10px] font-bold"
                >
                  {lang === 'vi' ? 'ĐÃ THANH TOÁN' : 'PAID'}
                </Badge>
              </div>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-slate-500">{lang === 'vi' ? 'Gói đăng ký:' : 'Plan:'}</span>
              <span className="font-semibold text-slate-900 dark:text-white">
                CITRA {transaction.plan_name} (
                {transaction.billing_cycle === 'annual'
                  ? lang === 'vi'
                    ? 'Theo năm'
                    : 'Annual'
                  : transaction.billing_cycle === 'monthly'
                    ? lang === 'vi'
                      ? 'Theo tháng'
                      : 'Monthly'
                    : transaction.billing_cycle}
                )
              </span>
            </div>
            {transaction.promo_code && (transaction.discount_usd ?? 0) > 0 && (
              <div className="flex items-center justify-between text-emerald-600 dark:text-emerald-400">
                <span>{lang === 'vi' ? 'Mã giảm giá:' : 'Promo code:'}</span>
                <span className="font-mono font-semibold">
                  {transaction.promo_code} (-${(transaction.discount_usd ?? 0).toFixed(2)} USD)
                </span>
              </div>
            )}
            <div className="flex items-center justify-between">
              <span className="text-slate-500">{lang === 'vi' ? 'Số tiền đã thanh toán:' : 'Amount paid:'}</span>
              <span
                className="font-mono font-bold text-slate-900 dark:text-white"
                data-testid="receipt-amount-paid"
              >
                {isVNPay
                  ? lang === 'vi'
                    ? `${formatVndStr(amountVnd)} (~$${transaction.amount_usd.toFixed(2)})`
                    : `${formatVndStr(amountVnd)} ($${transaction.amount_usd.toFixed(2)} USD)`
                  : isPromoWaiver
                    ? lang === 'vi'
                      ? '0 ₫ ($0.00)'
                      : '$0.00 USD (0 ₫)'
                    : `$${transaction.amount_usd.toFixed(2)} USD`}
              </span>
            </div>
            <div className="flex items-center justify-between gap-2">
              <span className="text-slate-500">{lang === 'vi' ? 'Phương thức:' : 'Payment method:'}</span>
              <span
                className={`font-mono text-slate-700 dark:text-slate-300 flex items-center gap-1 ${
                  isPromoWaiver ? '' : 'uppercase'
                }`}
                data-testid="receipt-payment-method"
              >
                {isPromoWaiver ? (
                  <Gift className="h-3.5 w-3.5 text-emerald-500 shrink-0" />
                ) : (
                  <CreditCard className="h-3.5 w-3.5 text-[#005BAA] dark:text-sky-400 shrink-0" />
                )}
                {formatReceiptPaymentMethod(transaction, isVNPay, isPromoWaiver, lang)}
              </span>
            </div>
            {paidDateStr && paidDateStr !== '—' && (
              <div className="flex items-center justify-between">
                <span className="text-slate-500">
                  {lang === 'vi' ? 'Thời gian thanh toán:' : 'Payment date:'}
                </span>
                <span
                  className="font-mono text-slate-700 dark:text-slate-300"
                  data-testid="receipt-paid-date"
                >
                  {paidDateStr}
                </span>
              </div>
            )}
            {isVNPay && transaction.vnp_txn_ref ? (
              <div className="flex items-center justify-between text-[11px] font-mono text-slate-500 pt-1 border-t border-slate-200/70 dark:border-slate-700/70">
                <span>{lang === 'vi' ? 'Mã tham chiếu giao dịch:' : 'Transaction reference:'}</span>
                <span data-testid="receipt-vnp-txn-ref">
                  {transaction.vnp_txn_ref}
                  {transaction.vnp_transaction_no
                    ? ` · #${transaction.vnp_transaction_no}`
                    : ''}
                </span>
              </div>
            ) : (
              invoiceCode && (
                <div className="flex items-center justify-between text-[11px] font-mono text-slate-500 pt-1 border-t border-slate-200/70 dark:border-slate-700/70">
                  <span>{lang === 'vi' ? 'Mã hóa đơn:' : 'Invoice ID:'}</span>
                  <span data-testid="receipt-invoice-id">{invoiceCode}</span>
                </div>
              )
            )}
          </div>
        )}

        {/* Unlocked Quotas Grid */}
        {quota && (
          <div className="grid grid-cols-3 gap-3 text-center">
            <div className="p-3 rounded-xl bg-indigo-50/60 dark:bg-indigo-950/30 border border-indigo-200/60 dark:border-indigo-800/60">
              <p className="font-display text-xl font-bold text-indigo-700 dark:text-indigo-300">
                {formatLimit(quota.monthly_uploads_limit, lang === 'vi' ? 'vi' : 'en')}
              </p>
              <p className="text-[11px] text-slate-500">
                {lang === 'vi' ? 'Tài liệu / tháng' : 'Uploads / month'}
              </p>
            </div>
            <div className="p-3 rounded-xl bg-indigo-50/60 dark:bg-indigo-950/30 border border-indigo-200/60 dark:border-indigo-800/60">
              <p className="font-display text-xl font-bold text-indigo-700 dark:text-indigo-300">
                {formatLimit(quota.max_pages_per_pdf, lang === 'vi' ? 'vi' : 'en')}
              </p>
              <p className="text-[11px] text-slate-500">
                {lang === 'vi' ? 'Trang tối đa / PDF' : 'Max pages / PDF'}
              </p>
            </div>
            <div className="p-3 rounded-xl bg-indigo-50/60 dark:bg-indigo-950/30 border border-indigo-200/60 dark:border-indigo-800/60">
              <p className="font-display text-xl font-bold text-indigo-700 dark:text-indigo-300">
                {quota.max_file_size_mb} MB
              </p>
              <p className="text-[11px] text-slate-500">
                {lang === 'vi' ? 'Dung lượng file' : 'Max file size'}
              </p>
            </div>
          </div>
        )}

        <div className="flex flex-col sm:flex-row items-center justify-center gap-3 pt-2">
          <Button
            asChild
            data-testid="success-go-upload-btn"
            className="w-full sm:w-auto rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white h-11 px-6 font-semibold"
          >
            <Link to="/upload">
              <Upload className="h-4 w-4 mr-2" />
              {lang === 'vi' ? 'Tải bài lên kiểm tra ngay' : 'Upload Your Paper Now'}
            </Link>
          </Button>
          <Button
            asChild
            variant="outline"
            className="w-full sm:w-auto rounded-xl h-11 px-5"
          >
            <Link to="/settings?tab=billing">
              <Settings className="h-4 w-4 mr-2" />
              {lang === 'vi' ? 'Quản lý gói cước & Hóa đơn' : 'Manage Subscription'}
            </Link>
          </Button>
        </div>

        <p className="text-[11px] text-slate-400 flex items-center justify-center gap-1.5">
          <ShieldCheck className="h-3.5 w-3.5 text-emerald-500" />
          {lang === 'vi'
            ? 'Hóa đơn điện tử đã được lưu trong mục Cài đặt > Gói cước & Thanh toán.'
            : 'Your invoice has been saved under Settings > Subscription & Billing.'}
        </p>
      </Card>
    </div>
  );
}
