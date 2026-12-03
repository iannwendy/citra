import { Fragment, useEffect, useMemo, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import i18nInstance from '@/i18n';
import {
  ShieldCheck,
  AlertTriangle,
  CheckCircle2,
  XCircle,
  HelpCircle,
  Globe,
  Copy,
  Check,
  ChevronDown,
  ChevronUp,
  FileText,
  ExternalLink,
  Lock,
  Sparkles,
  Scale,
  Printer,
  Sun,
  Moon,
  Search,
  Clock,
  UserCheck,
  ChevronsUpDown,
  Filter,
  X,
} from 'lucide-react';
import {
  api,
  type SharedEssayReport,
  type SharedVerdictItem,
  type Verdict,
} from '@/api/client';
import { FileFormatIcon } from '@/components/FileFormatIcon';
import { DecisionSupportBanner } from '@/components/DecisionSupportBanner';
import { useToast } from '@/contexts/ToastContext';
import { useTheme } from '@/contexts/ThemeContext';
import { copyTextToClipboard } from '@/lib/clipboard';
import { matchesVietnameseSearch } from '@/lib/reportSelectors';
import { toSafeDoiHref, toSafeExternalHref } from '@/lib/utils';
import { encodeQrMatrix } from '@/lib/qrCode';
import {
  extractObservedWebMeta,
  getCitationMarkerLabel,
  getRuleDisplayName,
  getSourceDisplayName,
  getVerdictExplanation,
  isLegalStatuteVerdict,
} from '@/lib/verdictExplanation';
import {
  normalizeVerdictKey,
  getVerdictDisplay,
  getCisBand,
  formatCisScore,
  formatCitationStyleLabel,
  formatLocalizedDateTime,
  formatUserError,
  getScannedPdfNotice,
  resolveAcademicLang,
  sanitizeReasoningForDisplay,
} from '@/lib/academicTaxonomy';

type ExtendedSharedVerdict = SharedVerdictItem & {
  is_overridden?: boolean;
  overridden_at?: string | null;
  retracted?: boolean;
};

type ExtendedSharedReport = Omit<SharedEssayReport, 'verdicts'> & {
  last_updated_at?: string | null;
  has_instructor_overrides?: boolean;
  verdicts: ExtendedSharedVerdict[];
};

type SharedFilterKey =
  | 'all'
  | 'verified'
  | 'metadata_error'
  | 'suspected_hallucination'
  | 'unresolved'
  | 'resource';

function toSafeWaybackUrl(raw?: string | null): string | null {
  if (!raw) return null;
  const trimmed = raw.trim();
  if (!trimmed) return null;
  const upgraded = /^http:\/\/web\.archive\.org\//i.test(trimmed)
    ? trimmed.replace(/^http:\/\//i, 'https://')
    : trimmed;
  return toSafeExternalHref(upgraded);
}

/**
 * Strips a duplicate leading marker prefix like "[5]" or "[14a]" from raw_text
 * when the row header already displays the same marker badge ([SHARE-08]).
 */
function stripDuplicateMarkerPrefix(rawText: string, markerLabel: string): string {
  const trimmed = (rawText || '').trim();
  const cleanMarker = (markerLabel || '').trim();
  if (!trimmed || !cleanMarker) return trimmed;
  const escaped = cleanMarker.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const stripped = trimmed.replace(new RegExp(`^${escaped}\\s*`, 'i'), '').trim();
  if (stripped.length > 0 && stripped !== trimmed) {
    return stripped;
  }
  const inner = cleanMarker.replace(/^\[|\]$/g, '').trim();
  if (inner) {
    const escapedInner = inner.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    const numPrefix = trimmed
      .replace(new RegExp(`^(?:\\[\\s*${escapedInner}\\s*\\]|${escapedInner}[.)])\\s*`, 'i'), '')
      .trim();
    if (numPrefix.length > 0) return numPrefix;
  }
  return trimmed;
}

function isLikelyInAppWebView(): boolean {
  if (typeof navigator === 'undefined' || !navigator.userAgent) return false;
  return /Zalo|FBAN|FBAV|Messenger|Line\/|Instagram|MicroMessenger|\bwv\b|WebView/i.test(
    navigator.userAgent,
  );
}

/**
 * Genuine ISO/IEC 18004 QR Code SVG with a 4-module quiet zone.
 * Encodes the pure verification URL so iOS/Android phone cameras immediately
 * recognize and open the verification link.
 */
function VerificationQrMatrixSvg({
  value,
  matrix,
  size = 112,
}: {
  value: string;
  matrix?: number[][];
  size?: number;
}) {
  const grid = useMemo(() => {
    if (
      Array.isArray(matrix) &&
      matrix.length >= 21 &&
      Array.isArray(matrix[0]) &&
      matrix[0].length === matrix.length
    ) {
      return matrix;
    }
    return encodeQrMatrix(value || 'https://citra.io.vn');
  }, [value, matrix]);

  const dim = grid.length;
  const quiet = 4;
  const totalDim = dim + quiet * 2;

  return (
    <svg
      width={size}
      height={size}
      viewBox={`0 0 ${totalDim} ${totalDim}`}
      shapeRendering="crispEdges"
      role="img"
      aria-label="CITRA Verification QR Matrix"
      data-testid="qr-verification-matrix"
      className="rounded-lg bg-white border border-slate-200 dark:border-slate-700 shadow-sm shrink-0 select-none"
    >
      <rect width={totalDim} height={totalDim} fill="#ffffff" />
      {grid.map((row, rIdx) =>
        row.map((cell, cIdx) =>
          cell ? (
            <rect
              key={`${rIdx}-${cIdx}`}
              x={cIdx + quiet}
              y={rIdx + quiet}
              width={1}
              height={1}
              fill="#0f172a"
            />
          ) : null,
        ),
      )}
    </svg>
  );
}

function renderWrappableFilename(filename: string) {
  const parts = filename.split(/(?<=[_-])|(?=\.[A-Za-z0-9]{1,8}$)/);
  if (parts.length <= 1) return filename;
  return parts.map((part, idx) => (
    <Fragment key={idx}>
      {idx > 0 && <wbr />}
      {part}
    </Fragment>
  ));
}

/**
 * Strips raw markdown backticks, internal neural telemetry blocks, raw
 * uppercase backend enum tokens, and untranslated/accusatory diagnostics.
 */
function sanitizePublicText(text: string, lang: 'en' | 'vi'): string {
  return sanitizeReasoningForDisplay(text, lang);
}

function localizeExplanation(v: SharedVerdictItem, lang: 'en' | 'vi'): string {
  const raw = (v.explanation || v.reasoning || '').trim();
  const asVerdict: Verdict = {
    citation_id: v.citation_id || v.reference_id || 'v0',
    citation_raw: v.raw_text || v.citation_raw || '',
    label: v.label,
    confidence: Number(v.confidence || 0),
    reasoning: raw,
    triggered_rules: v.triggered_rules || [],
    mismatched_fields: v.mismatched_fields || [],
    matched_sources:
      v.matched_sources && v.matched_sources.length > 0
        ? v.matched_sources
        : v.matched_source
          ? [v.matched_source]
          : [],
    url_status: v.url_status,
    url_status_code: v.url_status_code,
    archive_url: v.archive_url,
    cited_url: v.cited_url,
    is_retracted: v.is_retracted,
    html_meta: v.html_meta,
    features: v.features,
    numeric_index: v.numeric_index,
    sub_index: v.sub_index,
    composite_label: v.composite_label,
    is_overridden: false,
    mapping_status:
      (v.mapping_status as Verdict['mapping_status']) || 'matched',
    mapping_confidence: 1.0,
  };
  if (lang === 'en') {
    const hasVietnameseChars =
      /[àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ]/i.test(
        raw,
      );
    const hasRawTelemetry =
      /\[Neural:|title_sim=|author_sim=|title similarity\s*=|author similarity\s*=|context relevance:|độ tương đồng tiêu đề|\bR-[A-Z0-9_-]+\b/i.test(
        raw,
      );
    if (
      !raw ||
      hasVietnameseChars ||
      hasRawTelemetry ||
      v.label === 'resource' ||
      (v.triggered_rules ?? []).includes('R-URL-CONTENT-MISMATCH') ||
      (v.triggered_rules ?? []).includes('R-INCOMPLETE-METADATA')
    ) {
      return sanitizePublicText(getVerdictExplanation(asVerdict, 'en'), 'en');
    }
    return sanitizePublicText(raw, 'en');
  }
  return sanitizePublicText(getVerdictExplanation(asVerdict, 'vi'), 'vi');
}

const CIS_COMPONENT_KEYS: Array<{
  key: string;
  labelKey: string;
  fallbackEn: string;
}> = [
  {
    key: 'in_text_bib_consistency',
    labelKey: 'sharedReport.compLinkingConsistency',
    fallbackEn: 'In-Text & Reference List Match',
  },
  {
    key: 'verified_ratio',
    labelKey: 'sharedReport.compVerifiedRatio',
    fallbackEn: 'Verified Sources Rate',
  },
  {
    key: 'metadata_accuracy',
    labelKey: 'sharedReport.compMetadataAccuracy',
    fallbackEn: 'Citation Details Accuracy',
  },
  {
    key: 'format_consistency',
    labelKey: 'sharedReport.compFormatConsistency',
    fallbackEn: 'Citation Style Consistency',
  },
  {
    key: 'identifier_validity',
    labelKey: 'sharedReport.compIdentifierValidity',
    fallbackEn: 'DOI / Identifier Validity',
  },
];

interface PublicReceiptHeaderProps {
  lang: 'en' | 'vi';
  isDark: boolean;
  onToggleTheme: () => void;
  onToggleLanguage: () => void;
  headerStatus?: 'verified' | 'invalid' | 'loading';
  showReportActions?: boolean;
  copied?: boolean;
  onCopyLink?: () => void;
  onPrint?: () => void;
}

function PublicReceiptHeader({
  lang,
  isDark,
  onToggleTheme,
  onToggleLanguage,
  headerStatus = 'verified',
  showReportActions = false,
  copied = false,
  onCopyLink,
  onPrint,
}: PublicReceiptHeaderProps) {
  const { t } = useTranslation();
  return (
    <header className="border-b border-slate-200 dark:border-slate-800 bg-white/95 dark:bg-slate-900/95 backdrop-blur-md sticky top-0 z-40 print:static print:bg-white print:text-slate-950 print:border-slate-300">
      <div
        data-testid="shared-receipt-header-row"
        className="max-w-5xl mx-auto px-4 sm:px-6 min-h-16 py-2.5 flex items-center justify-between gap-2 flex-wrap"
      >
        <div className="flex items-center gap-2.5 sm:gap-3 min-w-0">
          <Link
            to="/"
            className="inline-flex items-center gap-2 font-display font-bold text-lg tracking-tight text-slate-900 dark:text-white print:text-slate-950 shrink-0"
          >
            <ShieldCheck className="h-6 w-6 text-primary" />
            <span>CITRA</span>
          </Link>
          {headerStatus === 'verified' && (
            <span
              data-testid="shared-receipt-badge"
              className="hidden sm:inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-emerald-50 dark:bg-emerald-950/70 text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-800 whitespace-nowrap print:bg-emerald-50 print:text-emerald-900 print:border-emerald-300"
            >
              <Lock className="h-3 w-3 shrink-0" />
              {lang === 'vi'
                ? 'BÁO CÁO ĐỐI CHIẾU XÁC THỰC · CITRA'
                : 'VERIFIED CITATION REPORT · CITRA'}
            </span>
          )}
          {headerStatus === 'invalid' && (
            <span
              data-testid="shared-receipt-unavailable-badge"
              className="hidden sm:inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-amber-50 dark:bg-amber-950/70 text-amber-800 dark:text-amber-300 border border-amber-200 dark:border-amber-800 whitespace-nowrap"
            >
              <AlertTriangle className="h-3 w-3 shrink-0" />
              {lang === 'vi'
                ? 'LIÊN KẾT KHÔNG KHẢ DỤNG'
                : 'LINK UNAVAILABLE'}
            </span>
          )}
        </div>

        <div className="flex items-center gap-1.5 sm:gap-2 flex-wrap justify-end min-w-0 print:hidden">
          <button
            type="button"
            onClick={onToggleTheme}
            data-testid="shared-theme-toggle"
            aria-label={
              lang === 'vi'
                ? isDark
                  ? 'Chuyển sang giao diện sáng'
                  : 'Chuyển sang giao diện tối'
                : isDark
                  ? 'Switch to light mode'
                  : 'Switch to dark mode'
            }
            title={
              lang === 'vi'
                ? isDark
                  ? 'Chuyển sang giao diện sáng'
                  : 'Chuyển sang giao diện tối'
                : isDark
                  ? 'Switch to light mode'
                  : 'Switch to dark mode'
            }
            className="inline-flex items-center justify-center p-1.5 sm:px-2 sm:py-1.5 rounded-lg text-xs border border-slate-200 dark:border-slate-700 bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-200 transition-colors cursor-pointer touch-manipulation select-none"
          >
            {isDark ? (
              <Sun className="h-3.5 w-3.5 text-amber-400" />
            ) : (
              <Moon className="h-3.5 w-3.5 text-slate-700" />
            )}
          </button>

          <button
            type="button"
            onClick={onToggleLanguage}
            data-testid="shared-lang-toggle"
            aria-label={t('nav.language')}
            title={
              lang === 'vi'
                ? 'Chuyển sang Tiếng Anh (EN)'
                : 'Switch to Vietnamese (VI)'
            }
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-mono font-semibold border border-slate-200 dark:border-slate-700 bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 transition-colors cursor-pointer touch-manipulation select-none"
          >
            <Globe className="h-3.5 w-3.5 text-slate-600 dark:text-slate-300" />
            <span>{lang === 'vi' ? 'VI' : 'EN'}</span>
          </button>

          {showReportActions && onPrint && (
            <button
              type="button"
              onClick={onPrint}
              data-testid="shared-print-btn"
              aria-label={
                lang === 'vi'
                  ? 'In hoặc lưu PDF chứng nhận'
                  : 'Print or save receipt as PDF'
              }
              title={lang === 'vi' ? 'In hoặc lưu PDF chứng nhận' : 'Print or save receipt as PDF'}
              className="inline-flex items-center gap-1.5 px-2.5 sm:px-3 py-1.5 rounded-lg text-xs font-mono font-semibold border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 hover:bg-slate-100 dark:hover:bg-slate-700 text-slate-800 dark:text-slate-100 transition-colors cursor-pointer touch-manipulation select-none"
            >
              <Printer className="h-3.5 w-3.5 text-slate-600 dark:text-slate-300" />
              <span className="hidden md:inline">
                {lang === 'vi' ? 'In / Lưu PDF' : 'Print / Save PDF'}
              </span>
            </button>
          )}

          {showReportActions && onCopyLink && (
            <button
              type="button"
              onClick={onCopyLink}
              data-testid="copy-share-url-btn"
              className="inline-flex items-center gap-1.5 px-2.5 sm:px-3 py-1.5 rounded-lg text-xs font-mono font-semibold bg-primary hover:bg-primary/90 text-primary-foreground transition-colors cursor-pointer touch-manipulation select-none"
            >
              {copied ? (
                <>
                  <Check className="h-3.5 w-3.5 shrink-0" />
                  <span>{t('sharedReport.copied')}</span>
                </>
              ) : (
                <>
                  <Copy className="h-3.5 w-3.5 shrink-0" />
                  <span className="sm:hidden">{lang === 'vi' ? 'Sao chép' : 'Copy'}</span>
                  <span className="hidden sm:inline">{t('sharedReport.copyVerificationLink')}</span>
                </>
              )}
            </button>
          )}
        </div>
      </div>
    </header>
  );
}

export function SharedReportPage() {
  const { token } = useParams<{ token: string }>();
  const { t, i18n } = useTranslation();
  const toast = useToast();
  const { isDark, setTheme } = useTheme();
  const [report, setReport] = useState<ExtendedSharedReport | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [expandedIds, setExpandedIds] = useState<Record<string, boolean>>({});
  const [activeFilter, setActiveFilter] = useState<SharedFilterKey>('all');
  const [needsReviewFirst, setNeedsReviewFirst] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');
  const [showWebViewPrintTip, setShowWebViewPrintTip] = useState(() => isLikelyInAppWebView());

  const lang = resolveAcademicLang(i18n.resolvedLanguage || i18n.language);

  useEffect(() => {
    let cancelled = false;
    async function load() {
      if (!token) {
        setError('Missing verification token');
        setLoading(false);
        return;
      }
      setLoading(true);
      setError(null);
      try {
        const res = (await api.getSharedEssayReport(token)) as ExtendedSharedReport;
        if (!cancelled) {
          setReport(res);
          // Expand first item by default so visitors see rich neuro-symbolic trace
          if (res.verdicts?.length > 0) {
            setExpandedIds({ [res.verdicts[0].reference_id]: true });
          }
        }
      } catch (err) {
        if (!cancelled) {
          setError(
            err instanceof Error
              ? err.message
              : i18nInstance.t('sharedReport.invalidOrExpiredDesc'),
          );
        }
      } finally {
        if (!cancelled) {
          setLoading(false);
        }
      }
    }
    void load();
    return () => {
      cancelled = true;
    };
  }, [token]);

  const shareUrlFull = useMemo(() => {
    const origin =
      typeof window !== 'undefined' && window.location?.origin
        ? window.location.origin
        : 'https://citra.io.vn';
    return `${origin}/verify/share/${token ?? ''}`;
  }, [token]);

  const handleCopyLink = async () => {
    try {
      const ok = await copyTextToClipboard(shareUrlFull);
      if (ok === false) {
        toast.info(
          lang === 'vi' ? 'Không thể tự sao chép trong trình duyệt này' : 'Clipboard restricted in this browser',
          lang === 'vi'
            ? 'Hãy chạm giữ vào thanh địa chỉ để sao chép liên kết.'
            : 'Please copy the URL directly from your browser address bar.',
        );
        return;
      }
      setCopied(true);
      toast.success(t('sharedReport.copied'), shareUrlFull);
      setTimeout(() => setCopied(false), 2500);
    } catch {
      toast.info(
        lang === 'vi' ? 'Không thể tự sao chép trong trình duyệt này' : 'Clipboard restricted in this browser',
        lang === 'vi'
          ? 'Hãy chạm giữ vào thanh địa chỉ để sao chép liên kết.'
          : 'Please copy the URL directly from your browser address bar.',
      );
    }
  };

  const handlePrint = () => {
    if (isLikelyInAppWebView()) {
      setShowWebViewPrintTip(true);
    }
    if (typeof window !== 'undefined' && typeof window.print === 'function') {
      try {
        window.print();
      } catch {
        setShowWebViewPrintTip(true);
      }
    } else {
      setShowWebViewPrintTip(true);
    }
  };

  const handleToggleTheme = () => {
    setTheme(isDark ? 'light' : 'dark');
  };

  const toggleExpand = (refId: string) => {
    setExpandedIds((prev) => ({ ...prev, [refId]: !prev[refId] }));
  };

  const toggleFilterTile = (key: Exclude<SharedFilterKey, 'all'>) => {
    setActiveFilter((prev) => (prev === key ? 'all' : key));
  };

  const toggleLanguage = () => {
    const next = lang === 'vi' ? 'en' : 'vi';
    void i18n.changeLanguage(next);
    try {
      localStorage.setItem('language', next);
      localStorage.setItem('i18nextLng', next);
    } catch {
      // Ignore storage errors in restricted environments
    }
    const fixedT = i18n.getFixedT(next);
    toast.success(
      fixedT('settings.languageUpdated'),
      next === 'vi' ? 'Tiếng Việt (VI)' : 'English (EN)',
    );
  };

  const renderVerdictBadge = (
    label: SharedVerdictItem['label'],
    triggeredRules?: string[],
  ) => {
    const normalized = normalizeVerdictKey(label);
    const display = getVerdictDisplay(normalized, lang);
    switch (normalized) {
      case 'verified':
        return (
          <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-emerald-100 text-emerald-800 dark:bg-emerald-950/80 dark:text-emerald-300 border border-emerald-300/60 dark:border-emerald-800">
            <CheckCircle2 className="h-3.5 w-3.5" />
            {display.label}
          </span>
        );
      case 'metadata_error': {
        const isIncompleteMeta = (triggeredRules ?? []).includes(
          'R-INCOMPLETE-METADATA',
        );
        return (
          <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-amber-100 text-amber-800 dark:bg-amber-950/80 dark:text-amber-300 border border-amber-300/60 dark:border-amber-800">
            <AlertTriangle className="h-3.5 w-3.5" />
            {isIncompleteMeta
              ? lang === 'vi'
                ? 'Thiếu quy cách trích dẫn'
                : 'Incomplete Reference'
              : display.label}
          </span>
        );
      }
      case 'suspected_hallucination':
        return (
          <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-red-100 text-red-800 dark:bg-red-950/80 dark:text-red-300 border border-red-300/60 dark:border-red-800">
            <XCircle className="h-3.5 w-3.5" />
            {display.label}
          </span>
        );
      case 'resource': {
        const isLegal = isLegalStatuteVerdict({
          label,
          triggered_rules: triggeredRules,
        });
        // Conflict Resolution #3: RESOURCE badge MUST be Violet (#8B5CF6), never Sky!
        return (
          <span
            data-testid="shared-resource-badge"
            className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-violet-100 text-violet-800 dark:bg-violet-950/80 dark:text-violet-300 border border-violet-300/60 dark:border-violet-800"
          >
            {isLegal ? (
              <Scale className="h-3.5 w-3.5" />
            ) : (
              <Globe className="h-3.5 w-3.5" />
            )}
            {isLegal
              ? lang === 'vi'
                ? 'Văn bản pháp luật'
                : 'Legal Statute'
              : display.label}
          </span>
        );
      }
      default:
        return (
          <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300 border border-slate-300/60 dark:border-slate-700">
            <HelpCircle className="h-3.5 w-3.5" />
            {display.label}
          </span>
        );
    }
  };

  const visibleVerdicts = useMemo(() => {
    const base = (report?.verdicts ?? []).map((v, originalIdx) => ({ v, originalIdx }));
    const filtered = base.filter(({ v }) => {
      const norm = normalizeVerdictKey(v.label);
      if (activeFilter !== 'all' && norm !== activeFilter) {
        return false;
      }
      if (searchQuery.trim()) {
        const matched =
          v.matched_source ??
          (v.matched_sources && v.matched_sources.length > 0 ? v.matched_sources[0] : null);
        return (
          matchesVietnameseSearch(v.raw_text || v.citation_raw, searchQuery) ||
          matchesVietnameseSearch(matched?.title, searchQuery) ||
          matchesVietnameseSearch(matched?.authors?.join(' '), searchQuery) ||
          matchesVietnameseSearch(v.explanation || v.reasoning, searchQuery)
        );
      }
      return true;
    });

    if (!needsReviewFirst) return filtered;

    const priorityRank = (v: ExtendedSharedVerdict): number => {
      const isRetracted = Boolean(
        v.is_retracted || v.retracted || (v.triggered_rules ?? []).includes('R-RETRACTED-PAPER'),
      );
      if (isRetracted) return 0;
      const norm = normalizeVerdictKey(v.label);
      if (norm === 'suspected_hallucination') return 1;
      if (norm === 'metadata_error') return 2;
      if (norm === 'unresolved') return 3;
      if (norm === 'verified') return 4;
      return 5;
    };

    return [...filtered].sort(
      (a, b) => priorityRank(a.v) - priorityRank(b.v) || a.originalIdx - b.originalIdx,
    );
  }, [report?.verdicts, activeFilter, searchQuery, needsReviewFirst]);

  const allVisibleExpanded =
    visibleVerdicts.length > 0 &&
    visibleVerdicts.every(({ v }) => Boolean(expandedIds[v.reference_id]));

  const handleToggleExpandAll = () => {
    if (visibleVerdicts.length === 0) return;
    if (allVisibleExpanded) {
      setExpandedIds({});
    } else {
      const next: Record<string, boolean> = {};
      for (const { v } of visibleVerdicts) {
        next[v.reference_id] = true;
      }
      setExpandedIds(next);
    }
  };

  if (loading) {
    return (
      <div
        className="min-h-screen bg-slate-50 dark:bg-slate-950 flex flex-col"
        data-testid="shared-report-loading"
      >
        <PublicReceiptHeader
          lang={lang}
          isDark={isDark}
          headerStatus="loading"
          onToggleTheme={handleToggleTheme}
          onToggleLanguage={toggleLanguage}
        />
        <div className="flex-1 flex flex-col items-center justify-center p-6">
          <div className="animate-spin rounded-full h-10 w-10 border-b-2 border-primary mb-4" />
          <p className="text-sm text-slate-600 dark:text-slate-400">
            {lang === 'vi'
              ? 'Đang xác nhận liên kết báo cáo...'
              : 'Verifying official report link...'}
          </p>
        </div>
      </div>
    );
  }

  if (error || !report) {
    const isRevokedErr = /revoked|thu hồi/i.test(error || '');
    const formattedErr = isRevokedErr
      ? lang === 'vi'
        ? 'Liên kết chia sẻ này đã bị tác giả thu hồi hoặc đã hết hạn.'
        : 'This share link has been revoked by the author or has expired.'
      : formatUserError(error, lang, t('sharedReport.invalidOrExpiredDesc'));
    const displayErr =
      lang === 'vi' &&
      /tampered|missing verification token|signature|invalid share token/i.test(formattedErr)
        ? t('sharedReport.invalidOrExpiredDesc')
        : formattedErr;

    return (
      <div
        className="min-h-screen bg-slate-50 dark:bg-slate-950 text-slate-900 dark:text-slate-100 flex flex-col"
        data-testid="shared-report-error"
      >
        <PublicReceiptHeader
          lang={lang}
          isDark={isDark}
          headerStatus="invalid"
          onToggleTheme={handleToggleTheme}
          onToggleLanguage={toggleLanguage}
        />
        <div className="flex-1 flex flex-col items-center justify-center p-6">
          <div className="max-w-md w-full rounded-2xl bg-white dark:bg-slate-900 border border-red-200 dark:border-red-900/60 p-6 text-center shadow-sm">
            <div className="w-12 h-12 rounded-full bg-red-100 dark:bg-red-950/80 flex items-center justify-center mx-auto mb-4">
              <AlertTriangle className="h-6 w-6 text-red-600 dark:text-red-400" />
            </div>
            <h1 className="text-lg font-bold text-slate-900 dark:text-slate-100 mb-2">
              {t('sharedReport.invalidOrExpiredTitle')}
            </h1>
            <p className="text-sm text-slate-600 dark:text-slate-400 mb-3">
              {displayErr}
            </p>
            <p className="text-xs text-slate-500 dark:text-slate-400 bg-slate-50 dark:bg-slate-800/60 border border-slate-200/80 dark:border-slate-800 rounded-xl px-3.5 py-2.5 mb-6 leading-relaxed">
              {lang === 'vi'
                ? 'Vui lòng liên hệ tác giả tài liệu để xin liên kết xác minh mới.'
                : 'Please contact the document author to request a new verification link.'}
            </p>
            <Link
              to="/"
              className="inline-flex items-center justify-center px-4 py-2 rounded-xl bg-primary hover:bg-primary/90 text-primary-foreground text-sm font-medium transition-colors"
            >
              {t('sharedReport.returnHome')}
            </Link>
          </div>
        </div>
      </div>
    );
  }

  const docDiag = (
    report as SharedEssayReport & {
      document_diagnostics?: {
        is_scanned_pdf?: boolean;
        scanned_pages_count?: number;
        avg_chars_per_page?: number;
        legacy_encoding_detected?: string | null;
        ocr_pages_recovered?: number[];
        warning_message?: string | null;
        warning_message_en?: string | null;
        warning_message_vi?: string | null;
      } | null;
    }
  ).document_diagnostics;

  const isUnscannable =
    Boolean(report.cis?.is_unscannable) ||
    (Boolean(docDiag?.is_scanned_pdf) &&
      report.num_citations === 0 &&
      report.verdicts.length === 0);

  const cisScore = Number(report.cis?.score ?? 0);
  const cisBand = getCisBand(cisScore, lang);
  const cisComponents = report.cis?.components ?? {};
  const counts = report.verdict_counts ?? {
    verified: 0,
    metadata_error: 0,
    suspected_hallucination: 0,
    unresolved: 0,
    resource: 0,
  };
  const qrMatrixForUrl =
    report.qr_matrix && report.verification_url === shareUrlFull
      ? report.qr_matrix
      : undefined;
  const formattedStyle = formatCitationStyleLabel(report.style_profile?.style, lang);
  const displayStyle =
    formattedStyle ||
    (report.filename?.toLowerCase().endsWith('.bib')
      ? 'BibTeX'
      : report.filename?.toLowerCase().endsWith('.ris')
        ? 'RIS'
        : 'APA');

  const numReferences = report.verdicts?.length ?? 0;
  const hasDistinctReferences =
    numReferences > 0 && numReferences !== report.num_citations;
  const citationsSummaryText = hasDistinctReferences
    ? lang === 'vi'
      ? `${numReferences} tài liệu tham khảo (${report.num_citations} lượt trích)`
      : `${numReferences} ${numReferences === 1 ? 'reference' : 'references'} (${report.num_citations} ${report.num_citations === 1 ? 'mention' : 'mentions'})`
    : String(report.num_citations);

  const formattedVerifiedAt = formatLocalizedDateTime(report.verified_at, lang);
  const formattedExpiresAt = report.expires_at
    ? formatLocalizedDateTime(report.expires_at, lang)
    : null;
  const hasReviewerOverrides =
    Boolean(report.has_instructor_overrides) ||
    report.verdicts.some((item) => Boolean(item.is_overridden));
  const formattedLastUpdatedAt = report.last_updated_at
    ? formatLocalizedDateTime(report.last_updated_at, lang)
    : null;
  const conciseDisclaimer =
    lang === 'vi'
      ? 'Ghi chú: Báo cáo này chỉ mang tính hỗ trợ rà soát dựa trên các thư viện học thuật công khai. Giảng viên và tác giả là người đưa ra đánh giá cuối cùng.'
      : 'Note: This report is an evidence-based review aid compiled from public academic libraries. Instructors and authors make the final academic judgment.';

  return (
    <div
      className="min-h-screen bg-slate-50 dark:bg-slate-950 text-slate-900 dark:text-slate-100 pb-16 print:bg-white print:text-slate-950 print:pb-6"
      data-testid="shared-report-page"
    >
      {/* Top Public Verification Bar */}
      <PublicReceiptHeader
        lang={lang}
        isDark={isDark}
        headerStatus="verified"
        onToggleTheme={handleToggleTheme}
        onToggleLanguage={toggleLanguage}
        showReportActions
        copied={copied}
        onCopyLink={() => void handleCopyLink()}
        onPrint={handlePrint}
      />

      <main className="max-w-5xl mx-auto px-4 sm:px-6 pt-6 sm:pt-8 space-y-6 print:pt-3 print:space-y-4">
        <DecisionSupportBanner variant="compact" lang={lang} />

        {/* Mobile In-App WebView Print / Save PDF Fallback Hint ([Blind Spot #5]) */}
        {showWebViewPrintTip && (
          <div
            data-testid="shared-webview-print-hint"
            className="print:hidden flex items-start justify-between gap-3 rounded-xl border border-amber-200 dark:border-amber-800/80 bg-amber-50/90 dark:bg-amber-950/40 px-4 py-3 text-xs text-amber-900 dark:text-amber-200"
          >
            <div className="flex items-start gap-2.5 min-w-0">
              <Printer className="h-4 w-4 text-amber-600 dark:text-amber-400 shrink-0 mt-0.5" />
              <div className="space-y-1">
                <p className="font-semibold">
                  {lang === 'vi'
                    ? 'Mẹo in / lưu PDF trên trình duyệt trong ứng dụng'
                    : 'Tip for Print / Save PDF in mobile browsers'}
                </p>
                <p className="leading-relaxed text-amber-800/90 dark:text-amber-200/90">
                  {lang === 'vi'
                    ? 'Nếu hộp thoại in không mở trong Zalo/Messenger, hãy sao chép liên kết và mở bằng Safari hoặc Chrome, sau đó chọn Chia sẻ → In / Lưu dạng PDF.'
                    : 'If printing is blocked inside an in-app browser, copy this link and open it in Safari or Chrome, then choose Share → Print / Save as PDF.'}
                </p>
              </div>
            </div>
            <button
              type="button"
              onClick={() => setShowWebViewPrintTip(false)}
              aria-label={lang === 'vi' ? 'Đóng gợi ý in' : 'Dismiss print tip'}
              className="p-1 rounded-md text-amber-700 dark:text-amber-300 hover:bg-amber-200/60 dark:hover:bg-amber-900/60 shrink-0 cursor-pointer"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        )}

        {/* Instructor / Reviewer Update Freshness Banner ([Blind Spot #4]) */}
        {hasReviewerOverrides && (
          <div
            data-testid="shared-reviewer-updated-banner"
            className="flex items-center justify-between gap-3 flex-wrap rounded-xl border border-sky-200 dark:border-sky-800/70 bg-sky-50/80 dark:bg-sky-950/40 px-4 py-2.5 text-xs text-sky-900 dark:text-sky-200 print:bg-white print:text-slate-900 print:border-slate-300 print:break-inside-avoid print-break-avoid"
          >
            <div className="flex items-center gap-2 font-medium">
              <UserCheck className="h-4 w-4 text-sky-600 dark:text-sky-400 shrink-0" />
              <span>
                {lang === 'vi'
                  ? 'Báo cáo này đã được cập nhật nhận xét rà soát từ giảng viên / người thẩm định.'
                  : 'This report includes updated manual review decisions by a reviewer.'}
              </span>
            </div>
            {formattedLastUpdatedAt && (
              <span className="font-mono text-[11px] text-sky-700 dark:text-sky-300 print:text-slate-600">
                {lang === 'vi' ? 'Cập nhật: ' : 'Updated: '}
                {formattedLastUpdatedAt}
              </span>
            )}
          </div>
        )}

        {/* Digital Verification Receipt Card */}
        <section className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-6 shadow-sm print:bg-white print:text-slate-950 print:border-slate-300 print:shadow-none print:break-inside-avoid print-break-avoid">
          <div className="flex flex-col lg:flex-row items-start justify-between gap-6">
            <div className="space-y-3 flex-1 min-w-0 w-full">
              <div className="flex items-center gap-2.5 flex-wrap">
                <span
                  data-testid="receipt-id-badge"
                  className="inline-flex items-center gap-1.5 px-3 py-1 rounded-lg font-mono text-xs font-bold bg-indigo-50 dark:bg-indigo-950/90 text-indigo-700 dark:text-indigo-300 border border-indigo-200 dark:border-indigo-800 print:bg-slate-100 print:text-slate-900 print:border-slate-300"
                >
                  <Sparkles className="h-3.5 w-3.5" />
                  {report.receipt_id}
                </span>
                <span
                  data-testid="hmac-verified-seal"
                  className="inline-flex items-center gap-1.5 px-3 py-1 rounded-lg text-xs font-semibold bg-emerald-50 dark:bg-emerald-950/80 text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-800 print:bg-emerald-50 print:text-emerald-900 print:border-emerald-300"
                >
                  <ShieldCheck className="h-3.5 w-3.5" />
                  {lang === 'vi'
                    ? 'Báo cáo đối chiếu xác thực · CITRA'
                    : 'Verified Official Report · CITRA'}
                </span>
              </div>

              <div>
                <p className="text-xs font-medium uppercase tracking-wider text-slate-400 dark:text-slate-500 print:text-slate-600 mb-1">
                  {lang === 'vi'
                    ? 'Báo cáo đối chiếu trích dẫn CITRA'
                    : 'CITRA Citation Verification Report'}
                </p>
                <div className="flex items-center gap-3 min-w-0">
                  <FileFormatIcon filename={report.filename} size="lg" />
                  <h1
                    className="font-display text-xl sm:text-2xl font-bold text-slate-900 dark:text-white print:text-slate-950 break-words [overflow-wrap:anywhere] min-w-0 flex-1"
                    data-testid="shared-report-filename"
                  >
                    {renderWrappableFilename(report.filename)}
                  </h1>
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-2 text-xs">
                <div className="min-w-0 p-2.5 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200/70 dark:border-slate-800 print:bg-white print:border-slate-300">
                  <div className="text-slate-400 dark:text-slate-500 print:text-slate-600">
                    {t('sharedReport.pagesLabel')}
                  </div>
                  <div className="font-bold font-mono tabular-nums text-slate-800 dark:text-slate-200 print:text-slate-950 mt-0.5 break-words">
                    {report.num_pages}
                  </div>
                </div>
                <div className="min-w-0 p-2.5 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200/70 dark:border-slate-800 print:bg-white print:border-slate-300">
                  <div className="text-slate-400 dark:text-slate-500 print:text-slate-600">
                    {t('sharedReport.styleLabel')}
                  </div>
                  <div className="font-bold text-slate-800 dark:text-slate-200 print:text-slate-950 mt-0.5 break-words">
                    {displayStyle}
                  </div>
                </div>
                <div className="min-w-0 p-2.5 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200/70 dark:border-slate-800 print:bg-white print:border-slate-300">
                  <div className="text-slate-400 dark:text-slate-500 print:text-slate-600">
                    {t('sharedReport.citationsLabel')}
                  </div>
                  <div
                    data-testid="shared-citations-summary"
                    className="font-bold text-slate-800 dark:text-slate-200 print:text-slate-950 mt-0.5 break-words"
                  >
                    {citationsSummaryText}
                  </div>
                </div>
                <div className="min-w-0 p-2.5 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200/70 dark:border-slate-800 print:bg-white print:border-slate-300">
                  <div className="text-slate-400 dark:text-slate-500 print:text-slate-600">
                    {t('sharedReport.verifiedAtLabel')}
                  </div>
                  <div
                    data-testid="shared-verified-at"
                    className="font-bold font-mono tabular-nums text-slate-800 dark:text-slate-200 print:text-slate-950 mt-0.5 break-words sm:whitespace-nowrap"
                  >
                    {formattedVerifiedAt}
                  </div>
                </div>
              </div>
            </div>

            {/* QR Matrix + Report Verification Code Block */}
            <div className="flex flex-col gap-3 p-4 rounded-2xl bg-slate-50 dark:bg-slate-800/50 border border-slate-200/80 dark:border-slate-800 print:bg-white print:border-slate-300 w-full lg:w-[320px] lg:shrink-0">
              <div className="flex items-center gap-3.5">
                <VerificationQrMatrixSvg
                  value={shareUrlFull}
                  matrix={qrMatrixForUrl}
                  size={108}
                />
                <div className="space-y-1.5 text-xs min-w-0 flex-1">
                  <div className="font-bold text-slate-800 dark:text-slate-200 print:text-slate-950">
                    {lang === 'vi' ? 'Mã xác nhận báo cáo' : 'Report Verification Code'}
                  </div>
                  <div className="text-slate-500 dark:text-slate-400 print:text-slate-600 text-[11px] leading-relaxed">
                    {lang === 'vi'
                      ? 'Quét mã để mở lại báo cáo gốc trực tiếp trên CITRA'
                      : 'Scan to open and confirm the original report directly on CITRA'}
                  </div>
                </div>
              </div>
              {report.signature_prefix && (
                <div
                  data-testid="shared-verification-id"
                  className="pt-2.5 border-t border-slate-200/80 dark:border-slate-700/80 print:border-slate-300 flex items-center justify-between gap-2 text-[11px]"
                >
                  <span className="font-medium text-slate-500 dark:text-slate-400 print:text-slate-600 shrink-0">
                    {lang === 'vi' ? 'Mã xác nhận:' : 'Verification ID:'}
                  </span>
                  <span className="font-mono font-semibold text-indigo-600 dark:text-indigo-400 print:text-slate-900 break-all text-right">
                    {report.signature_prefix}
                  </span>
                </div>
              )}
              {formattedExpiresAt && (
                <div
                  data-testid="shared-expires-at"
                  className="pt-2 border-t border-slate-200/80 dark:border-slate-700/80 print:border-slate-300 flex items-center justify-between gap-2 text-[11px]"
                >
                  <span className="inline-flex items-center gap-1 font-medium text-slate-500 dark:text-slate-400 print:text-slate-600 shrink-0">
                    <Clock className="h-3 w-3 shrink-0" />
                    {lang === 'vi' ? 'Hiệu lực đến:' : 'Link valid until:'}
                  </span>
                  <span className="font-mono font-semibold text-slate-700 dark:text-slate-300 print:text-slate-900 text-right">
                    {formattedExpiresAt}
                  </span>
                </div>
              )}
            </div>
          </div>
        </section>

        {/* Document Ingestion Diagnostics (OCR, Legacy Vietnamese fonts, Scanned PDF) */}
        {(() => {
          if (!docDiag) return null;
          const hasLegacy = Boolean(docDiag.legacy_encoding_detected);
          const hasOcr = (docDiag.ocr_pages_recovered?.length ?? 0) > 0;
          const hasScanned = Boolean(docDiag.is_scanned_pdf);
          if (!hasLegacy && !hasOcr && !hasScanned) return null;
          const scannedNotice = getScannedPdfNotice(
            lang,
            docDiag.scanned_pages_count ?? report.num_pages,
            report.num_pages,
          );
          const scannedMessage =
            lang === 'en'
              ? docDiag.warning_message_en ||
                `${scannedNotice.title}. ${scannedNotice.description}`
              : docDiag.warning_message_vi ||
                `${scannedNotice.title}. ${scannedNotice.description}`;
          return (
            <div
              data-testid="shared-doc-diagnostics-banner"
              className="flex flex-wrap items-center gap-2.5 print:break-inside-avoid print-break-avoid"
            >
              {hasLegacy && (
                <div
                  data-testid="shared-legacy-encoding-pill"
                  className="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl text-xs font-medium bg-indigo-50/90 dark:bg-indigo-950/60 border border-indigo-200 dark:border-indigo-800 text-indigo-800 dark:text-indigo-200 print:bg-white print:text-slate-900 print:border-slate-300"
                >
                  <Sparkles className="h-3.5 w-3.5 text-indigo-600 dark:text-indigo-400 shrink-0" />
                  <span>
                    {lang === 'vi'
                      ? 'Đã tự động sửa lỗi font tiếng Việt cũ để đọc chính xác nội dung'
                      : 'Automatically fixed legacy Vietnamese fonts so text could be read accurately'}
                  </span>
                </div>
              )}
              {hasOcr && (
                <div
                  data-testid="shared-ocr-recovery-pill"
                  className="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl text-xs font-medium bg-emerald-50/90 dark:bg-emerald-950/60 border border-emerald-200 dark:border-emerald-800 text-emerald-800 dark:text-emerald-200 print:bg-white print:text-slate-900 print:border-slate-300"
                >
                  <FileText className="h-3.5 w-3.5 text-emerald-600 dark:text-emerald-400 shrink-0" />
                  <span>
                    {lang === 'vi'
                      ? `Đã tự động nhận diện chữ từ trang ảnh chụp (trang ${docDiag.ocr_pages_recovered!.join(', ')})`
                      : `Automatically extracted text from scanned image pages (pages ${docDiag.ocr_pages_recovered!.join(', ')})`}
                  </span>
                </div>
              )}
              {hasScanned && (
                <div
                  data-testid="shared-scanned-pdf-pill"
                  className="inline-flex items-start gap-2 px-3.5 py-2.5 rounded-xl text-xs bg-amber-50/90 dark:bg-amber-950/60 border border-amber-300 dark:border-amber-800 text-amber-900 dark:text-amber-200 leading-relaxed print:bg-white print:text-slate-900 print:border-slate-300"
                >
                  <AlertTriangle className="h-4 w-4 text-amber-600 dark:text-amber-400 shrink-0 mt-0.5" />
                  <span>{scannedMessage}</span>
                </div>
              )}
            </div>
          );
        })()}

        {/* Citation Score & 5-Component Breakdown + Interactive Results Summary */}
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 print:gap-4">
          <section className="lg:col-span-7 rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-6 shadow-sm print:bg-white print:text-slate-950 print:border-slate-300 print:shadow-none print:break-inside-avoid print-break-avoid">
            <div className="flex items-start justify-between gap-4 mb-5">
              <div>
                <h2 className="text-base font-bold text-slate-900 dark:text-white print:text-slate-950">
                  {t('essay.cisTitle')}
                </h2>
                <p className="text-xs text-slate-500 dark:text-slate-400 print:text-slate-600">
                  {t('essay.cisSubtitle')}
                </p>
              </div>
              {isUnscannable ? (
                <div
                  data-testid="shared-cis-score"
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-semibold bg-amber-50 dark:bg-amber-950/60 text-amber-800 dark:text-amber-200 border border-amber-200 dark:border-amber-800 whitespace-nowrap"
                >
                  {lang === 'vi' ? 'N/A · Không thể quét' : 'N/A · Not Scannable'}
                </div>
              ) : (
                <div className="flex flex-col items-end gap-1 shrink-0">
                  <div
                    data-testid="shared-cis-score"
                    className={`text-2xl sm:text-3xl font-display font-extrabold tabular-nums whitespace-nowrap ${cisBand.textClass}`}
                  >
                    {formatCisScore(cisScore)}
                  </div>
                  <span
                    data-testid="shared-cis-band-badge"
                    className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-semibold ${cisBand.badgeClass}`}
                  >
                    <span className={`h-1.5 w-1.5 rounded-full ${cisBand.dotClass}`} />
                    {cisBand.label}
                  </span>
                </div>
              )}
            </div>

            <div className="space-y-3">
              {CIS_COMPONENT_KEYS.map(({ key, labelKey, fallbackEn }) => {
                const rawVal = Number(cisComponents[key] ?? 0);
                const pct = isUnscannable
                  ? 0
                  : Math.max(0, Math.min(100, rawVal <= 1 ? rawVal * 100 : rawVal));
                return (
                  <div key={key} className="space-y-1">
                    <div className="flex justify-between gap-2 text-xs">
                      <span className="text-slate-700 dark:text-slate-300 print:text-slate-800 font-medium">
                        {t(labelKey, fallbackEn)}
                      </span>
                      <span className="font-mono tabular-nums font-semibold text-slate-900 dark:text-white print:text-slate-950 shrink-0">
                        {isUnscannable ? '—' : `${pct.toFixed(0)}%`}
                      </span>
                    </div>
                    <div className="h-2 rounded-full bg-slate-100 dark:bg-slate-800 print:bg-slate-200 overflow-hidden">
                      <div
                        className="h-full rounded-full bg-primary transition-all"
                        style={{ width: `${pct}%` }}
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          </section>

          <section className="lg:col-span-5 rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-6 shadow-sm print:bg-white print:text-slate-950 print:border-slate-300 print:shadow-none print:break-inside-avoid print-break-avoid flex flex-col justify-between">
            <div>
              <div className="flex items-start justify-between gap-2 mb-1">
                <h2 className="text-base font-bold text-slate-900 dark:text-white print:text-slate-950">
                  {t('sharedReport.verdictDistributionTitle')}
                </h2>
                {activeFilter !== 'all' && (
                  <button
                    type="button"
                    onClick={() => setActiveFilter('all')}
                    className="print:hidden text-[11px] font-medium text-primary hover:underline cursor-pointer shrink-0"
                  >
                    {lang === 'vi' ? 'Hiện tất cả' : 'Show all'}
                  </button>
                )}
              </div>
              <p className="text-xs text-slate-500 dark:text-slate-400 print:text-slate-600 mb-4">
                {t('sharedReport.verdictDistributionSubtitle')}
                <span className="print:hidden">
                  {' · '}
                  {lang === 'vi'
                    ? 'Chạm vào từng ô để lọc nhanh'
                    : 'Click any tile to filter'}
                </span>
              </p>

              <div className="grid grid-cols-2 gap-3 text-xs">
                <button
                  type="button"
                  data-testid="shared-filter-tile-verified"
                  aria-pressed={activeFilter === 'verified'}
                  onClick={() => toggleFilterTile('verified')}
                  className={`text-left p-3 rounded-xl bg-emerald-50/70 dark:bg-emerald-950/40 border transition-all cursor-pointer touch-manipulation print:bg-white print:border-slate-300 ${
                    activeFilter === 'verified'
                      ? 'border-emerald-500 ring-2 ring-emerald-500/30 shadow-sm'
                      : 'border-emerald-200/70 dark:border-emerald-900/60 hover:border-emerald-400/80'
                  }`}
                >
                  <div className="font-medium text-emerald-700 dark:text-emerald-300 print:text-emerald-900">
                    {getVerdictDisplay('verified', lang).label}
                  </div>
                  <div
                    className="text-2xl font-bold font-mono tabular-nums text-emerald-800 dark:text-emerald-200 print:text-slate-950 mt-1"
                    data-testid="count-verified"
                  >
                    {counts.verified}
                  </div>
                </button>
                <button
                  type="button"
                  data-testid="shared-filter-tile-metadata_error"
                  aria-pressed={activeFilter === 'metadata_error'}
                  onClick={() => toggleFilterTile('metadata_error')}
                  className={`text-left p-3 rounded-xl bg-amber-50/70 dark:bg-amber-950/40 border transition-all cursor-pointer touch-manipulation print:bg-white print:border-slate-300 ${
                    activeFilter === 'metadata_error'
                      ? 'border-amber-500 ring-2 ring-amber-500/30 shadow-sm'
                      : 'border-amber-200/70 dark:border-amber-900/60 hover:border-amber-400/80'
                  }`}
                >
                  <div className="font-medium text-amber-700 dark:text-amber-300 print:text-amber-900">
                    {getVerdictDisplay('metadata_error', lang).label}
                  </div>
                  <div
                    className="text-2xl font-bold font-mono tabular-nums text-amber-800 dark:text-amber-200 print:text-slate-950 mt-1"
                    data-testid="count-metadata-error"
                  >
                    {counts.metadata_error}
                  </div>
                </button>
                <button
                  type="button"
                  data-testid="shared-filter-tile-suspected_hallucination"
                  aria-pressed={activeFilter === 'suspected_hallucination'}
                  onClick={() => toggleFilterTile('suspected_hallucination')}
                  className={`text-left p-3 rounded-xl bg-red-50/70 dark:bg-red-950/40 border transition-all cursor-pointer touch-manipulation print:bg-white print:border-slate-300 ${
                    activeFilter === 'suspected_hallucination'
                      ? 'border-red-500 ring-2 ring-red-500/30 shadow-sm'
                      : 'border-red-200/70 dark:border-red-900/60 hover:border-red-400/80'
                  }`}
                >
                  <div className="font-medium text-red-700 dark:text-red-300 print:text-red-900">
                    {getVerdictDisplay('suspected_hallucination', lang).label}
                  </div>
                  <div
                    className="text-2xl font-bold font-mono tabular-nums text-red-800 dark:text-red-200 print:text-slate-950 mt-1"
                    data-testid="count-suspected"
                  >
                    {counts.suspected_hallucination}
                  </div>
                </button>
                <button
                  type="button"
                  data-testid="shared-filter-tile-unresolved"
                  aria-pressed={activeFilter === 'unresolved'}
                  onClick={() => toggleFilterTile('unresolved')}
                  className={`text-left p-3 rounded-xl bg-slate-50 dark:bg-slate-800/60 border transition-all cursor-pointer touch-manipulation print:bg-white print:border-slate-300 ${
                    activeFilter === 'unresolved'
                      ? 'border-slate-500 ring-2 ring-slate-500/30 shadow-sm'
                      : 'border-slate-200 dark:border-slate-800 hover:border-slate-400'
                  }`}
                >
                  <div className="font-medium text-slate-600 dark:text-slate-400 print:text-slate-700">
                    {getVerdictDisplay('unresolved', lang).label}
                  </div>
                  <div
                    className="text-2xl font-bold font-mono tabular-nums text-slate-800 dark:text-slate-200 print:text-slate-950 mt-1"
                    data-testid="count-unresolved"
                  >
                    {counts.unresolved}
                  </div>
                </button>
                {counts.resource > 0 && (
                  <button
                    type="button"
                    data-testid="shared-filter-tile-resource"
                    aria-pressed={activeFilter === 'resource'}
                    onClick={() => toggleFilterTile('resource')}
                    className={`col-span-2 text-left p-3 rounded-xl bg-violet-50/70 dark:bg-violet-950/40 border transition-all flex items-center justify-between cursor-pointer touch-manipulation print:bg-white print:border-slate-300 ${
                      activeFilter === 'resource'
                        ? 'border-violet-500 ring-2 ring-violet-500/30 shadow-sm'
                        : 'border-violet-200/70 dark:border-violet-900/60 hover:border-violet-400/80'
                    }`}
                  >
                    <div className="font-medium text-violet-700 dark:text-violet-300 print:text-violet-900">
                      {getVerdictDisplay('resource', lang).label}
                    </div>
                    <div
                      className="text-xl font-bold font-mono tabular-nums text-violet-800 dark:text-violet-200 print:text-slate-950"
                      data-testid="count-resource"
                    >
                      {counts.resource}
                    </div>
                  </button>
                )}
              </div>
            </div>

            <div
              data-testid="shared-report-disclaimer"
              className="mt-4 pt-3 border-t border-slate-100 dark:border-slate-800 print:border-slate-300 text-[11px] leading-relaxed text-slate-500 dark:text-slate-400 print:text-slate-600"
            >
              {conciseDisclaimer}
            </div>
          </section>
        </div>

        {/* Expandable Reference Verdicts List with 15s Interactive Reviewer Triage ([SHARE-09] / [W3.2]) */}
        <section className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-6 shadow-sm print:bg-white print:text-slate-950 print:border-slate-300 print:shadow-none">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
            <div className="flex items-center gap-2">
              <FileText className="h-5 w-5 text-primary shrink-0" />
              <h2 className="text-base font-bold text-slate-900 dark:text-white print:text-slate-950">
                {t('essay.citationVerificationResults')} ({report.verdicts.length})
              </h2>
            </div>

            {report.verdicts.length > 0 && (
              <div
                data-testid="shared-triage-toolbar"
                className="print:hidden flex flex-wrap items-center gap-2"
              >
                <div className="relative flex-1 sm:flex-initial min-w-[180px]">
                  <Search className="h-3.5 w-3.5 text-slate-400 absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
                  <input
                    type="search"
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    data-testid="shared-search-input"
                    aria-label={
                      lang === 'vi'
                        ? 'Tìm kiếm tài liệu tham khảo'
                        : 'Search references'
                    }
                    placeholder={
                      lang === 'vi'
                        ? 'Tìm tác giả, tiêu đề...'
                        : 'Search author, title...'
                    }
                    className="w-full sm:w-52 pl-8 pr-7 py-1.5 rounded-lg text-xs border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800/80 text-slate-900 dark:text-slate-100 placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-primary/40"
                  />
                  {searchQuery && (
                    <button
                      type="button"
                      onClick={() => setSearchQuery('')}
                      aria-label={lang === 'vi' ? 'Xóa từ khóa' : 'Clear search'}
                      className="absolute right-2 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-700 dark:hover:text-slate-200 cursor-pointer"
                    >
                      <X className="h-3.5 w-3.5" />
                    </button>
                  )}
                </div>

                <button
                  type="button"
                  data-testid="shared-needs-review-toggle"
                  aria-pressed={needsReviewFirst}
                  onClick={() => setNeedsReviewFirst((prev) => !prev)}
                  className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-medium border transition-colors cursor-pointer touch-manipulation ${
                    needsReviewFirst
                      ? 'bg-amber-50 dark:bg-amber-950/60 text-amber-800 dark:text-amber-200 border-amber-300 dark:border-amber-700'
                      : 'bg-white dark:bg-slate-800 text-slate-700 dark:text-slate-200 border-slate-200 dark:border-slate-700 hover:bg-slate-50 dark:hover:bg-slate-700'
                  }`}
                >
                  <Filter className="h-3.5 w-3.5 shrink-0" />
                  <span>
                    {lang === 'vi' ? 'Ưu tiên cần rà soát' : 'Needs Review First'}
                  </span>
                </button>

                <button
                  type="button"
                  data-testid="shared-expand-all-btn"
                  onClick={handleToggleExpandAll}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-medium border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-700 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-700 transition-colors cursor-pointer touch-manipulation"
                >
                  <ChevronsUpDown className="h-3.5 w-3.5 shrink-0" />
                  <span>
                    {allVisibleExpanded
                      ? lang === 'vi'
                        ? 'Thu gọn tất cả'
                        : 'Collapse All'
                      : lang === 'vi'
                        ? 'Mở rộng tất cả'
                        : 'Expand All'}
                  </span>
                </button>
              </div>
            )}
          </div>

          {(activeFilter !== 'all' || searchQuery.trim().length > 0) && report.verdicts.length > 0 && (
            <div className="print:hidden mb-3 flex items-center justify-between gap-2 flex-wrap text-xs text-slate-600 dark:text-slate-400 bg-slate-50 dark:bg-slate-800/50 border border-slate-200/80 dark:border-slate-800 rounded-xl px-3 py-2">
              <span data-testid="shared-filter-status">
                {lang === 'vi'
                  ? `Đang hiển thị ${visibleVerdicts.length} / ${report.verdicts.length} tài liệu tham khảo`
                  : `Showing ${visibleVerdicts.length} of ${report.verdicts.length} references`}
              </span>
              <button
                type="button"
                data-testid="shared-clear-filters-btn"
                onClick={() => {
                  setActiveFilter('all');
                  setSearchQuery('');
                }}
                className="inline-flex items-center gap-1 font-medium text-primary hover:underline cursor-pointer"
              >
                <X className="h-3 w-3" />
                {lang === 'vi' ? 'Xóa bộ lọc' : 'Clear filters'}
              </button>
            </div>
          )}

          {report.verdicts.length === 0 ? (
            <p className="text-sm text-slate-500 dark:text-slate-400 py-6 text-center">
              {t('sharedReport.noVerdicts')}
            </p>
          ) : visibleVerdicts.length === 0 ? (
            <div
              data-testid="shared-filter-empty"
              className="py-8 text-center space-y-2 text-sm text-slate-500 dark:text-slate-400"
            >
              <p>
                {lang === 'vi'
                  ? 'Không tìm thấy tài liệu tham khảo phù hợp với bộ lọc hiện tại.'
                  : 'No references match your current filter or search query.'}
              </p>
              <button
                type="button"
                onClick={() => {
                  setActiveFilter('all');
                  setSearchQuery('');
                }}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium bg-primary text-primary-foreground hover:bg-primary/90 cursor-pointer"
              >
                {lang === 'vi' ? 'Đặt lại bộ lọc' : 'Reset filters'}
              </button>
            </div>
          ) : (
            <div className="space-y-3">
              {visibleVerdicts.map(({ v, originalIdx }, idx) => {
                const isExpanded = Boolean(expandedIds[v.reference_id]);
                const panelId = `shared-verdict-panel-${v.reference_id || originalIdx}`;
                const normalizedLabel = normalizeVerdictKey(v.label);
                const matched =
                  v.matched_source ??
                  (v.matched_sources && v.matched_sources.length > 0
                    ? v.matched_sources[0]
                    : null);
                const observedWeb = extractObservedWebMeta(v);
                const rawUrlStatus = v.url_status ?? v.features?.url_status;
                const safeArchiveHref = toSafeWaybackUrl(
                  v.archive_url ?? v.features?.archive_url,
                );
                const hasArchiveFallback =
                  Boolean(safeArchiveHref || v.archive_url || v.features?.archive_url) ||
                  (v.triggered_rules ?? []).includes('R-WAYBACK-ARCHIVED');
                const urlStatus =
                  rawUrlStatus === 'archived_alive' ||
                  (hasArchiveFallback &&
                    rawUrlStatus !== 'alive' &&
                    rawUrlStatus !== 'restricted_alive')
                    ? 'archived_alive'
                    : rawUrlStatus === 'alive' ||
                        rawUrlStatus === 'restricted_alive' ||
                        rawUrlStatus === 'dead_link' ||
                        rawUrlStatus === 'fake_domain'
                      ? rawUrlStatus
                      : undefined;
                const isUrlContentMismatch = (v.triggered_rules ?? []).includes(
                  'R-URL-CONTENT-MISMATCH',
                );
                const isRetracted = Boolean(
                  v.is_retracted ||
                    v.retracted ||
                    (v.triggered_rules ?? []).includes('R-RETRACTED-PAPER'),
                );
                const isOverridden = Boolean(v.is_overridden);
                const markerLabel = getCitationMarkerLabel(v, originalIdx);
                const cleanedRawText = stripDuplicateMarkerPrefix(
                  v.raw_text || v.citation_raw || '',
                  markerLabel,
                );
                const localizedReason = localizeExplanation(v, lang);
                const matchedSourceDisplay = matched
                  ? getSourceDisplayName(
                      matched.source || 'scholarly_db',
                      lang,
                      {
                        triggered_rules: v.triggered_rules,
                        external_ids: matched.external_ids,
                        venue: matched.venue,
                        title: matched.title,
                      },
                    )
                  : '';
                const showGoogleScholarFallback =
                  !matched &&
                  (normalizedLabel === 'suspected_hallucination' ||
                    normalizedLabel === 'unresolved');
                const scholarQuery = cleanedRawText.trim().slice(0, 180);

                return (
                  <div
                    key={v.reference_id || originalIdx}
                    data-testid={`shared-verdict-row-${idx}`}
                    className="rounded-xl border border-slate-200 dark:border-slate-800 print:border-slate-300 print:bg-white print:text-slate-950 print:break-inside-avoid print-break-avoid overflow-hidden transition-colors"
                  >
                    <button
                      type="button"
                      onClick={() => toggleExpand(v.reference_id)}
                      aria-expanded={isExpanded}
                      aria-controls={panelId}
                      className="w-full text-left p-4 flex items-start justify-between gap-4 hover:bg-slate-50 dark:hover:bg-slate-800/50 print:hover:bg-white transition-colors cursor-pointer touch-manipulation"
                    >
                      <div className="space-y-1.5 flex-1 min-w-0">
                        <div className="flex items-center gap-2 flex-wrap">
                          <span className="font-mono text-xs font-bold text-slate-500 dark:text-slate-400 print:text-slate-700">
                            {markerLabel}
                          </span>
                          {renderVerdictBadge(v.label, v.triggered_rules)}
                          {isRetracted && (
                            <span
                              data-testid={`shared-retracted-badge-${idx}`}
                              className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold bg-rose-100 dark:bg-rose-950/80 text-rose-800 dark:text-rose-200 border border-rose-300 dark:border-rose-800"
                            >
                              <AlertTriangle className="h-3 w-3 shrink-0" />
                              {lang === 'vi' ? 'Bài báo đã bị rút lại' : 'Retracted Paper'}
                            </span>
                          )}
                          {isOverridden && (
                            <span
                              data-testid={`shared-overridden-badge-${idx}`}
                              title={
                                v.overridden_at
                                  ? formatLocalizedDateTime(v.overridden_at, lang)
                                  : undefined
                              }
                              className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold bg-sky-50 dark:bg-sky-950/70 text-sky-700 dark:text-sky-300 border border-sky-200 dark:border-sky-800"
                            >
                              <UserCheck className="h-3 w-3 shrink-0" />
                              {lang === 'vi'
                                ? 'Đã cập nhật bởi giảng viên'
                                : 'Updated by reviewer'}
                            </span>
                          )}
                          {urlStatus && (
                            <span
                              data-testid={`shared-url-status-${idx}`}
                              className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold border ${
                                isUrlContentMismatch
                                  ? 'bg-amber-50 dark:bg-amber-950/70 text-amber-700 dark:text-amber-300 border-amber-200 dark:border-amber-800'
                                  : urlStatus === 'alive'
                                    ? 'bg-emerald-50 dark:bg-emerald-950/70 text-emerald-700 dark:text-emerald-300 border-emerald-200 dark:border-emerald-800'
                                    : urlStatus === 'restricted_alive'
                                      ? 'bg-sky-50 dark:bg-sky-950/70 text-sky-700 dark:text-sky-300 border-sky-200 dark:border-sky-800'
                                      : urlStatus === 'archived_alive'
                                        ? 'bg-indigo-50 dark:bg-indigo-950/70 text-indigo-700 dark:text-indigo-300 border-indigo-200 dark:border-indigo-800'
                                        : 'bg-red-50 dark:bg-red-950/70 text-red-700 dark:text-red-300 border-red-200 dark:border-red-800'
                              }`}
                            >
                              {isUrlContentMismatch
                                ? lang === 'vi'
                                  ? '⚠ Trang web không khớp tiêu đề'
                                  : '⚠ Page does not match title'
                                : urlStatus === 'alive'
                                  ? lang === 'vi'
                                    ? '✓ Liên kết hoạt động'
                                    : '✓ Link active'
                                  : urlStatus === 'restricted_alive'
                                    ? lang === 'vi'
                                      ? '🔒 Yêu cầu đăng nhập / trả phí'
                                      : '🔒 Paywalled / login required'
                                    : urlStatus === 'archived_alive'
                                      ? lang === 'vi'
                                        ? 'Bản lưu trữ web'
                                        : 'Web Archive'
                                      : urlStatus === 'dead_link'
                                        ? lang === 'vi'
                                          ? '✕ Đường dẫn không mở được'
                                          : '✕ Broken link'
                                        : lang === 'vi'
                                          ? '✕ Tên miền không tồn tại'
                                          : '✕ Unreachable domain'}
                            </span>
                          )}
                          {(() => {
                            const extF = v.features as
                              | (NonNullable<SharedVerdictItem['features']> & {
                                  cross_lingual_detected?: boolean;
                                  cross_lingual_alignment?: boolean | number;
                                  cross_lingual_title_detected?: boolean;
                                  cross_lingual_title_sim?: number;
                                  title_sim_semantic?: number;
                                })
                              | undefined;
                            const isCrossLingual =
                              Boolean(extF?.cross_lingual_detected) ||
                              Boolean(extF?.cross_lingual_alignment) ||
                              Boolean(extF?.cross_lingual_title_detected) ||
                              (extF?.cross_lingual_title_sim ?? 0) >= 0.5 ||
                              (v.triggered_rules ?? []).some(
                                (r) =>
                                  r === 'R-CROSS-LINGUAL-ALIGNMENT' ||
                                  r === 'R-CROSS-LINGUAL-TITLE-MATCH',
                              );
                            if (!isCrossLingual) return null;
                            const crossSim = Math.max(
                              extF?.cross_lingual_title_sim ?? 0,
                              extF?.title_sim_semantic ?? 0,
                            );
                            return (
                              <span
                                data-testid={`shared-cross-lingual-badge-${idx}`}
                                className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold bg-teal-50 dark:bg-teal-950/70 text-teal-800 dark:text-teal-300 border border-teal-200 dark:border-teal-800"
                              >
                                {lang === 'vi'
                                  ? 'Khớp bản gốc tiếng Anh'
                                  : 'VI ↔ EN Match'}
                                {crossSim > 0 ? ` · ${Math.round(crossSim * 100)}%` : ''}
                              </span>
                            );
                          })()}
                          {normalizedLabel === 'suspected_hallucination' ||
                          normalizedLabel === 'unresolved' ? (
                            <span
                              data-testid={`shared-manual-check-hint-${idx}`}
                              className="text-xs font-medium text-slate-500 dark:text-slate-400 print:text-slate-600"
                            >
                              {lang === 'vi'
                                ? 'Cần kiểm tra thủ công'
                                : 'Manual check recommended'}
                            </span>
                          ) : (
                            <span className="font-mono tabular-nums text-xs text-slate-500 dark:text-slate-400 print:text-slate-600">
                              {lang === 'vi'
                                ? `Độ khớp: ${(Number(v.confidence || 0) * 100).toFixed(0)}%`
                                : `${(Number(v.confidence || 0) * 100).toFixed(0)}% match`}
                            </span>
                          )}
                        </div>
                        <p className="text-sm text-slate-900 dark:text-slate-100 print:text-slate-950 font-medium break-words">
                          {cleanedRawText}
                        </p>
                      </div>
                      <span className="text-slate-400 mt-1 shrink-0 print:hidden">
                        {isExpanded ? (
                          <ChevronUp className="h-4 w-4" />
                        ) : (
                          <ChevronDown className="h-4 w-4" />
                        )}
                      </span>
                    </button>

                    {/* Always mounted with `hidden print:block` when collapsed so full report prints ([SHARE-03]) */}
                    <div
                      id={panelId}
                      data-testid={`shared-verdict-panel-${idx}`}
                      className={`${
                        isExpanded ? 'block' : 'hidden print:block'
                      } px-4 pb-4 pt-2 border-t border-slate-100 dark:border-slate-800/80 print:border-slate-200 bg-slate-50/50 dark:bg-slate-900/50 print:bg-white space-y-2.5 text-xs`}
                    >
                      {localizedReason && (
                        <div>
                          <span className="font-semibold text-slate-600 dark:text-slate-300 print:text-slate-700">
                            {lang === 'vi' ? 'Giải thích kết quả' : 'Verification Details'}:{' '}
                          </span>
                          <span className="text-slate-700 dark:text-slate-300 print:text-slate-900">
                            {localizedReason}
                          </span>
                        </div>
                      )}
                      {v.triggered_rules && v.triggered_rules.length > 0 && (
                        <div className="flex items-center gap-1.5 flex-wrap">
                          <span className="font-semibold text-slate-600 dark:text-slate-300 print:text-slate-700">
                            {lang === 'vi' ? 'Tiêu chí kiểm tra' : 'Verification Checks'}:
                          </span>
                          {v.triggered_rules.map((r) => (
                            <span
                              key={r}
                              className="px-2 py-0.5 rounded bg-indigo-50 dark:bg-indigo-950/80 text-indigo-700 dark:text-indigo-300 print:bg-slate-100 print:text-slate-800 text-[11px] font-medium"
                            >
                              {getRuleDisplayName(r, lang)}
                            </span>
                          ))}
                        </div>
                      )}
                      {safeArchiveHref && urlStatus === 'archived_alive' && (
                        <div>
                          <a
                            href={safeArchiveHref}
                            target="_blank"
                            rel="noopener noreferrer"
                            data-testid={`shared-archive-link-${idx}`}
                            className="inline-flex items-center gap-1 font-medium text-indigo-600 dark:text-indigo-400 hover:underline"
                          >
                            {lang === 'vi'
                              ? 'Mở bản lưu trữ web (Wayback Machine)'
                              : 'Open archived snapshot (Wayback Machine)'}
                            <ExternalLink className="h-3 w-3" />
                          </a>
                        </div>
                      )}
                      {matched && (() => {
                        const isUnconfirmedCandidate =
                          normalizedLabel === 'suspected_hallucination' ||
                          normalizedLabel === 'unresolved' ||
                          (v.triggered_rules ?? []).includes('R-INCOMPLETE-METADATA');
                        return (
                          <div
                            className={`p-3 rounded-lg bg-white dark:bg-slate-800 print:bg-white border space-y-1 ${
                              isUnconfirmedCandidate
                                ? 'border-amber-200 dark:border-amber-800/80 print:border-amber-400'
                                : 'border-slate-200/80 dark:border-slate-700 print:border-slate-300'
                            }`}
                          >
                            <div
                              data-testid={`shared-matched-source-header-${idx}`}
                              className={`font-semibold flex items-center justify-between gap-2 flex-wrap ${
                                isUnconfirmedCandidate
                                  ? 'text-amber-700 dark:text-amber-300 print:text-amber-900'
                                  : 'text-emerald-700 dark:text-emerald-300 print:text-emerald-900'
                              }`}
                            >
                              <span>
                                {isUnconfirmedCandidate
                                  ? lang === 'vi'
                                    ? 'Tài liệu gần giống (chưa đủ khớp)'
                                    : 'Similar work (not a confirmed match)'
                                  : t('sharedReport.matchedSourceLabel')}
                                : {matchedSourceDisplay}
                              </span>
                              {(() => {
                                const safeMatchedHref =
                                  toSafeWaybackUrl(matched.url) ??
                                  toSafeDoiHref(matched.doi);
                                if (!safeMatchedHref) return null;
                                return (
                                  <a
                                    href={safeMatchedHref}
                                    target="_blank"
                                    rel="noopener noreferrer"
                                    className="inline-flex items-center gap-1 text-indigo-600 dark:text-indigo-400 hover:underline"
                                  >
                                    {t('sharedReport.viewSourceLink')}{' '}
                                    <ExternalLink className="h-3 w-3" />
                                  </a>
                                );
                              })()}
                            </div>
                            {matched.title && (
                              <div className="text-slate-800 dark:text-slate-200 print:text-slate-950 font-medium">
                                {matched.title}
                              </div>
                            )}
                            <div className="text-slate-500 dark:text-slate-400 print:text-slate-700 font-mono text-[11px]">
                              {[
                                matched.authors?.join(', '),
                                matched.year,
                                matched.venue,
                                matched.doi ? `DOI: ${matched.doi}` : null,
                              ]
                                .filter(Boolean)
                                .join(' · ')}
                            </div>
                          </div>
                        );
                      })()}
                      {!matched && observedWeb && (
                        <div
                          data-testid={`shared-observed-web-meta-${idx}`}
                          className={`p-3 rounded-lg bg-white dark:bg-slate-800 print:bg-white border space-y-1 ${
                            isUrlContentMismatch
                              ? 'border-amber-200 dark:border-amber-800/80 print:border-amber-400'
                              : 'border-slate-200/80 dark:border-slate-700 print:border-slate-300'
                          }`}
                        >
                          <div
                            className={`font-mono font-semibold flex items-center justify-between gap-2 flex-wrap ${
                              isUrlContentMismatch
                                ? 'text-amber-700 dark:text-amber-300 print:text-amber-900'
                                : 'text-sky-700 dark:text-sky-300 print:text-sky-900'
                            }`}
                          >
                            <span>
                              {getSourceDisplayName(
                                observedWeb.isArchived
                                  ? 'wayback_html_meta'
                                  : 'web_html_meta',
                                lang,
                              )}
                            </span>
                            {(() => {
                              const safeObservedHref =
                                toSafeWaybackUrl(observedWeb.url) ??
                                safeArchiveHref ??
                                toSafeExternalHref(v.cited_url);
                              if (!safeObservedHref) return null;
                              return (
                                <a
                                  href={safeObservedHref}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  className="inline-flex items-center gap-1 text-indigo-600 dark:text-indigo-400 hover:underline"
                                >
                                  {t('sharedReport.viewSourceLink')}{' '}
                                  <ExternalLink className="h-3 w-3" />
                                </a>
                              );
                            })()}
                          </div>
                          {observedWeb.title && (
                            <div className="text-slate-800 dark:text-slate-200 print:text-slate-950 font-medium">
                              {observedWeb.title}
                            </div>
                          )}
                          <div className="text-slate-500 dark:text-slate-400 print:text-slate-700 font-mono text-[11px]">
                            {[
                              observedWeb.authors?.join(', '),
                              observedWeb.year,
                              observedWeb.venue,
                              observedWeb.doi
                                ? `DOI: ${observedWeb.doi}`
                                : null,
                            ]
                              .filter(Boolean)
                              .join(' · ')}
                          </div>
                        </div>
                      )}
                      {showGoogleScholarFallback && scholarQuery && (
                        <div className="pt-1 print:hidden">
                          <a
                            href={`https://scholar.google.com/scholar?q=${encodeURIComponent(scholarQuery)}`}
                            target="_blank"
                            rel="noopener noreferrer"
                            data-testid={`shared-google-scholar-${idx}`}
                            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-indigo-600 dark:text-indigo-400 hover:bg-indigo-50 dark:hover:bg-indigo-950/40 font-medium transition-colors"
                          >
                            <Search className="h-3 w-3" />
                            {lang === 'vi'
                              ? 'Tìm thử trên Google Scholar'
                              : 'Search on Google Scholar'}
                            <ExternalLink className="h-3 w-3" />
                          </a>
                        </div>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </section>
      </main>
    </div>
  );
}
