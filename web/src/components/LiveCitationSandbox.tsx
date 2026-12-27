import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { ArrowRight, Clock, Loader2 } from 'lucide-react';
import {
  api,
  type ApiError,
  type SandboxAclPaperItem,
  type SandboxInstantVerifyResponse,
} from '@/api/client';
import { useAuth } from '@/contexts/AuthContext';
import { useToast } from '@/contexts/ToastContext';
import { useVerificationProgress } from '@/contexts/VerificationProgressContext';
import { UpgradeModal } from '@/components/UpgradeModal';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { formatUserError, resolveAcademicLang } from '@/lib/academicTaxonomy';
import { ReferenceEditor } from './sandbox/ReferenceEditor';
import { SamplePaperBuilder, type Preset } from './sandbox/SamplePaperBuilder';
import { SandboxHeader, GuestUpgrade, type SandboxMode } from './sandbox/SandboxHeader';
import { SandboxResults } from './sandbox/SandboxResults';
import { DEFAULT_SAMPLE, GUEST_SAMPLE, referenceStats } from './sandbox/references';

interface LiveCitationSandboxProps {
  lang?: 'vi' | 'en';
  defaultMode?: SandboxMode;
}

function extractRetryAfterSeconds(error: unknown): number | null {
  const apiErr = error as (ApiError & { retryAfter?: number }) | null | undefined;
  const msg = error instanceof Error ? error.message : String(error ?? '');
  const is429 =
    apiErr?.status === 429 ||
    /\b429\b|rate limit|too many requests|quá nhiều yêu cầu|giới hạn/i.test(msg);
  if (!is429) return null;
  if (typeof apiErr?.retryAfter === 'number' && apiErr.retryAfter > 0) {
    return Math.min(300, Math.max(1, Math.ceil(apiErr.retryAfter)));
  }
  const secMatch = msg.match(/(?:wait|đợi|retry[- ]after[:\s]*)\s*(\d+)\s*(?:s\b|sec|seconds|giây)?/i);
  if (secMatch) {
    const parsed = Number.parseInt(secMatch[1], 10);
    if (Number.isFinite(parsed) && parsed > 0) {
      return Math.min(300, parsed);
    }
  }
  return 60;
}

function withPreset(it: SandboxAclPaperItem, idx: number, preset: Preset): SandboxAclPaperItem {
  const orig = it.original || {
    title: it.title,
    authors_text: it.authors_text,
    year: it.year,
    venue: it.venue,
    doi: it.doi,
  };
  const base: SandboxAclPaperItem = {
    ...it,
    title: orig.title,
    authors_text: orig.authors_text,
    authors: orig.authors_text
      .split(/[;,]/)
      .map((s) => s.trim())
      .filter(Boolean),
    year: orig.year,
    venue: orig.venue,
    doi: orig.doi,
    cite_in_text: true,
    include_in_references: true,
    in_text_year_override: '',
    mutation_preset: preset,
  };
  const origYr = parseInt(orig.year, 10) || 2020;

  if (preset === 'wrong_year') {
    base.year = String(origYr >= 2023 ? origYr - 4 : origYr + 3);
  } else if (preset === 'wrong_author') {
    base.authors_text = 'Marcus Vance; D. K. Thornton';
    base.authors = ['Marcus Vance', 'D. K. Thornton'];
  } else if (preset === 'hallucinated') {
    const topicWords = orig.title
      .split(/\s+/)
      .filter(Boolean)
      .slice(0, 5)
      .join(' ')
      .replace(/[.,:;!?]+$/, '');
    base.title = `Autonomous Quantum Hyper-Graph Prompting for Zero-Shot ${topicWords || 'Neural Reasoning'}`;
    base.authors_text = 'Jonathan Sterling; Victoria Vance';
    base.authors = ['Jonathan Sterling', 'Victoria Vance'];
    base.year = '2025';
    base.venue = 'International Journal of Synthetic Computational Systems';
    base.doi = `10.9999/unverified.acl.2025.${idx + 101}`;
  } else if (preset === 'year_mismatch_intext') {
    base.in_text_year_override = String(Math.max(1995, origYr - 12));
  } else if (preset === 'uncited_ref') {
    base.cite_in_text = false;
    base.include_in_references = true;
  } else if (preset === 'orphan_intext') {
    base.cite_in_text = true;
    base.include_in_references = false;
  }
  return base;
}

export function LiveCitationSandbox({
  lang: langProp,
  defaultMode = 'raw_paste',
}: LiveCitationSandboxProps) {
  const { i18n } = useTranslation();
  const i18nLang = resolveAcademicLang(i18n.resolvedLanguage || i18n.language);
  const lang: 'vi' | 'en' = langProp ?? i18nLang;
  const isVi = lang === 'vi';
  const { user, refreshUser } = useAuth();
  const isAuthenticated = Boolean(user);
  const { syncSingleCheckFromStatus } = useVerificationProgress();
  const navigate = useNavigate();
  const toast = useToast();

  const [upgradeOpen, setUpgradeOpen] = useState(false);

  const [mode, setMode] = useState<SandboxMode>(isAuthenticated ? defaultMode : 'raw_paste');
  const effectiveMode: SandboxMode = isAuthenticated ? mode : 'raw_paste';

  const [sampleCount, setSampleCount] = useState<number>(12);
  const [style, setStyle] = useState<'apa' | 'ieee'>('apa');
  const [customTitle, setManuscriptTitle] = useState<string>();
  const manuscriptTitle =
    customTitle ??
    (isVi
      ? 'Bài mẫu: Tác động của chuyển đổi số đến năng suất doanh nghiệp vừa và nhỏ'
      : 'Sample Study: Digital Transformation and Performance Across Small Enterprises');
  const [items, setItems] = useState<SandboxAclPaperItem[]>([]);
  const [loadingSample, setLoadingSample] = useState(false);
  const [generatingPdf, setGeneratingPdf] = useState(false);
  const [downloadingPdf, setDownloadingPdf] = useState(false);
  const [verifyingInstant, setVerifyingInstant] = useState(false);
  const verifyingRef = useRef(false);

  const [rawRefsText, setRawRefsText] = useState(isAuthenticated ? DEFAULT_SAMPLE : GUEST_SAMPLE);
  const [claimContext, setClaimContext] = useState('');
  const [checked, setChecked] = useState<{
    result: SandboxInstantVerifyResponse;
    text: string;
    claim: string;
    items: SandboxAclPaperItem[];
    style: string;
  } | null>(null);
  const raw = effectiveMode === 'raw_paste';
  const busy = verifyingInstant || generatingPdf || downloadingPdf || loadingSample;
  const stale =
    checked !== null &&
    (raw
      ? checked.text !== rawRefsText || checked.claim !== claimContext.trim()
      : checked.items !== items || checked.style !== style);
  const inputs = useRef<HTMLDivElement>(null);

  const [rateLimitCountdown, setRateLimitCountdown] = useState<number>(0);
  const [rateLimitBannerVisible, setRateLimitBannerVisible] = useState(false);

  const stats = referenceStats(rawRefsText, isAuthenticated, claimContext);
  const invalid = raw ? !stats.canSubmit : !items.length;

  useEffect(() => {
    if (rateLimitCountdown <= 0) return;
    const timer = window.setInterval(() => {
      setRateLimitCountdown((prev) => (prev <= 1 ? 0 : prev - 1));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [rateLimitCountdown]);

  const handleModeSwitch = (next: SandboxMode) => {
    if (!isAuthenticated || busy || next === mode) return;
    setMode(next);
    setChecked(null);
  };
  const handleRawTextChange = (next: string) => {
    setRawRefsText(next);
    if (!next.trim()) setChecked(null);
  };
  const showRateLimit = (error: unknown) => {
    const retry = extractRetryAfterSeconds(error);
    if (retry === null) return false;
    setRateLimitCountdown(retry);
    setRateLimitBannerVisible(true);
    return true;
  };
  const handleSampleRandomAcl = async () => {
    if (!isAuthenticated) return;

    setLoadingSample(true);

    try {
      const res = await api.sampleSandboxAclPapers(sampleCount, style);
      setChecked(null);
      setItems(res.items || []);
      toast.success(
        isVi
          ? `Đã lấy ngẫu nhiên ${res.items.length} bài báo thật từ thư viện 128.000+ bài báo học thuật.`
          : `Sampled ${res.items.length} real papers from the 128K+ academic paper library.`,
      );
    } catch (e) {
      if (showRateLimit(e)) return;
      toast.error(
        formatUserError(
          e,
          lang,
          isVi
            ? 'Không thể lấy mẫu từ thư viện bài báo học thuật. Vui lòng thử lại.'
            : 'Failed to sample papers from the academic library. Please try again.',
        ),
      );
    } finally {
      setLoadingSample(false);
    }
  };

  const updateItemField = <K extends keyof SandboxAclPaperItem>(
    idx: number,
    field: K,
    value: SandboxAclPaperItem[K],
  ) => {
    setItems((prev) =>
      prev.map((it, i) => {
        if (i !== idx) return it;
        const updated: SandboxAclPaperItem = {
          ...it,
          [field]: value,
          mutation_preset: 'edited',
        };
        if (field === 'authors_text' && typeof value === 'string') {
          updated.authors = value
            .split(/[;,]/)
            .map((s) => s.trim())
            .filter(Boolean);
        }
        return updated;
      }),
    );
  };

  const applyItemPreset = (idx: number, preset: Preset) => {
    setItems((prev) => prev.map((item, i) => (i === idx ? withPreset(item, idx, preset) : item)));
  };

  const handleAddCommonMistakes = () => {
    const scenarios: Preset[] = [
      'clean',
      'wrong_year',
      'wrong_author',
      'hallucinated',
      'year_mismatch_intext',
      'uncited_ref',
      'orphan_intext',
    ];
    setItems((prev) => prev.map((item, idx) => withPreset(item, idx, scenarios[idx] ?? 'clean')));
    toast.success(
      isVi
        ? 'Đã thêm các lỗi trích dẫn thường gặp vào bài mẫu.'
        : 'Added common citation mistakes to the sample paper.',
    );
  };

  const handleGenerateAndVerifyPdf = async () => {
    if (!isAuthenticated || items.length === 0) return;
    if (
      user?.quota &&
      user.quota.monthly_uploads_limit > 0 &&
      user.quota.monthly_uploads_remaining <= 0
    ) {
      setUpgradeOpen(true);
      return;
    }
    setGeneratingPdf(true);
    try {
      const res = await api.generateSandboxPdfManuscript({
        title: manuscriptTitle,
        style,
        items,
        run_verification: true,
      });
      syncSingleCheckFromStatus(
        res.essay_id,
        {
          status: res.status === 'completed' ? 'completed' : 'queued',
          step: 'parsing',
          step_index: 0,
          total_steps: 8,
          message: isVi
            ? 'Đang tạo và kiểm chứng bản thảo PDF mẫu...'
            : 'Building & verifying sample PDF manuscript...',
          citations_found: res.in_text_count ?? 0,
          references_found: res.references_count ?? 0,
          linked: 0,
          sources_queried: {},
          elapsed_seconds: 0,
          finished_at: null,
          error: null,
        },
        res.filename || manuscriptTitle,
      );
      void refreshUser();
      toast.success(
        isVi
          ? `Đã tạo bản thảo PDF mẫu (${res.num_pages} trang · ${res.in_text_count} trích dẫn trong bài · ${res.references_count} mục tham khảo) và bắt đầu kiểm chứng.`
          : `Built ${res.num_pages}-page sample PDF manuscript and started full verification.`,
      );
      navigate(`/verification/processing/${res.essay_id}`);
    } catch (e) {
      setGeneratingPdf(false);
      if (showRateLimit(e)) return;
      const errMsg = e instanceof Error ? e.message : String(e ?? '');
      if (/402|MONTHLY_QUOTA_EXCEEDED/i.test(errMsg)) {
        setUpgradeOpen(true);
        return;
      }
      toast.error(
        formatUserError(
          e,
          lang,
          isVi
            ? 'Không thể tạo tệp PDF mẫu. Vui lòng thử lại.'
            : 'Failed to generate sample PDF manuscript.',
        ),
      );
    }
  };

  const handleDownloadPdfOnly = async () => {
    if (!isAuthenticated || items.length === 0) return;
    setDownloadingPdf(true);
    try {
      await api.downloadSandboxPdfManuscript({
        title: manuscriptTitle,
        style,
        items,
      });
      toast.success(
        isVi
          ? 'Đã tải xuống tệp PDF bài mẫu học thuật (gồm trích dẫn trong bài và danh mục tham khảo).'
          : 'Downloaded sample academic PDF manuscript.',
      );
    } catch (e) {
      if (showRateLimit(e)) return;
      toast.error(
        formatUserError(
          e,
          lang,
          isVi ? 'Không thể tải xuống tệp PDF mẫu.' : 'Failed to download sample PDF manuscript.',
        ),
      );
    } finally {
      setDownloadingPdf(false);
    }
  };

  const handleInstantVerify = async () => {
    if (verifyingRef.current || busy || invalid || rateLimitCountdown > 0) return;
    verifyingRef.current = true;
    setVerifyingInstant(true);
    setRateLimitBannerVisible(false);
    const claim = claimContext.trim();
    const pasted = { references_text: stats.submission, style: 'apa' as const, lang };
    try {
      const result = !isAuthenticated
        ? await api.publicVerifySandbox(pasted)
        : await api.verifySandboxCitationsInstant(
            raw ? { ...pasted, ...(claim ? { claim_context: claim } : {}) } : { style, items, lang },
          );
      setChecked({ result, text: rawRefsText, claim, items, style });
    } catch (e) {
      if (!showRateLimit(e)) {
        toast.error(
          formatUserError(
            e,
            lang,
            isVi
              ? 'Không thể kiểm tra nhanh trích dẫn. Vui lòng thử lại.'
              : 'Quick verification failed. Please try again.',
          ),
        );
      }
    } finally {
      verifyingRef.current = false;
      setVerifyingInstant(false);
    }
  };

  return (
    <div data-testid="live-citation-sandbox" className="space-y-4 sm:space-y-6">
      <SandboxHeader
        isVi={isVi}
        authenticated={isAuthenticated}
        mode={effectiveMode}
        busy={busy}
        onSwitch={handleModeSwitch}
      />
      <div ref={inputs} className="scroll-mt-20">
        {raw ? (
          <ReferenceEditor
            authenticated={isAuthenticated}
            isVi={isVi}
            stats={stats}
            text={rawRefsText}
            onChange={handleRawTextChange}
            claim={claimContext}
            onClaimChange={setClaimContext}
            busy={busy}
            retryIn={rateLimitCountdown}
            onVerify={handleInstantVerify}
          />
        ) : (
          <SamplePaperBuilder
            isVi={isVi}
            count={sampleCount}
            onCount={setSampleCount}
            style={style}
            onStyle={setStyle}
            title={manuscriptTitle}
            onTitle={setManuscriptTitle}
            items={items}
            onUpdate={updateItemField}
            onPreset={applyItemPreset}
            onSample={handleSampleRandomAcl}
            onMistakes={handleAddCommonMistakes}
            onVerify={handleInstantVerify}
            onDownload={handleDownloadPdfOnly}
            onGenerate={handleGenerateAndVerifyPdf}
            sampling={loadingSample}
            downloading={downloadingPdf}
            generating={generatingPdf}
            verifying={verifyingInstant}
            retryIn={rateLimitCountdown}
          />
        )}
      </div>
      {rateLimitBannerVisible && (
        <div
          role="status"
          data-testid="sandbox-rate-limit-banner"
          className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 px-3.5 py-3 rounded-xl border border-amber-300 dark:border-amber-800 bg-amber-50/90 dark:bg-amber-950/50 text-xs text-amber-950 dark:text-amber-100"
        >
          <div className="space-y-0.5 min-w-0">
            <div className="font-semibold flex items-center gap-1.5">
              <Clock className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              <span>
                {rateLimitCountdown > 0
                  ? isVi
                    ? `Đã đạt giới hạn lượt kiểm tra. Thử lại sau ${rateLimitCountdown} giây`
                    : `Check limit reached. Try again in ${rateLimitCountdown}s`
                  : isVi
                    ? 'Đã hết thời gian chờ — bạn có thể kiểm tra lại ngay.'
                    : 'Cooldown finished — you can retry your check now.'}
              </span>
            </div>
            {!isAuthenticated && (
              <p className="text-xs text-amber-800 dark:text-amber-200/90 leading-relaxed">
                {isVi
                  ? 'Wi-Fi trường học / phòng học dùng chung địa chỉ IP chia sẻ hạn mức dùng thử (6 lượt/phút). Đăng nhập để sử dụng hạn mức cá nhân riêng biệt.'
                  : 'Campus Wi-Fi and shared lab networks share the public preview rate limit (6 checks/min per IP). Sign in to get your own personal quota.'}
              </p>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-2 shrink-0">
            {rateLimitCountdown === 0 && (
              <Button
                type="button"
                size="sm"
                variant="outline"
                data-testid="sandbox-rate-limit-retry-btn"
                disabled={invalid || busy}
                onClick={() => void handleInstantVerify()}
                className="h-8 text-xs font-semibold border-amber-400 dark:border-amber-700"
              >
                {isVi ? 'Thử lại ngay' : 'Retry Now'}
              </Button>
            )}
            {!isAuthenticated && (
              <Link
                to="/login?redirect=%2Fsandbox"
                className="inline-flex items-center gap-1 h-8 px-3 rounded-lg bg-[#1C1A15] text-[#FBFAF6] dark:bg-[#FBFAF6] dark:text-[#1C1A15] text-xs font-semibold hover:opacity-90 transition-opacity whitespace-nowrap"
              >
                <span>{isVi ? 'Đăng nhập' : 'Sign in'}</span>
                <ArrowRight className="h-3 w-3" aria-hidden="true" />
              </Link>
            )}
          </div>
        </div>
      )}

      {verifyingInstant ? (
        <Card data-testid="sandbox-verifying-skeleton" role="status" className="p-5 space-y-4">
          <div className="flex items-center gap-2 text-sm font-medium">
            <Loader2 className="size-4 motion-safe:animate-spin shrink-0" aria-hidden />
            {isVi
              ? 'Đang đối chiếu trích dẫn với các thư viện học thuật…'
              : 'Checking citations against academic libraries…'}
          </div>
          <div className="space-y-2 motion-safe:animate-pulse" aria-hidden>
            <div className="rounded-full h-3 bg-muted w-2/3" />
            <div className="rounded-full h-3 bg-muted w-1/2" />
          </div>
        </Card>
      ) : (
        checked && (
          <SandboxResults
            instantResult={checked.result}
            lang={lang}
            isResultStale={stale}
            onEdit={() => {
              inputs.current?.scrollIntoView?.({ block: 'start' });
              inputs.current
                ?.querySelector<HTMLElement>(raw ? 'textarea' : 'input')
                ?.focus({ preventScroll: true });
            }}
          />
        )
      )}
      {!isAuthenticated && <GuestUpgrade isVi={isVi} />}
      <UpgradeModal
        open={upgradeOpen}
        onOpenChange={setUpgradeOpen}
        featureName={isVi ? 'Tạo & Kiểm tra bài mẫu PDF' : 'Sample PDF Verification'}
      />
    </div>
  );
}
