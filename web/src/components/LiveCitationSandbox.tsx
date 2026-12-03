import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import {
  api,
  type ApiError,
  type MatchedSource,
  type SandboxAclPaperItem,
  type SandboxInstantVerdictItem,
  type SandboxInstantVerifyResponse,
  type ValidationLabel,
  type Verdict,
} from '@/api/client';
import { useAuth } from '@/contexts/AuthContext';
import { useToast } from '@/contexts/ToastContext';
import { useVerificationProgress } from '@/contexts/VerificationProgressContext';
import { UpgradeModal } from '@/components/UpgradeModal';
import { DecisionSupportBanner } from '@/components/DecisionSupportBanner';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { CardResize, IconSwap, TextMorph } from '@/components/ui/transitions';
import {
  m,
  AnimatePresence,
  TRANSITION_ENTER,
  TRANSITION_EXIT,
} from '@/components/ui/motion-primitives';
import {
  formatUserError,
  getMappingStatusDisplay,
  getVerdictDisplay,
  normalizeMappingStatusKey,
  normalizeVerdictKey,
  resolveAcademicLang,
  sanitizeReasoningForDisplay,
} from '@/lib/academicTaxonomy';
import {
  extractObservedWebMeta,
  getCitationMarkerLabel,
  getRuleDisplayName,
  getSourceDisplayName,
  getVerdictExplanation,
  isLegalStatuteVerdict,
} from '@/lib/verdictExplanation';
import {
  Sparkles,
  Shuffle,
  FileText,
  Download,
  Zap,
  CheckCircle2,
  AlertTriangle,
  XCircle,
  HelpCircle,
  RotateCcw,
  Wand2,
  Loader2,
  Link2,
  Scale,
  BookOpen,
  Copy,
  Check,
  ChevronDown,
  Clock,
  ExternalLink,
  Eraser,
  LogIn,
  MessageSquareQuote,
  ArrowRight,
} from 'lucide-react';

interface LiveCitationSandboxProps {
  lang?: 'vi' | 'en';
  defaultMode?: 'raw_paste' | 'acl_studio';
}

const GUEST_MAX_CHARS = 1500;
const GUEST_MAX_ENTRIES = 3;

const GUEST_DEFAULT_SAMPLE =
  'Vaswani, A., Shazeer, N., & Parmar, N. (2017). Attention Is All You Need. Advances in Neural Information Processing Systems (NeurIPS). https://doi.org/10.48550/arXiv.1706.03762';

const DEFAULT_RAW_REFS_SAMPLE = `Vaswani, A., Shazeer, N., & Parmar, N. (2017). Attention Is All You Need. Advances in Neural Information Processing Systems (NeurIPS). https://doi.org/10.48550/arXiv.1706.03762\nDevlin, J., Chang, M., Lee, K., & Toutanova, K. (2022). BERT: Pre-training of Deep Bidirectional Transformers for Language Understanding. NAACL-HLT. https://doi.org/10.18653/v1/N19-1423\nSmith, J., & Nguyen, T. (2024). Autonomous Quantum Hyper-Graph Transformers for Zero-Shot Reasoning. Journal of Imaginary AI Research. https://doi.org/10.9999/fake.hallucination.2024`;

const CURATED_SANDBOX_EXAMPLES: ReadonlyArray<{
  id: 'classic_doi' | 'hallucination' | 'metadata_error' | 'vn_legal';
  labelEn: string;
  labelVi: string;
  descEn: string;
  descVi: string;
  text: string;
}> = [
  {
    id: 'classic_doi',
    labelEn: 'Classic DOI (Verified)',
    labelVi: 'DOI kinh điển (Đã xác minh)',
    descEn: 'Vaswani et al. (2017) · NeurIPS',
    descVi: 'Vaswani et al. (2017) · NeurIPS',
    text: 'Vaswani, A., Shazeer, N., & Parmar, N. (2017). Attention Is All You Need. Advances in Neural Information Processing Systems (NeurIPS). https://doi.org/10.48550/arXiv.1706.03762',
  },
  {
    id: 'hallucination',
    labelEn: 'Hallucination (Source Not Found)',
    labelVi: 'Trích dẫn bịa đặt (Không tìm thấy)',
    descEn: 'Fabricated study & unregistered 10.9999 DOI',
    descVi: 'Bài báo hư cấu & mã DOI 10.9999 không tồn tại',
    text: 'Smith, J., & Nguyen, T. (2024). Autonomous Quantum Hyper-Graph Transformers for Zero-Shot Reasoning. Journal of Imaginary AI Research. https://doi.org/10.9999/fake.hallucination.2024',
  },
  {
    id: 'metadata_error',
    labelEn: 'Metadata Error (Wrong Year)',
    labelVi: 'Sai thông tin (Lệch năm 2022 → 2019)',
    descEn: 'Devlin et al. BERT cited as 2022 instead of 2019',
    descVi: 'Devlin et al. BERT ghi năm 2022 thay vì 2019',
    text: 'Devlin, J., Chang, M., Lee, K., & Toutanova, K. (2022). BERT: Pre-training of Deep Bidirectional Transformers for Language Understanding. NAACL-HLT. https://doi.org/10.18653/v1/N19-1423',
  },
  {
    id: 'vn_legal',
    labelEn: 'VN Legal Statute (Education Law)',
    labelVi: 'Văn bản Pháp luật VN (Luật Giáo dục)',
    descEn: 'National Assembly Law No. 43/2019/QH14',
    descVi: 'Quốc hội (2019) · Luật Giáo dục 43/2019/QH14',
    text: 'Quốc hội nước Cộng hòa xã hội chủ nghĩa Việt Nam (2019). Luật Giáo dục số 43/2019/QH14 ban hành ngày 14/06/2019.',
  },
];

const VENUE_ACRONYM_MAP: ReadonlyArray<[RegExp, string]> = [
  [/\bemnlp\b/gi, 'EMNLP'],
  [/\bneurips\b/gi, 'NeurIPS'],
  [/\bnips\b/gi, 'NeurIPS'],
  [/\bnaacl\b/gi, 'NAACL'],
  [/\biclr\b/gi, 'ICLR'],
  [/\bicml\b/gi, 'ICML'],
  [/\bcvpr\b/gi, 'CVPR'],
  [/\biccv\b/gi, 'ICCV'],
  [/\beccv\b/gi, 'ECCV'],
  [/\baaai\b/gi, 'AAAI'],
  [/\bacl\b/gi, 'ACL'],
  [/\bieee\b/gi, 'IEEE'],
  [/\bsigir\b/gi, 'SIGIR'],
  [/\bkdd\b/gi, 'KDD'],
  [/\bcoling\b/gi, 'COLING'],
];

function normalizeVenueDisplay(venue: string | null | undefined): string | null {
  if (!venue || !venue.trim()) return null;
  let normalized = venue.trim();
  for (const [pattern, replacement] of VENUE_ACRONYM_MAP) {
    normalized = normalized.replace(pattern, replacement);
  }
  return normalized;
}

function estimateGuestCitationCount(rawText: string): number {
  const trimmed = rawText.trim();
  if (!trimmed) return 0;
  // BibTeX entries
  const bibMatches = trimmed.match(/@[a-zA-Z]+\s*\{/g);
  if (bibMatches && bibMatches.length > 0) {
    return bibMatches.length;
  }
  // RIS entries
  const risMatches = trimmed.match(/^TY\s+-/gm);
  if (risMatches && risMatches.length > 0) {
    return risMatches.length;
  }
  const paragraphs = trimmed
    .split(/\n\s*\n/)
    .map((p) => p.trim())
    .filter(Boolean);
  const nonEmptyLines = trimmed
    .split(/\r?\n/)
    .map((ln) => ln.trim())
    .filter(Boolean);
  const numberedLines = nonEmptyLines.filter((ln) =>
    /^(?:\[\d+[a-z]?\]|\d+[.)]\s+)/i.test(ln),
  ).length;
  const yearOrDoiLines = nonEmptyLines.filter((ln) =>
    /(?:\(\s*(?:19|20)\d{2}[a-z]?\s*\)|10\.\d{4,9}\/|https?:\/\/|arXiv:\d{4}\.\d{4,5})/i.test(ln),
  ).length;
  return Math.max(1, paragraphs.length, numberedLines, yearOrDoiLines);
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

async function copyTextSafely(text: string): Promise<boolean> {
  if (!text) return false;
  if (typeof navigator !== 'undefined' && navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch {
      // Fall through to execCommand fallback (e.g. Zalo WebView / NotAllowedError)
    }
  }
  if (typeof document === 'undefined') return false;
  let textarea: HTMLTextAreaElement | null = null;
  try {
    textarea = document.createElement('textarea');
    textarea.value = text;
    textarea.setAttribute('readonly', '');
    textarea.style.position = 'fixed';
    textarea.style.top = '-9999px';
    textarea.style.left = '-9999px';
    textarea.style.opacity = '0';
    document.body.appendChild(textarea);
    textarea.focus();
    textarea.select();
    const ok = typeof document.execCommand === 'function' && document.execCommand('copy');
    return Boolean(ok);
  } catch {
    return false;
  } finally {
    if (textarea && textarea.parentNode) {
      textarea.parentNode.removeChild(textarea);
    }
  }
}

function resolveSafeExternalSourceUrl(source: MatchedSource | null | undefined): {
  href: string;
  label: string;
} | null {
  if (!source) return null;
  const rawDoi = source.doi?.trim();
  if (rawDoi) {
    const cleanDoi = rawDoi.replace(/^https?:\/\/(?:dx\.)?doi\.org\//i, '').trim();
    if (cleanDoi && /^10\.\d{4,9}\/\S+$/i.test(cleanDoi)) {
      return {
        href: `https://doi.org/${cleanDoi}`,
        label: `doi.org/${cleanDoi}`,
      };
    }
  }
  const rawUrl = source.url?.trim();
  if (rawUrl && /^https?:\/\//i.test(rawUrl)) {
    try {
      const parsed = new URL(rawUrl);
      if (parsed.protocol === 'https:' || parsed.protocol === 'http:') {
        return {
          href: parsed.toString(),
          label: parsed.hostname.replace(/^www\./, ''),
        };
      }
    } catch {
      return null;
    }
  }
  return null;
}

function buildFallbackApaFromSource(source: MatchedSource | null | undefined): string | null {
  if (!source?.title) return null;
  const authors = source.authors?.length
    ? source.authors.slice(0, 6).join(', ') + (source.authors.length > 6 ? ', et al.' : '')
    : null;
  const year = source.year ? `(${source.year})` : '(n.d.)';
  const venue = normalizeVenueDisplay(source.venue);
  const doiLink = resolveSafeExternalSourceUrl(source);
  const parts = [
    authors ? `${authors} ${year}.` : `${year}.`,
    `${source.title.replace(/\.$/, '')}.`,
    venue ? `${venue.replace(/\.$/, '')}.` : null,
    doiLink ? doiLink.href : null,
  ].filter(Boolean);
  return parts.join(' ');
}

function buildFallbackBibtexFromSource(
  source: MatchedSource | null | undefined,
  idx: number,
): string | null {
  if (!source?.title) return null;
  const firstAuthor = (source.authors?.[0] || 'ref')
    .split(/[\s,]+/)[0]
    .replace(/[^a-zA-Z0-9]/g, '')
    .toLowerCase();
  const yr = String(source.year || 'nd').replace(/[^0-9a-z]/gi, '');
  const key = `${firstAuthor || 'ref'}${yr}_${idx}`;
  const lines = [
    `@article{${key},`,
    `  title = {${source.title}},`,
    source.authors?.length ? `  author = {${source.authors.join(' and ')}},` : null,
    source.year ? `  year = {${source.year}},` : null,
    source.venue ? `  journal = {${normalizeVenueDisplay(source.venue) ?? source.venue}},` : null,
    source.doi
      ? `  doi = {${source.doi.replace(/^https?:\/\/(?:dx\.)?doi\.org\//i, '')}},`
      : null,
    '}',
  ].filter(Boolean);
  return lines.join('\n');
}

function buildFieldDiffPills(
  item: SandboxInstantVerdictItem,
  primarySource: MatchedSource | null,
  lang: 'vi' | 'en',
): string[] {
  const isVi = lang === 'vi';
  const fields = item.mismatched_fields ?? [];
  if (fields.length === 0) return [];
  const pills: string[] = [];
  const seen = new Set<string>();

  for (const rawField of fields) {
    const field = rawField.toLowerCase().trim();
    if (!field || seen.has(field)) continue;
    seen.add(field);

    if (field === 'year') {
      const citedYr = item.cited_year ? String(item.cited_year).trim() : '';
      const canonYr = primarySource?.year ? String(primarySource.year).trim() : '';
      if (citedYr && canonYr && citedYr !== canonYr) {
        pills.push(`${isVi ? 'Năm' : 'Year'}: ${citedYr} → ${canonYr}`);
      } else if (!citedYr && canonYr) {
        pills.push(`${isVi ? 'Thiếu năm' : 'Missing year'} → ${canonYr}`);
      } else {
        pills.push(isVi ? 'Lệch năm xuất bản' : 'Year mismatch');
      }
    } else if (field === 'venue' || field === 'journal') {
      const citedVenue = normalizeVenueDisplay(item.cited_venue);
      const canonVenue = normalizeVenueDisplay(primarySource?.venue);
      if (citedVenue && canonVenue && citedVenue.toLowerCase() !== canonVenue.toLowerCase()) {
        const shortCited = citedVenue.length > 26 ? `${citedVenue.slice(0, 24)}…` : citedVenue;
        const shortCanon = canonVenue.length > 26 ? `${canonVenue.slice(0, 24)}…` : canonVenue;
        pills.push(`${isVi ? 'Nơi công bố' : 'Venue'}: ${shortCited} → ${shortCanon}`);
      } else {
        pills.push(isVi ? 'Lệch nơi công bố' : 'Venue mismatch');
      }
    } else if (field === 'author' || field === 'authors') {
      const citedAuth = item.cited_authors?.[0]?.trim();
      const canonAuth = primarySource?.authors?.[0]?.trim();
      if (citedAuth && canonAuth && citedAuth.toLowerCase() !== canonAuth.toLowerCase()) {
        pills.push(`${isVi ? 'Tác giả' : 'Author'}: ${citedAuth} → ${canonAuth}`);
      } else {
        pills.push(isVi ? 'Lệch tên tác giả' : 'Author mismatch');
      }
    } else if (field === 'title') {
      const citedTitle = item.cited_title?.trim() ?? '';
      const canonTitle = primarySource?.title?.trim() ?? '';
      if (
        citedTitle &&
        canonTitle &&
        canonTitle.toLowerCase().startsWith(citedTitle.toLowerCase()) &&
        canonTitle.length > citedTitle.length + 3
      ) {
        pills.push(isVi ? 'Tiêu đề thiếu phần phụ đề' : 'Title missing subtitle');
      } else {
        pills.push(isVi ? 'Lệch tiêu đề' : 'Title mismatch');
      }
    } else if (field === 'doi') {
      pills.push(isVi ? 'Lệch mã DOI' : 'DOI mismatch');
    } else if (field === 'content') {
      pills.push(isVi ? 'Nội dung trích dẫn chưa khớp' : 'Cited claim mismatch');
    } else {
      pills.push(`${isVi ? 'Kiểm tra' : 'Check'}: ${rawField}`);
    }
  }
  return pills;
}

function localizeMappingNote(note: string | null | undefined, lang: 'vi' | 'en'): string {
  const trimmed = (note ?? '').trim();
  if (!trimmed || lang !== 'vi') return trimmed;
  if (/^matched\b/i.test(trimmed)) return 'Khớp giữa trích dẫn trong bài và danh mục';
  if (/uncited/i.test(trimmed)) return 'Có trong danh mục nhưng chưa trích dẫn trong bài';
  if (/orphan|missing reference/i.test(trimmed)) return 'Có trong bài nhưng thiếu ở danh mục tham khảo';
  if (/year mismatch/i.test(trimmed)) return 'Lệch năm giữa trích dẫn trong bài và danh mục';
  return trimmed;
}

type SandboxVerdictWithStance = SandboxInstantVerdictItem & {
  stance_label?: string | null;
  best_evidence_sentence?: string | null;
  abstract_context_sim?: number | null;
};

function getStanceDisplay(stanceRaw: string | null | undefined, lang: 'vi' | 'en') {
  const key = (stanceRaw ?? '').toLowerCase().trim();
  if (!key) return null;
  const isVi = lang === 'vi';
  if (key.includes('contradict') || key.includes('refute') || key.includes('oppose')) {
    return {
      label: isVi ? 'Mâu thuẫn với bài gốc' : 'Contradicts abstract',
      className:
        'bg-red-50 text-red-700 border-red-200 dark:bg-red-950/60 dark:text-red-300 dark:border-red-800',
    };
  }
  if (key.includes('support') || key.includes('entail') || key.includes('align')) {
    return {
      label: isVi ? 'Hỗ trợ nhận định' : 'Supports claim',
      className:
        'bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-950/60 dark:text-emerald-300 dark:border-emerald-800',
    };
  }
  return {
    label: isVi ? 'Trung lập / liên quan ngữ cảnh' : 'Neutral / contextual',
    className:
      'bg-slate-100 text-slate-700 border-slate-200 dark:bg-slate-800 dark:text-slate-300 dark:border-slate-700',
  };
}

const RAW_BACKEND_METRIC_RE =
  /\b(?:author_jaccard|fuzzy_title_sim|title_sim|author_sim|year_distance|provenance\s+penalty)\b|\[Neural:|Suspected\s+AI-hallucinated/i;

function formatSandboxExplanation(
  rawText: string | null | undefined,
  verdict: Verdict,
  lang: 'vi' | 'en',
): string {
  const sanitized = sanitizeReasoningForDisplay(rawText, lang)
    .replace(/\b(?:author_jaccard|fuzzy_title_sim|title_sim|author_sim)\s*=\s*[0-9.]+/gi, '')
    .replace(/\bprovenance\s+penalty\b[^.;]*/gi, '')
    .replace(/\bSuspected\s+AI-hallucinated\b/gi, lang === 'vi' ? 'Không tìm thấy nguồn gốc' : 'Source not found')
    .replace(/\s{2,}/g, ' ')
    .trim();

  if (!sanitized || RAW_BACKEND_METRIC_RE.test(sanitized)) {
    return getVerdictExplanation(verdict, lang);
  }
  return sanitized;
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

  const [mode, setMode] = useState<'acl_studio' | 'raw_paste'>(
    isAuthenticated ? defaultMode : 'raw_paste',
  );
  const effectiveMode: 'acl_studio' | 'raw_paste' = isAuthenticated ? mode : 'raw_paste';

  const [sampleCount, setSampleCount] = useState<number>(12);
  const [style, setStyle] = useState<'apa' | 'ieee'>('apa');
  const [manuscriptTitle, setManuscriptTitle] = useState<string>(
    isVi
      ? 'Bài mẫu: Tác động của chuyển đổi số đến năng suất doanh nghiệp vừa và nhỏ'
      : 'Sample Study: Digital Transformation and Performance Across Small Enterprises',
  );
  const [items, setItems] = useState<SandboxAclPaperItem[]>([]);
  const [loadingSample, setLoadingSample] = useState(false);
  const [generatingPdf, setGeneratingPdf] = useState(false);
  const [downloadingPdf, setDownloadingPdf] = useState(false);
  const [verifyingInstant, setVerifyingInstant] = useState(false);
  const verifyingRef = useRef(false);
  const [instantResult, setInstantResult] = useState<SandboxInstantVerifyResponse | null>(null);
  const [rawRefsText, setRawRefsText] = useState<string>(
    isAuthenticated ? DEFAULT_RAW_REFS_SAMPLE : GUEST_DEFAULT_SAMPLE,
  );
  const [lastVerifiedText, setLastVerifiedText] = useState<string | null>(null);
  const [isResultStale, setIsResultStale] = useState(false);
  const [expandedTechCards, setExpandedTechCards] = useState<Record<string, boolean>>({});
  const [copiedBibtex, setCopiedBibtex] = useState(false);
  const [copiedCardKeys, setCopiedCardKeys] = useState<Record<string, 'apa' | 'bibtex' | null>>({});

  // Collapsed optional "Check Claim vs. Abstract" toggle (authenticated only — #61 consensus)
  const [showClaimContext, setShowClaimContext] = useState(false);
  const [claimContext, setClaimContext] = useState('');

  // Curated "Try example ▾" dropdown state (#61 consensus)
  const [exampleMenuOpen, setExampleMenuOpen] = useState(false);
  const exampleMenuRef = useRef<HTMLDivElement>(null);

  // Campus-NAT-aware 429 countdown & retry banner (Decision #2)
  const [rateLimitCountdown, setRateLimitCountdown] = useState<number>(0);
  const [rateLimitBannerVisible, setRateLimitBannerVisible] = useState(false);

  const guestCharCount = rawRefsText.length;
  const guestEntryCount = estimateGuestCitationCount(rawRefsText);
  const guestOverCharLimit = !isAuthenticated && guestCharCount > GUEST_MAX_CHARS;
  const guestOverEntryLimit = !isAuthenticated && guestEntryCount > GUEST_MAX_ENTRIES;
  const guestLimitExceeded = guestOverCharLimit || guestOverEntryLimit;

  useEffect(() => {
    if (rateLimitCountdown <= 0) return;
    const timer = window.setInterval(() => {
      setRateLimitCountdown((prev) => (prev <= 1 ? 0 : prev - 1));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [rateLimitCountdown]);

  useEffect(() => {
    if (!exampleMenuOpen) return;
    const onPointerDown = (e: MouseEvent) => {
      if (exampleMenuRef.current && !exampleMenuRef.current.contains(e.target as Node)) {
        setExampleMenuOpen(false);
      }
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setExampleMenuOpen(false);
      }
    };
    document.addEventListener('mousedown', onPointerDown);
    window.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('mousedown', onPointerDown);
      window.removeEventListener('keydown', onKeyDown);
    };
  }, [exampleMenuOpen]);

  const handleModeSwitch = (nextMode: 'acl_studio' | 'raw_paste') => {
    if (!isAuthenticated && nextMode === 'acl_studio') return;
    if (nextMode === mode) return;
    setMode(nextMode);
    setInstantResult(null);
    setIsResultStale(false);
    setExpandedTechCards({});
  };

  const handleRawTextChange = (nextText: string) => {
    setRawRefsText(nextText);
    if (!nextText.trim()) {
      setInstantResult(null);
      setIsResultStale(false);
      setExpandedTechCards({});
      return;
    }
    if (instantResult) {
      setIsResultStale(nextText !== lastVerifiedText);
    }
  };

  const handleClaimContextChange = (nextClaim: string) => {
    setClaimContext(nextClaim);
    if (instantResult) {
      setIsResultStale(true);
    }
  };

  const handleSampleRandomAcl = async (customCount?: number) => {
    if (!isAuthenticated) return;
    const targetCount = customCount ?? sampleCount;
    setLoadingSample(true);
    setInstantResult(null);
    setIsResultStale(false);
    setExpandedTechCards({});
    try {
      const res = await api.sampleSandboxAclPapers(targetCount, style);
      setItems(res.items || []);
      toast.success(
        isVi
          ? `Đã lấy ngẫu nhiên ${res.items.length} bài báo thật từ thư viện 128.000+ bài báo học thuật.`
          : `Sampled ${res.items.length} real papers from the 128K+ academic paper library.`,
      );
    } catch (e) {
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
    if (instantResult) {
      setIsResultStale(true);
    }
    setItems((prev) =>
      prev.map((it, i) => {
        if (i !== idx) return it;
        const updated: SandboxAclPaperItem = {
          ...it,
          [field]: value,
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

  const applyItemPreset = (
    idx: number,
    preset:
      | 'clean'
      | 'wrong_year'
      | 'wrong_author'
      | 'hallucinated'
      | 'year_mismatch_intext'
      | 'uncited_ref'
      | 'orphan_intext',
  ) => {
    if (instantResult) {
      setIsResultStale(true);
    }
    setItems((prev) =>
      prev.map((it, i) => {
        if (i !== idx) return it;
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
      }),
    );
  };

  const handleAddCommonMistakes = () => {
    if (items.length === 0) return;
    if (instantResult) {
      setIsResultStale(true);
    }
    setItems((prev) =>
      prev.map((it, idx) => {
        const orig = it.original || {
          title: it.title,
          authors_text: it.authors_text,
          year: it.year,
          venue: it.venue,
          doi: it.doi,
        };
        const origYr = parseInt(orig.year, 10) || 2020;
        const cleanItem: SandboxAclPaperItem = {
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
          mutation_preset: 'clean',
        };
        if (idx === 1) {
          return {
            ...cleanItem,
            year: String(origYr >= 2023 ? origYr - 4 : origYr + 3),
            mutation_preset: 'wrong_year',
          };
        }
        if (idx === 2) {
          return {
            ...cleanItem,
            authors_text: 'Marcus Vance; D. K. Thornton',
            authors: ['Marcus Vance', 'D. K. Thornton'],
            mutation_preset: 'wrong_author',
          };
        }
        if (idx === 3) {
          return {
            ...cleanItem,
            title:
              'Autonomous Quantum Hyper-Graph Transformers for Symbolic Reasoning',
            authors_text: 'Jonathan Sterling; Victoria Vance',
            authors: ['Jonathan Sterling', 'Victoria Vance'],
            year: '2025',
            venue: 'Journal of Non-Existent Computational Intelligence',
            doi: '10.9999/fake.sample.2025.404',
            mutation_preset: 'hallucinated',
          };
        }
        if (idx === 4) {
          return {
            ...cleanItem,
            in_text_year_override: String(Math.max(1995, origYr - 12)),
            mutation_preset: 'year_mismatch_intext',
          };
        }
        if (idx === 5) {
          return {
            ...cleanItem,
            cite_in_text: false,
            include_in_references: true,
            mutation_preset: 'uncited_ref',
          };
        }
        if (idx === 6) {
          return {
            ...cleanItem,
            cite_in_text: true,
            include_in_references: false,
            mutation_preset: 'orphan_intext',
          };
        }
        return cleanItem;
      }),
    );
    toast.success(
      isVi
        ? 'Đã thêm bộ lỗi trích dẫn phổ biến vào bài mẫu (sai năm, sai tác giả, không tìm thấy nguồn, lệch năm trong bài, chưa trích dẫn và thiếu ở danh mục).'
        : 'Added common citation mistakes to the sample paper (wrong year, wrong author, source not found, in-text year mismatch, uncited reference, and missing reference).',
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
      const errMsg = e instanceof Error ? e.message : String(e ?? '');
      if (/402|MONTHLY_QUOTA_EXCEEDED/i.test(errMsg)) {
        setGeneratingPdf(false);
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
      setGeneratingPdf(false);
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
      toast.error(
        formatUserError(
          e,
          lang,
          isVi
            ? 'Không thể tải xuống tệp PDF mẫu.'
            : 'Failed to download sample PDF manuscript.',
        ),
      );
    } finally {
      setDownloadingPdf(false);
    }
  };

  const handleInstantVerify = async () => {
    if (verifyingRef.current) return;
    if (effectiveMode === 'raw_paste' && !rawRefsText.trim()) return;
    if (!isAuthenticated && guestLimitExceeded) return;
    if (rateLimitCountdown > 0) return;

    verifyingRef.current = true;
    setVerifyingInstant(true);
    setRateLimitBannerVisible(false);
    const submittedText = rawRefsText;
    try {
      let res: SandboxInstantVerifyResponse;
      if (!isAuthenticated) {
        // Decision #2: Unauthenticated guests strictly call public-verify (zero auth endpoints)
        res = await api.publicVerifySandbox({
          references_text: submittedText,
          style,
          lang,
        });
      } else {
        const trimmedClaim = claimContext.trim();
        const payload =
          effectiveMode === 'acl_studio' && items.length > 0
            ? { style, items, lang }
            : {
                style,
                references_text: submittedText,
                lang,
                ...(trimmedClaim ? { claim_context: trimmedClaim } : {}),
              };
        res = await api.verifySandboxCitationsInstant(payload);
      }
      setInstantResult(res);
      setIsResultStale(false);
      setExpandedTechCards({});
      if (effectiveMode === 'raw_paste') {
        setLastVerifiedText(submittedText);
      }
    } catch (e) {
      const retryAfter = extractRetryAfterSeconds(e);
      if (retryAfter !== null) {
        setRateLimitCountdown(retryAfter);
        setRateLimitBannerVisible(true);
      } else {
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

  const handleCopyCombinedBibtex = async () => {
    const text = instantResult?.remediation?.combined_bibtex || '';
    if (!text) return;
    const ok = await copyTextSafely(text);
    if (ok) {
      setCopiedBibtex(true);
      window.setTimeout(() => setCopiedBibtex(false), 2000);
    } else {
      toast.error(
        isVi
          ? 'Trình duyệt không cho phép sao chép tự động. Vui lòng chọn và sao chép thủ công.'
          : 'Clipboard access was blocked by the browser. Please copy manually.',
      );
    }
  };

  const handleCopyCardCitation = async (
    cardKey: string,
    kind: 'apa' | 'bibtex',
    text: string,
  ) => {
    const ok = await copyTextSafely(text);
    if (ok) {
      setCopiedCardKeys((prev) => ({ ...prev, [cardKey]: kind }));
      window.setTimeout(() => {
        setCopiedCardKeys((prev) => (prev[cardKey] === kind ? { ...prev, [cardKey]: null } : prev));
      }, 2000);
    } else {
      toast.error(
        isVi
          ? 'Không thể sao chép vào khay nhớ tạm trên trình duyệt này.'
          : 'Unable to access clipboard in this browser context.',
      );
    }
  };

  const toggleTechCard = (key: string) => {
    setExpandedTechCards((prev) => ({
      ...prev,
      [key]: !prev[key],
    }));
  };

  const presetBadge = (preset?: string) => {
    switch (preset) {
      case 'wrong_year':
        return (
          <span className="px-2 py-0.5 rounded-md text-[10px] font-mono font-semibold bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300 border border-amber-300 dark:border-amber-800">
            {isVi ? 'Sai năm xuất bản' : 'Wrong Year'}
          </span>
        );
      case 'wrong_author':
        return (
          <span className="px-2 py-0.5 rounded-md text-[10px] font-mono font-semibold bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300 border border-amber-300 dark:border-amber-800">
            {isVi ? 'Sai tác giả' : 'Wrong Author'}
          </span>
        );
      case 'hallucinated':
        return (
          <span className="px-2 py-0.5 rounded-md text-[10px] font-mono font-semibold bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-300 border border-red-300 dark:border-red-800">
            {isVi ? 'Không tìm thấy nguồn' : 'Source Not Found'}
          </span>
        );
      case 'year_mismatch_intext':
        return (
          <span className="px-2 py-0.5 rounded-md text-[10px] font-mono font-semibold bg-violet-100 text-violet-800 dark:bg-violet-950 dark:text-violet-300 border border-violet-300 dark:border-violet-800">
            {isVi ? 'Lệch năm trong bài' : 'In-text Year Mismatch'}
          </span>
        );
      case 'uncited_ref':
        return (
          <span className="px-2 py-0.5 rounded-md text-[10px] font-mono font-semibold bg-orange-100 text-orange-800 dark:bg-orange-950 dark:text-orange-300 border border-orange-300 dark:border-orange-800">
            {isVi ? 'Chưa trích dẫn trong bài' : 'Uncited Reference'}
          </span>
        );
      case 'orphan_intext':
        return (
          <span className="px-2 py-0.5 rounded-md text-[10px] font-mono font-semibold bg-rose-100 text-rose-800 dark:bg-rose-950 dark:text-rose-300 border border-rose-300 dark:border-rose-800">
            {isVi ? 'Thiếu ở danh mục tham khảo' : 'Missing Reference'}
          </span>
        );
      default:
        return (
          <span className="px-2 py-0.5 rounded-md text-[10px] font-mono font-semibold bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300 border border-emerald-300 dark:border-emerald-800">
            {isVi ? 'Thư viện học thuật' : 'Original Record'}
          </span>
        );
    }
  };

  const renderVerdictPill = (
    label: string,
    triggeredRules: string[] | undefined,
    isInvalidInput?: boolean,
  ) => {
    if (isInvalidInput) {
      return (
        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10.5px] font-semibold border bg-amber-50 text-amber-800 border-amber-200 dark:bg-amber-950/70 dark:text-amber-200 dark:border-amber-800 whitespace-nowrap">
          <AlertTriangle className="h-3 w-3 shrink-0" aria-hidden="true" />
          <span>
            {isVi
              ? 'Đầu vào chưa phải định dạng trích dẫn'
              : 'Input does not look like a citation'}
          </span>
        </span>
      );
    }

    const canonical = normalizeVerdictKey(label);
    const display = getVerdictDisplay(label, lang);
    const isIncomplete =
      canonical === 'metadata_error' &&
      Boolean(triggeredRules?.includes('R-INCOMPLETE-METADATA'));
    const isLegal =
      canonical === 'resource' &&
      isLegalStatuteVerdict({ label, triggered_rules: triggeredRules });

    if (isLegal) {
      return (
        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10.5px] font-semibold border bg-indigo-50 text-indigo-700 border-indigo-200 dark:bg-indigo-950/70 dark:text-indigo-300 dark:border-indigo-800 whitespace-nowrap">
          <Scale className="h-3 w-3 shrink-0" aria-hidden="true" />
          <span>{isVi ? 'Văn bản Pháp luật' : 'Legal Statute'}</span>
        </span>
      );
    }

    if (isIncomplete) {
      return (
        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10.5px] font-semibold border bg-amber-50 text-amber-800 border-amber-200 dark:bg-amber-950/70 dark:text-amber-300 dark:border-amber-800 whitespace-nowrap">
          <AlertTriangle className="h-3 w-3 shrink-0" aria-hidden="true" />
          <span>{isVi ? 'Thiếu quy cách trích dẫn' : 'Incomplete Reference'}</span>
        </span>
      );
    }

    const Icon =
      canonical === 'verified'
        ? CheckCircle2
        : canonical === 'metadata_error'
          ? AlertTriangle
          : canonical === 'suspected_hallucination'
            ? XCircle
            : canonical === 'resource'
              ? Link2
              : HelpCircle;

    return (
      <span
        className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10.5px] font-semibold border whitespace-nowrap ${display.pillClass}`}
      >
        <Icon className="h-3 w-3 shrink-0" aria-hidden="true" />
        <span>{display.label}</span>
      </span>
    );
  };

  return (
    <Card
      data-testid="live-citation-sandbox"
      className="p-0 overflow-hidden rounded-2xl border border-slate-200/90 dark:border-slate-800 bg-white dark:bg-slate-900 shadow-sm"
    >
      {/* Top Studio Header */}
      <div
        data-testid="sandbox-studio-header"
        className="px-4 sm:px-5 py-4 sm:py-5 bg-gradient-to-r from-slate-50 via-white to-slate-100/80 dark:from-slate-950 dark:via-slate-900 dark:to-slate-950 text-slate-900 dark:text-slate-50 flex flex-col md:flex-row md:items-center justify-between gap-3 border-b border-slate-200/90 dark:border-slate-800 transition-colors"
      >
        <div className="flex items-start sm:items-center gap-3 min-w-0">
          <div className="h-9 w-9 sm:h-10 sm:w-10 rounded-xl bg-slate-100 dark:bg-slate-800 border border-slate-200/90 dark:border-slate-700 flex items-center justify-center shrink-0">
            <Sparkles className="h-4 w-4 sm:h-5 sm:w-5 text-slate-800 dark:text-slate-200" />
          </div>
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-base sm:text-lg font-display font-bold tracking-tight leading-snug text-slate-900 dark:text-slate-50">
                {!isAuthenticated
                  ? isVi
                    ? 'Kiểm tra nhanh trích dẫn học thuật'
                    : 'Instant Citation Quick Check'
                  : isVi
                    ? 'Kiểm tra nhanh & Tạo bài mẫu thử nghiệm'
                    : 'Quick Citation Check & Sample Paper Builder'}
              </h1>
              <Badge
                data-testid="sandbox-corpus-badge"
                className="bg-emerald-50 text-emerald-700 border border-emerald-200 dark:bg-emerald-950/80 dark:text-emerald-300 dark:border-emerald-800 font-mono text-[10px]"
              >
                {effectiveMode === 'acl_studio'
                  ? isVi
                    ? '128.000+ bài báo học thuật'
                    : '128K+ scholarly papers'
                  : isVi
                    ? '15+ thư viện học thuật'
                    : '15+ academic libraries'}
              </Badge>
              {!isAuthenticated && (
                <Badge
                  data-testid="sandbox-guest-badge"
                  className="bg-amber-50 text-amber-800 border border-amber-200 dark:bg-amber-950/70 dark:text-amber-200 dark:border-amber-800 font-mono text-[10px]"
                >
                  {isVi ? 'Dùng thử 1–3 trích dẫn' : 'Guest · 1–3 citations'}
                </Badge>
              )}
            </div>
            <p
              data-testid="sandbox-studio-subtitle"
              className="text-[11px] sm:text-xs text-slate-600 dark:text-slate-300 mt-0.5 leading-relaxed"
            >
              {!isAuthenticated
                ? isVi
                  ? 'Dán 1–3 trích dẫn (APA, IEEE, DOI hoặc BibTeX · tối đa 1.500 ký tự) để đối chiếu thật qua 15+ thư viện học thuật mà không cần đăng ký.'
                  : 'Paste 1–3 citations (APA, IEEE, DOI, or BibTeX · up to 1,500 chars) to verify against 15+ academic libraries with zero signup friction.'
                : effectiveMode === 'acl_studio'
                  ? isVi
                    ? 'Lấy ngẫu nhiên 10–20 bài báo thật từ thư viện 128.000+ bài báo học thuật, tùy chỉnh thông tin hoặc liên kết trích dẫn và tạo tệp PDF mẫu để chạy thử kiểm tra.'
                    : 'Sample 10–20 real papers from 128K+ academic papers, edit citation details or linking live, and build a sample PDF paper to test verification.'
                  : isVi
                    ? 'Dán trực tiếp danh sách tài liệu tham khảo (APA, IEEE, Vancouver hoặc file Zotero/BibTeX) để đối chiếu nhanh trên hơn 15 thư viện học thuật chỉ trong vài giây.'
                    : 'Paste your reference list (APA, IEEE, Vancouver, or Zotero/BibTeX) to cross-check citations across 15+ academic libraries in seconds.'}
            </p>
          </div>
        </div>

        {/* Mode Switcher (Authenticated) or Guest Sign-in CTA for Sample PDF Studio */}
        {isAuthenticated ? (
          <div
            data-testid="sandbox-mode-switcher"
            className="flex sm:inline-flex w-full md:w-auto items-center p-1 rounded-xl bg-slate-100 dark:bg-slate-800/90 border border-slate-200/90 dark:border-slate-700 gap-1 shrink-0 self-start md:self-auto"
          >
            <button
              type="button"
              data-testid="sandbox-mode-raw-btn"
              aria-pressed={effectiveMode === 'raw_paste'}
              onClick={() => handleModeSwitch('raw_paste')}
              className={`min-w-0 flex-1 sm:flex-initial text-center px-2.5 py-2 rounded-lg text-xs sm:text-sm font-semibold whitespace-nowrap truncate transition-all cursor-pointer ${
                effectiveMode === 'raw_paste'
                  ? 'bg-indigo-600 text-white shadow-sm'
                  : 'text-slate-600 hover:text-slate-900 dark:text-slate-300 dark:hover:text-white'
              }`}
            >
              {isVi ? 'Kiểm tra nhanh' : 'Quick Check'}
            </button>
            <button
              type="button"
              data-testid="sandbox-mode-acl-btn"
              aria-pressed={effectiveMode === 'acl_studio'}
              onClick={() => handleModeSwitch('acl_studio')}
              className={`min-w-0 flex-1 sm:flex-initial text-center px-2.5 py-2 rounded-lg text-xs sm:text-sm font-semibold whitespace-nowrap truncate transition-all cursor-pointer ${
                effectiveMode === 'acl_studio'
                  ? 'bg-indigo-600 text-white shadow-sm'
                  : 'text-slate-600 hover:text-slate-900 dark:text-slate-300 dark:hover:text-white'
              }`}
            >
              {isVi ? 'Tạo bài mẫu PDF' : 'Sample PDF'}
            </button>
          </div>
        ) : (
          <Link
            to="/login?redirect=%2Fsandbox"
            data-testid="sandbox-guest-signin-cta"
            className="inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800/90 text-xs font-semibold text-slate-800 dark:text-slate-100 hover:bg-slate-100 dark:hover:bg-slate-700 transition-colors shrink-0 self-start md:self-auto whitespace-nowrap"
          >
            <LogIn className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
            <span>
              {isVi ? 'Đăng nhập để mở Studio PDF' : 'Sign in for Sample PDF Studio'}
            </span>
          </Link>
        )}
      </div>

      <div className="p-3.5 sm:p-6 space-y-4 sm:space-y-5">
        {effectiveMode === 'acl_studio' ? (
          <>
            {/* Control Bar: Count, Style, Random Sample Button & Common Mistakes Injector */}
            <div className="p-3.5 sm:p-4 rounded-2xl bg-slate-50 dark:bg-slate-950/70 border border-slate-200/90 dark:border-slate-800 flex flex-col lg:flex-row lg:items-center justify-between gap-3">
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:flex lg:flex-wrap items-stretch sm:items-center gap-2.5 w-full lg:w-auto min-w-0 max-w-full">
                <div className="flex items-center justify-between sm:justify-start gap-2 w-full sm:w-auto min-w-0 max-w-full">
                  <label className="w-[68px] sm:w-auto whitespace-nowrap text-xs font-mono font-semibold text-slate-600 dark:text-slate-300 shrink-0">
                    {isVi ? 'Số lượng:' : 'Papers:'}
                  </label>
                  <select
                    data-testid="sandbox-acl-count-select"
                    aria-label={
                      isVi
                        ? 'Số lượng bài báo học thuật lấy mẫu'
                        : 'Number of scholarly papers to sample'
                    }
                    value={sampleCount}
                    onChange={(e) => setSampleCount(Number(e.target.value))}
                    className="h-9 pl-2.5 pr-8 rounded-xl text-xs font-mono font-semibold bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 text-slate-800 dark:text-slate-200 flex-1 sm:flex-initial min-w-0 max-w-full"
                  >
                    <option value={10}>{isVi ? '10 bài báo học thuật' : '10 Scholarly Papers'}</option>
                    <option value={12}>{isVi ? '12 bài báo học thuật' : '12 Scholarly Papers'}</option>
                    <option value={15}>{isVi ? '15 bài báo học thuật' : '15 Scholarly Papers'}</option>
                    <option value={20}>{isVi ? '20 bài báo học thuật' : '20 Scholarly Papers'}</option>
                  </select>
                </div>

                <div className="flex items-center justify-between sm:justify-start gap-2 w-full sm:w-auto min-w-0 max-w-full">
                  <label className="w-[68px] sm:w-auto whitespace-nowrap text-xs font-mono font-semibold text-slate-600 dark:text-slate-300 shrink-0">
                    {isVi ? 'Chuẩn:' : 'Style:'}
                  </label>
                  <select
                    data-testid="sandbox-acl-style-select"
                    aria-label={
                      isVi
                        ? 'Chuẩn trích dẫn cho tệp PDF'
                        : 'Target citation style for generated PDF'
                    }
                    value={style}
                    onChange={(e) => setStyle(e.target.value as 'apa' | 'ieee')}
                    className="h-9 pl-2.5 pr-8 rounded-xl text-xs font-mono font-semibold bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 text-slate-800 dark:text-slate-200 flex-1 sm:flex-initial min-w-0 max-w-full"
                  >
                    <option value="apa">
                      {isVi ? 'APA 7 (Tác giả, Năm)' : 'APA 7th (Author, Year)'}
                    </option>
                    <option value="ieee">
                      {isVi ? 'IEEE (Đánh số [1], [2]...)' : 'IEEE (Numbered [1], [2]...)'}
                    </option>
                  </select>
                </div>

                <Button
                  type="button"
                  data-testid="sandbox-random-acl-btn"
                  disabled={loadingSample}
                  onClick={() => void handleSampleRandomAcl()}
                  className="w-full sm:col-span-2 lg:w-auto h-auto min-h-9 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-semibold shadow-sm whitespace-normal text-center leading-snug max-w-full"
                >
                  {loadingSample ? (
                    <Loader2 className="h-4 w-4 animate-spin shrink-0" />
                  ) : (
                    <Shuffle className="h-4 w-4 shrink-0" />
                  )}
                  <span>
                    {isVi
                      ? `Lấy ngẫu nhiên ${sampleCount} bài báo`
                      : `Sample ${sampleCount} Random Papers`}
                  </span>
                </Button>
              </div>

              {items.length > 0 && (
                <div className="flex flex-wrap items-center gap-2 min-w-0 max-w-full">
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    data-testid="sandbox-auto-inject-suite-btn"
                    onClick={handleAddCommonMistakes}
                    className="w-full sm:w-auto h-auto min-h-9 py-2 rounded-xl text-xs font-mono font-semibold border-amber-300 dark:border-amber-700 bg-amber-50/80 dark:bg-amber-950/50 text-amber-800 dark:text-amber-300 hover:bg-amber-100 dark:hover:bg-amber-950 whitespace-normal text-left leading-snug max-w-full"
                  >
                    <Wand2 className="h-3.5 w-3.5 text-amber-600 dark:text-amber-300 shrink-0" />
                    <span>
                      {isVi
                        ? 'Tạo nhanh bài mẫu có lỗi phổ biến'
                        : 'Add Common Citation Mistakes'}
                    </span>
                  </Button>
                </div>
              )}
            </div>

            {items.length === 0 ? (
              <div className="rounded-2xl border border-dashed border-slate-300 dark:border-slate-700 p-5 sm:p-8 text-center bg-slate-50/50 dark:bg-slate-950/30">
                <BookOpen className="h-8 w-8 sm:h-9 sm:w-9 text-indigo-500 mx-auto mb-2 opacity-85" />
                <p className="text-sm font-display font-bold text-slate-800 dark:text-slate-200 leading-snug">
                  {isVi
                    ? `Nhấn "Lấy ngẫu nhiên ${sampleCount} bài báo" ở trên để tải danh sách bài báo mẫu`
                    : `Click "Sample ${sampleCount} Random Papers" above to load real papers from the academic library`}
                </p>
                <p className="text-xs text-slate-500 dark:text-slate-400 mt-1.5 max-w-xl mx-auto leading-relaxed">
                  {isVi
                    ? 'Sau khi tải 10–20 bài báo thật từ thư viện học thuật, bạn có thể chỉnh sửa năm, tác giả, tiêu đề, mã DOI hoặc bật/tắt liên kết trích dẫn rồi tạo tệp PDF mẫu để thử nghiệm toàn bộ quy trình kiểm tra.'
                    : 'Once loaded, you can edit any citation detail (title, author, year, DOI) or toggle in-text ↔ bibliography links, then build a sample PDF paper to run through the full verification workflow.'}
                </p>
              </div>
            ) : (
              <div className="space-y-4">
                {/* Manuscript Title Bar */}
                <div className="flex flex-col sm:flex-row sm:items-center gap-2 bg-slate-50/70 dark:bg-slate-900/60 p-3 rounded-xl border border-slate-200 dark:border-slate-800">
                  <span className="text-xs font-mono font-semibold text-slate-600 dark:text-slate-400 shrink-0">
                    {isVi ? 'Tiêu đề bài mẫu PDF:' : 'Sample PDF Title:'}
                  </span>
                  <input
                    type="text"
                    data-testid="sandbox-manuscript-title-input"
                    value={manuscriptTitle}
                    onChange={(e) => setManuscriptTitle(e.target.value)}
                    className="w-full sm:flex-1 h-9 px-3 rounded-lg text-xs font-medium bg-white dark:bg-slate-950 border border-slate-200 dark:border-slate-700 text-slate-900 dark:text-white"
                  />
                </div>

                {/* Editable List of 10-20 Sampled ACL Papers */}
                <div
                  data-testid="sandbox-acl-items-list"
                  className="max-h-[460px] overflow-y-auto space-y-3 pr-1 pb-4"
                >
                  {items.map((it, idx) => (
                    <div
                      key={`${it.paper_id ?? idx}-${idx}`}
                      data-testid={`sandbox-paper-card-${idx}`}
                      className={`p-3.5 rounded-xl border transition-all ${
                        it.mutation_preset && it.mutation_preset !== 'clean'
                          ? 'bg-amber-50/40 dark:bg-amber-950/20 border-amber-300/90 dark:border-amber-800/80'
                          : 'bg-white dark:bg-slate-900 border-slate-200 dark:border-slate-800'
                      }`}
                    >
                      {/* Row Top: Index + Preset Status Badge + Quick Edit Presets */}
                      <div className="flex flex-wrap items-center justify-between gap-2 mb-2.5">
                        <div className="flex flex-wrap items-center gap-2">
                          <span
                            data-testid={`sandbox-paper-index-${idx}`}
                            className="px-2 py-0.5 rounded-md text-xs font-mono font-bold bg-primary text-primary-foreground"
                          >
                            #{idx + 1}
                          </span>
                          {presetBadge(it.mutation_preset)}
                          {it.paper_id && (
                            <span className="text-[10px] font-mono text-slate-400">
                              {isVi ? 'Bài mẫu' : 'Sample'} #{it.paper_id}
                            </span>
                          )}
                        </div>

                        {/* Quick 1-Click Scenario Presets */}
                        <div className="flex flex-wrap items-center gap-1">
                          <button
                            type="button"
                            data-testid={`sandbox-preset-clean-${idx}`}
                            onClick={() => applyItemPreset(idx, 'clean')}
                            className="px-2 py-0.5 rounded text-[10px] font-mono font-semibold bg-slate-100 hover:bg-emerald-100 text-slate-700 hover:text-emerald-800 dark:bg-slate-800 dark:text-slate-300 transition-colors cursor-pointer"
                            title={
                              isVi
                                ? 'Khôi phục dữ liệu gốc từ thư viện học thuật'
                                : 'Restore original academic record'
                            }
                          >
                            <RotateCcw className="h-2.5 w-2.5 inline mr-0.5" />
                            {isVi ? 'Thư viện học thuật' : 'Original Record'}
                          </button>
                          <button
                            type="button"
                            data-testid={`sandbox-preset-wrong-year-${idx}`}
                            onClick={() => applyItemPreset(idx, 'wrong_year')}
                            className="px-2 py-0.5 rounded text-[10px] font-mono font-semibold bg-amber-100/80 hover:bg-amber-200 text-amber-900 dark:bg-amber-950 dark:text-amber-300 transition-colors cursor-pointer"
                          >
                            {isVi ? 'Sai năm' : 'Wrong Year'}
                          </button>
                          <button
                            type="button"
                            data-testid={`sandbox-preset-wrong-author-${idx}`}
                            onClick={() => applyItemPreset(idx, 'wrong_author')}
                            className="px-2 py-0.5 rounded text-[10px] font-mono font-semibold bg-amber-100/80 hover:bg-amber-200 text-amber-900 dark:bg-amber-950 dark:text-amber-300 transition-colors cursor-pointer"
                          >
                            {isVi ? 'Sai tác giả' : 'Wrong Author'}
                          </button>
                          <button
                            type="button"
                            data-testid={`sandbox-preset-hallucinated-${idx}`}
                            onClick={() => applyItemPreset(idx, 'hallucinated')}
                            className="px-2 py-0.5 rounded text-[10px] font-mono font-semibold bg-red-100/90 hover:bg-red-200 text-red-900 dark:bg-red-950 dark:text-red-300 transition-colors cursor-pointer"
                          >
                            {isVi ? 'Nguồn không có thật' : 'Unfound Source'}
                          </button>
                          <button
                            type="button"
                            data-testid={`sandbox-preset-intext-mismatch-${idx}`}
                            onClick={() => applyItemPreset(idx, 'year_mismatch_intext')}
                            className="px-2 py-0.5 rounded text-[10px] font-mono font-semibold bg-violet-100/90 hover:bg-violet-200 text-violet-900 dark:bg-violet-950 dark:text-violet-300 transition-colors cursor-pointer"
                          >
                            {isVi ? 'Lệch năm trong bài' : 'Wrong In-Text Year'}
                          </button>
                          <button
                            type="button"
                            data-testid={`sandbox-preset-uncited-${idx}`}
                            onClick={() => applyItemPreset(idx, 'uncited_ref')}
                            className="px-2 py-0.5 rounded text-[10px] font-mono font-semibold bg-orange-100/90 hover:bg-orange-200 text-orange-900 dark:bg-orange-950 dark:text-orange-300 transition-colors cursor-pointer"
                          >
                            {isVi ? 'Chưa trích dẫn' : 'Uncited Ref'}
                          </button>
                          <button
                            type="button"
                            data-testid={`sandbox-preset-orphan-${idx}`}
                            onClick={() => applyItemPreset(idx, 'orphan_intext')}
                            className="px-2 py-0.5 rounded text-[10px] font-mono font-semibold bg-rose-100/90 hover:bg-rose-200 text-rose-900 dark:bg-rose-950 dark:text-rose-300 transition-colors cursor-pointer"
                          >
                            {isVi ? 'Thiếu ở danh mục' : 'Missing Ref'}
                          </button>
                        </div>
                      </div>

                      {/* Editable Metadata Inputs */}
                      <div className="grid grid-cols-1 md:grid-cols-12 gap-2">
                        <div className="md:col-span-5">
                          <label className="block text-[10px] font-mono uppercase text-slate-500 mb-0.5">
                            {isVi ? 'Tiêu đề bài báo' : 'Title'}
                          </label>
                          <input
                            type="text"
                            data-testid={`sandbox-item-title-${idx}`}
                            value={it.title}
                            onChange={(e) => updateItemField(idx, 'title', e.target.value)}
                            className="w-full h-8 px-2.5 rounded-lg text-xs font-medium bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-700 text-slate-900 dark:text-white"
                          />
                        </div>
                        <div className="md:col-span-3">
                          <label className="block text-[10px] font-mono uppercase text-slate-500 mb-0.5">
                            {isVi ? 'Tác giả (cách nhau bởi ;)' : 'Authors (; separated)'}
                          </label>
                          <input
                            type="text"
                            data-testid={`sandbox-item-authors-${idx}`}
                            value={it.authors_text}
                            onChange={(e) => updateItemField(idx, 'authors_text', e.target.value)}
                            className="w-full h-8 px-2.5 rounded-lg text-xs font-mono bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-700 text-slate-900 dark:text-white"
                          />
                        </div>
                        <div className="md:col-span-1">
                          <label className="block text-[10px] font-mono uppercase text-slate-500 mb-0.5">
                            {isVi ? 'Năm' : 'Year'}
                          </label>
                          <input
                            type="text"
                            data-testid={`sandbox-item-year-${idx}`}
                            value={it.year}
                            onChange={(e) => updateItemField(idx, 'year', e.target.value)}
                            className="w-full h-8 px-2 rounded-lg text-xs font-mono font-bold text-center bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-700 text-slate-900 dark:text-white"
                          />
                        </div>
                        <div className="md:col-span-3">
                          <label className="block text-[10px] font-mono uppercase text-slate-500 mb-0.5">
                            {isVi ? 'Mã bài báo (DOI)' : 'DOI'}
                          </label>
                          <input
                            type="text"
                            data-testid={`sandbox-item-doi-${idx}`}
                            value={it.doi}
                            onChange={(e) => updateItemField(idx, 'doi', e.target.value)}
                            className="w-full h-8 px-2.5 rounded-lg text-xs font-mono bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-700 text-slate-900 dark:text-white"
                          />
                        </div>
                      </div>

                      {/* In-Text <-> References Controls */}
                      <div className="mt-2 pt-2 border-t border-slate-100 dark:border-slate-800/80 flex flex-wrap items-center justify-between gap-3 text-xs">
                        <div className="flex flex-wrap items-center gap-4">
                          <label className="inline-flex items-center gap-1.5 cursor-pointer font-mono text-[11px] text-slate-700 dark:text-slate-300">
                            <input
                              type="checkbox"
                              data-testid={`sandbox-item-cite-intext-${idx}`}
                              checked={it.cite_in_text}
                              onChange={(e) =>
                                updateItemField(idx, 'cite_in_text', e.target.checked)
                              }
                              className="rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
                            />
                            <Link2 className="h-3 w-3 text-indigo-500" />
                            <span>
                              {isVi ? 'Có trích dẫn trong bài viết' : 'Cited in Body Text'}
                            </span>
                          </label>

                          <label className="inline-flex items-center gap-1.5 cursor-pointer font-mono text-[11px] text-slate-700 dark:text-slate-300">
                            <input
                              type="checkbox"
                              data-testid={`sandbox-item-inc-ref-${idx}`}
                              checked={it.include_in_references}
                              onChange={(e) =>
                                updateItemField(idx, 'include_in_references', e.target.checked)
                              }
                              className="rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
                            />
                            <BookOpen className="h-3 w-3 text-emerald-500" />
                            <span>
                              {isVi ? 'Có trong Danh mục tham khảo' : 'Included in Bibliography'}
                            </span>
                          </label>
                        </div>

                        <div className="flex flex-wrap items-center justify-between gap-2 w-full sm:w-auto">
                          <span className="text-[11px] font-mono text-slate-500 dark:text-slate-400">
                            {isVi
                              ? 'Năm ghi trong đoạn văn (tùy chọn):'
                              : 'Different year in body text (optional):'}
                          </span>
                          <input
                            type="text"
                            placeholder={it.year}
                            data-testid={`sandbox-item-intext-year-${idx}`}
                            value={it.in_text_year_override}
                            onChange={(e) =>
                              updateItemField(idx, 'in_text_year_override', e.target.value)
                            }
                            className="w-20 h-8 px-2 rounded-md text-xs font-mono text-center bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-700 text-slate-900 dark:text-white shrink-0"
                          />
                        </div>
                      </div>
                    </div>
                  ))}
                </div>

                {/* Action Footer for Mode A */}
                <div className="p-4 rounded-2xl bg-gradient-to-r from-slate-50 via-white to-slate-100/80 dark:from-slate-950/60 dark:via-slate-900 dark:to-slate-950/60 border border-slate-200/90 dark:border-slate-800 flex flex-col lg:flex-row items-stretch lg:items-center justify-between gap-3">
                  <div className="text-xs font-mono text-slate-700 dark:text-slate-300 space-y-0.5">
                    <div>
                      <strong>{items.filter((i) => i.cite_in_text).length}</strong>{' '}
                      {isVi
                        ? 'trích dẫn trong bài ↔'
                        : 'in-text citations in body ↔'}{' '}
                      <strong>{items.filter((i) => i.include_in_references).length}</strong>{' '}
                      {isVi
                        ? 'mục trong danh mục tham khảo'
                        : 'entries in bibliography'}
                    </div>
                    <div className="text-[11px] text-slate-500 dark:text-slate-400">
                      {isVi
                        ? 'Hệ thống tạo tệp PDF học thuật mẫu (3 phần + danh mục cuối bài) để kiểm tra cả liên kết trong bài và đối chiếu 15+ thư viện.'
                        : 'Builds a complete 3-section academic PDF sample + reference list to verify both in-text linking and 15+ academic libraries.'}
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center gap-2.5 min-w-0 max-w-full">
                    <Button
                      type="button"
                      variant="outline"
                      data-testid="sandbox-download-pdf-btn"
                      disabled={downloadingPdf || generatingPdf}
                      onClick={() => void handleDownloadPdfOnly()}
                      className="w-full sm:w-auto h-auto min-h-10 py-2.5 px-3.5 rounded-xl text-xs font-mono font-semibold border-slate-300 dark:border-slate-700 whitespace-normal text-center leading-snug max-w-full"
                    >
                      {downloadingPdf ? (
                        <Loader2 className="h-4 w-4 animate-spin shrink-0" />
                      ) : (
                        <Download className="h-4 w-4 text-slate-700 dark:text-slate-200 shrink-0" />
                      )}
                      <span>
                        {isVi ? 'Tải tệp PDF mẫu (.PDF)' : 'Download Sample .PDF'}
                      </span>
                    </Button>

                    <Button
                      type="button"
                      variant="outline"
                      data-testid="sandbox-verify-submit-btn"
                      disabled={verifyingInstant || generatingPdf}
                      onClick={() => void handleInstantVerify()}
                      className="w-full sm:w-auto h-auto min-h-10 py-2.5 px-3.5 rounded-xl text-xs font-mono font-semibold border-indigo-300 dark:border-indigo-700 text-indigo-700 dark:text-indigo-300 whitespace-normal text-center leading-snug max-w-full"
                    >
                      {verifyingInstant ? (
                        <Loader2 className="h-4 w-4 animate-spin shrink-0" />
                      ) : (
                        <Zap className="h-4 w-4 text-amber-500 shrink-0" />
                      )}
                      <span>
                        {verifyingInstant
                          ? isVi
                            ? 'Đang kiểm tra...'
                            : 'Checking...'
                          : isVi
                            ? 'Kiểm tra nhanh'
                            : 'Quick Check'}
                      </span>
                    </Button>

                    <Button
                      type="button"
                      data-testid="sandbox-generate-verify-pdf-btn"
                      disabled={generatingPdf}
                      onClick={() => void handleGenerateAndVerifyPdf()}
                      className="w-full sm:w-auto h-auto min-h-10 py-2.5 px-4 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-semibold shadow-md shadow-indigo-600/20 whitespace-normal text-center leading-snug max-w-full"
                    >
                      {generatingPdf ? (
                        <Loader2 className="h-4 w-4 animate-spin shrink-0" />
                      ) : (
                        <FileText className="h-4 w-4 shrink-0" />
                      )}
                      <span>
                        {isVi
                          ? 'Tạo PDF mẫu & Chạy kiểm chứng đầy đủ'
                          : 'Generate Sample PDF & Run Full Check'}
                      </span>
                    </Button>
                  </div>
                </div>
              </div>
            )}
          </>
        ) : (
          /* Mode B: Raw Text / BibTeX Quick Paste Check (Guest & Authenticated) */
          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <label
                htmlFor="sandbox-raw-textarea-input"
                className="block text-xs font-mono font-semibold text-slate-700 dark:text-slate-300"
              >
                {!isAuthenticated
                  ? isVi
                    ? 'Dán 1–3 trích dẫn (APA, IEEE, DOI hoặc BibTeX) để kiểm tra ngay:'
                    : 'Paste 1–3 citations (APA, IEEE, DOI, or BibTeX) to verify instantly:'
                  : isVi
                    ? 'Dán danh sách Tài liệu tham khảo (APA, IEEE, Vancouver) hoặc BibTeX để kiểm tra nhanh:'
                    : 'Paste reference entries (APA, IEEE, Vancouver) or BibTeX for quick verification:'}
              </label>

              {!isAuthenticated && (
                <div
                  data-testid="sandbox-guest-limits-bar"
                  className={`inline-flex items-center gap-2 font-mono text-[11px] px-2.5 py-1 rounded-lg border ${
                    guestLimitExceeded
                      ? 'bg-red-50 text-red-700 border-red-200 dark:bg-red-950/60 dark:text-red-300 dark:border-red-800'
                      : 'bg-slate-50 text-slate-600 border-slate-200 dark:bg-slate-900 dark:text-slate-300 dark:border-slate-700'
                  }`}
                >
                  <span>
                    {isVi
                      ? `${guestCharCount.toLocaleString('vi-VN')} / 1.500 ký tự`
                      : `${guestCharCount.toLocaleString('en-US')} / 1,500 chars`}
                  </span>
                  <span aria-hidden="true">·</span>
                  <span>
                    {isVi
                      ? `${guestEntryCount} / ${GUEST_MAX_ENTRIES} trích dẫn`
                      : `${guestEntryCount} / ${GUEST_MAX_ENTRIES} citations`}
                  </span>
                </div>
              )}
            </div>

            <textarea
              id="sandbox-raw-textarea-input"
              data-testid="sandbox-raw-textarea"
              rows={isAuthenticated ? 5 : 4}
              value={rawRefsText}
              onChange={(e) => handleRawTextChange(e.target.value)}
              placeholder={
                isVi
                  ? 'Ví dụ: Vaswani, A., et al. (2017). Attention Is All You Need. NeurIPS. https://doi.org/10.48550/arXiv.1706.03762'
                  : 'Example: Vaswani, A., et al. (2017). Attention Is All You Need. NeurIPS. https://doi.org/10.48550/arXiv.1706.03762'
              }
              className="w-full p-3.5 rounded-xl font-mono text-xs bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800 text-slate-900 dark:text-slate-100 placeholder:text-slate-500 dark:placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-focus-ring/50"
            />

            {!rawRefsText.trim() && (
              <p
                data-testid="sandbox-raw-empty-hint"
                className="text-xs text-slate-500 dark:text-slate-400"
              >
                {isVi
                  ? 'Hãy dán ít nhất một trích dẫn học thuật (APA, IEEE, Vancouver hoặc BibTeX) để bắt đầu kiểm tra.'
                  : 'Paste at least one academic citation (APA, IEEE, Vancouver, or BibTeX) to start checking.'}
              </p>
            )}

            {guestLimitExceeded && (
              <div
                role="alert"
                data-testid="sandbox-guest-limit-warning"
                className="flex flex-wrap items-center justify-between gap-2 px-3 py-2.5 rounded-xl border border-amber-300 dark:border-amber-800 bg-amber-50/90 dark:bg-amber-950/50 text-xs text-amber-900 dark:text-amber-200"
              >
                <span className="inline-flex items-center gap-1.5">
                  <AlertTriangle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                  <span>
                    {guestOverCharLimit
                      ? isVi
                        ? 'Chế độ dùng thử hỗ trợ tối đa 1.500 ký tự. Đăng nhập miễn phí để kiểm tra toàn bộ bài viết PDF/Word.'
                        : 'Guest preview supports up to 1,500 characters. Sign in free to verify full PDF or Word manuscripts.'
                      : isVi
                        ? 'Chế độ dùng thử hỗ trợ tối đa 3 trích dẫn mỗi lần. Đăng nhập miễn phí để kiểm tra danh mục dài.'
                        : 'Guest preview supports up to 3 citations per run. Sign in free to check full bibliographies.'}
                  </span>
                </span>
                <Link
                  to="/register?redirect=%2Fsandbox"
                  className="font-semibold underline underline-offset-4 whitespace-nowrap"
                >
                  {isVi ? 'Tạo tài khoản miễn phí →' : 'Create free account →'}
                </Link>
              </div>
            )}

            {/* Optional Collapsed "Check Claim vs. Abstract" Toggle (Authenticated only — #61 consensus) */}
            {isAuthenticated && (
              <div className="space-y-2">
                <button
                  type="button"
                  data-testid="sandbox-claim-toggle"
                  aria-expanded={showClaimContext}
                  aria-controls="sandbox-claim-panel"
                  onClick={() => setShowClaimContext((prev) => !prev)}
                  className="inline-flex items-center gap-1.5 text-xs font-mono font-medium text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white transition-colors cursor-pointer"
                >
                  <MessageSquareQuote className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                  <span>
                    {isVi
                      ? 'Kiểm tra nhận định với tóm tắt gốc (tùy chọn)'
                      : 'Check Claim vs. Abstract (optional)'}
                  </span>
                  <ChevronDown
                    className={`h-3.5 w-3.5 transition-transform duration-200 ${
                      showClaimContext ? 'rotate-180' : ''
                    }`}
                    aria-hidden="true"
                  />
                </button>

                {showClaimContext && (
                  <div
                    id="sandbox-claim-panel"
                    data-testid="sandbox-claim-panel"
                    className="p-3 rounded-xl bg-slate-50/80 dark:bg-slate-950/60 border border-slate-200 dark:border-slate-800 space-y-1.5"
                  >
                    <label
                      htmlFor="sandbox-claim-context-input"
                      className="block text-[11px] font-mono text-slate-600 dark:text-slate-300"
                    >
                      {isVi
                        ? 'Dán câu văn trong bài viết đang trích dẫn nguồn này để đối chiếu mức độ hỗ trợ/mâu thuẫn với tóm tắt bài gốc:'
                        : 'Paste the sentence from your paper citing this source to check whether the source abstract supports or contradicts your claim:'}
                    </label>
                    <textarea
                      id="sandbox-claim-context-input"
                      data-testid="sandbox-claim-textarea"
                      rows={2}
                      value={claimContext}
                      onChange={(e) => handleClaimContextChange(e.target.value)}
                      placeholder={
                        isVi
                          ? 'Ví dụ: Vaswani et al. (2017) chứng minh kiến trúc Transformer loại bỏ hoàn toàn mạng hồi quy RNN.'
                          : 'Example: Vaswani et al. (2017) showed that the Transformer dispenses with recurrence entirely.'
                      }
                      className="w-full p-2.5 rounded-lg font-mono text-xs bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 text-slate-900 dark:text-slate-100 placeholder:text-slate-500 dark:placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-focus-ring/50"
                    />
                  </div>
                )}
              </div>
            )}

            {/* Campus-NAT-Aware 429 Rate Limit Countdown Banner */}
            {rateLimitBannerVisible && (
              <div
                role="alert"
                data-testid="sandbox-rate-limit-banner"
                className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 px-3.5 py-3 rounded-xl border border-amber-300 dark:border-amber-800 bg-amber-50/90 dark:bg-amber-950/50 text-xs text-amber-950 dark:text-amber-100"
              >
                <div className="space-y-0.5 min-w-0">
                  <div className="font-semibold flex items-center gap-1.5">
                    <Clock className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                    <span>
                      {rateLimitCountdown > 0
                        ? isVi
                          ? `Mạng dùng chung tạm chạm giới hạn — thử lại sau ${rateLimitCountdown} giây`
                          : `Shared network rate limit reached — retry unlocks in ${rateLimitCountdown}s`
                        : isVi
                          ? 'Đã hết thời gian chờ — bạn có thể kiểm tra lại ngay.'
                          : 'Cooldown finished — you can retry your check now.'}
                    </span>
                  </div>
                  <p className="text-[11px] text-amber-800 dark:text-amber-200/90 leading-relaxed">
                    {isVi
                      ? 'Wi-Fi trường học / phòng học dùng chung địa chỉ IP chia sẻ hạn mức dùng thử (6 lượt/phút). Đăng nhập để sử dụng hạn mức cá nhân riêng biệt.'
                      : 'Campus Wi-Fi and shared lab networks share the public preview rate limit (6 checks/min per IP). Sign in to get your own personal quota.'}
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-2 shrink-0">
                  {rateLimitCountdown === 0 && (
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      data-testid="sandbox-rate-limit-retry-btn"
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

            {/* Action Bar: Curated "Try example ▾" dropdown + "Clear" + Primary Verify CTA */}
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2">
                <div ref={exampleMenuRef} className="relative">
                  <button
                    type="button"
                    data-testid="sandbox-example-menu-btn"
                    aria-haspopup="menu"
                    aria-expanded={exampleMenuOpen}
                    onClick={() => setExampleMenuOpen((open) => !open)}
                    className="inline-flex items-center gap-1.5 h-9 px-3 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800/80 text-xs font-mono font-semibold text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-700 transition-colors cursor-pointer"
                  >
                    <span>{isVi ? 'Thử ví dụ' : 'Try example'}</span>
                    <ChevronDown
                      className={`h-3.5 w-3.5 transition-transform duration-200 ${
                        exampleMenuOpen ? 'rotate-180' : ''
                      }`}
                      aria-hidden="true"
                    />
                  </button>

                  {exampleMenuOpen && (
                    <div
                      role="menu"
                      data-testid="sandbox-example-menu"
                      className="absolute left-0 mt-1.5 z-30 w-72 sm:w-80 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 shadow-lg p-1.5 space-y-0.5"
                    >
                      {CURATED_SANDBOX_EXAMPLES.map((example) => (
                        <button
                          key={example.id}
                          type="button"
                          role="menuitem"
                          data-testid={`sandbox-example-option-${example.id}`}
                          onClick={() => {
                            handleRawTextChange(example.text);
                            setExampleMenuOpen(false);
                          }}
                          className="w-full text-left px-2.5 py-2 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer"
                        >
                          <div className="text-xs font-semibold text-slate-900 dark:text-slate-100">
                            {isVi ? example.labelVi : example.labelEn}
                          </div>
                          <div className="text-[11px] text-slate-500 dark:text-slate-400">
                            {isVi ? example.descVi : example.descEn}
                          </div>
                        </button>
                      ))}
                    </div>
                  )}
                </div>

                <button
                  type="button"
                  data-testid="sandbox-clear-btn"
                  disabled={!rawRefsText.trim()}
                  onClick={() => handleRawTextChange('')}
                  className="inline-flex items-center gap-1 h-9 px-2.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-xs font-mono font-medium text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white disabled:opacity-40 disabled:cursor-not-allowed transition-colors cursor-pointer"
                >
                  <Eraser className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>{isVi ? 'Xóa' : 'Clear'}</span>
                </button>
              </div>

              <Button
                type="button"
                data-testid="sandbox-verify-submit-btn"
                disabled={
                  verifyingInstant ||
                  !rawRefsText.trim() ||
                  guestLimitExceeded ||
                  rateLimitCountdown > 0
                }
                onClick={() => void handleInstantVerify()}
                className="h-10 px-5 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-semibold"
              >
                {verifyingInstant ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <Zap className="h-4 w-4 text-amber-300 dark:text-amber-700" aria-hidden="true" />
                )}
                <span>
                  {verifyingInstant
                    ? isVi
                      ? 'Đang kiểm tra...'
                      : 'Checking...'
                    : rateLimitCountdown > 0
                      ? isVi
                        ? `Đợi ${rateLimitCountdown}s...`
                        : `Retry in ${rateLimitCountdown}s`
                      : isVi
                        ? 'Kiểm tra trích dẫn ngay'
                        : 'Check Citations Now'}
                </span>
              </Button>
            </div>

            {!isAuthenticated && (
              <div
                data-testid="sandbox-guest-upgrade-strip"
                className="flex flex-wrap items-center justify-between gap-2 pt-2.5 border-t border-slate-200/80 dark:border-slate-800 text-[11px] text-slate-600 dark:text-slate-300"
              >
                <span>
                  {isVi
                    ? 'Cần kiểm tra toàn bộ khóa luận PDF/DOCX hoặc tạo bài mẫu 20 trích dẫn?'
                    : 'Need full PDF/Word manuscript verification or the 20-citation Sample PDF Studio?'}
                </span>
                <Link
                  to="/register?redirect=%2Fsandbox"
                  className="inline-flex items-center gap-1 font-semibold text-slate-900 dark:text-slate-100 underline underline-offset-4 hover:opacity-80 whitespace-nowrap"
                >
                  <span>{isVi ? 'Đăng ký miễn phí' : 'Sign in / Create free account'}</span>
                  <ArrowRight className="h-3 w-3" aria-hidden="true" />
                </Link>
              </div>
            )}
          </div>
        )}

        {/* Instant Verification Loading Skeleton & Results Panel */}
        <CardResize>
          <AnimatePresence mode="wait">
            {verifyingInstant && (
              <m.div
                key="sandbox-verifying-skeleton"
                initial={{ opacity: 0, y: 4 }}
                animate={{ opacity: 1, y: 0, transition: TRANSITION_ENTER }}
                exit={{ opacity: 0, y: -4, transition: TRANSITION_EXIT }}
                data-testid="sandbox-verifying-skeleton"
                role="status"
                aria-live="polite"
                className="mt-4 pt-4 border-t border-slate-200 dark:border-slate-800 space-y-3"
              >
                <div className="flex items-center gap-2 text-xs font-mono text-slate-600 dark:text-slate-300">
                  <Loader2 className="h-3.5 w-3.5 animate-spin text-indigo-600 dark:text-indigo-400" />
                  <span>
                    {isVi
                      ? 'Đang đối chiếu trích dẫn trên 15+ thư viện học thuật...'
                      : 'Cross-checking citations across 15+ academic libraries...'}
                  </span>
                </div>
                <div className="space-y-2 animate-pulse">
                  {[0, 1].map((idx) => (
                    <div
                      key={idx}
                      className="p-3.5 rounded-xl border border-slate-200/80 dark:border-slate-800 bg-slate-50/70 dark:bg-slate-950/50 space-y-2"
                    >
                      <div className="flex items-center gap-2">
                        <div className="h-4 w-10 rounded bg-slate-200 dark:bg-slate-800" />
                        <div className="h-4 w-28 rounded-full bg-slate-200 dark:bg-slate-800" />
                      </div>
                      <div className="h-3 w-4/5 rounded bg-slate-200/80 dark:bg-slate-800/80" />
                      <div className="h-3 w-2/3 rounded bg-slate-200/60 dark:bg-slate-800/60" />
                    </div>
                  ))}
                </div>
              </m.div>
            )}

            {!verifyingInstant && instantResult && (
              <m.div
                key="sandbox-instant-results"
                initial={{ opacity: 0, y: 6 }}
                animate={{ opacity: 1, y: 0, transition: TRANSITION_ENTER }}
                exit={{ opacity: 0, y: -4, transition: TRANSITION_EXIT }}
                data-testid="sandbox-instant-results"
                data-stale={isResultStale ? 'true' : 'false'}
                className="mt-4 pt-4 border-t border-slate-200 dark:border-slate-800 space-y-3"
              >
                {isResultStale && (
                  <div
                    role="status"
                    data-testid="sandbox-stale-banner"
                    className="flex items-center justify-between gap-2 px-3 py-2 rounded-xl border border-amber-200 dark:border-amber-800 bg-amber-50/90 dark:bg-amber-950/60 text-xs text-amber-900 dark:text-amber-200"
                  >
                    <span className="inline-flex items-center gap-1.5">
                      <AlertTriangle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                      <span>
                        {isVi
                          ? 'Nội dung đã thay đổi — kết quả bên dưới thuộc lần kiểm tra trước. Nhấn "Kiểm tra" để cập nhật.'
                          : 'Input has changed — the results below are from a previous check. Run verification again to refresh.'}
                      </span>
                    </span>
                  </div>
                )}

                <div
                  className={
                    isResultStale
                      ? 'space-y-3 opacity-50 pointer-events-none select-none transition-opacity'
                      : 'space-y-3 transition-opacity'
                  }
                >
                  {(() => {
                    const resultsList = instantResult.results ?? [];
                    const summaryMap = (instantResult.summary ?? {}) as Record<
                      string,
                      number | undefined
                    >;
                    const invalidInputCount = resultsList.filter((item) =>
                      Boolean(item.is_invalid_input),
                    ).length;
                    const allInvalidInput =
                      resultsList.length > 0 && invalidInputCount === resultsList.length;
                    const verifiedCount = summaryMap.verified ?? 0;
                    const hallucCount = summaryMap.suspected_hallucination ?? 0;
                    const rawUnresolved =
                      summaryMap.unresolved ??
                      resultsList.filter((item) => item.label === 'unresolved').length;
                    const unresolvedCount = Math.max(0, rawUnresolved - invalidInputCount);
                    const resItems = resultsList.filter((item) => item.label === 'resource');
                    const resourceTotal = summaryMap.resource ?? resItems.length;
                    const legalCount = resItems.filter((item) =>
                      isLegalStatuteVerdict(item),
                    ).length;
                    const webCount = Math.max(0, resourceTotal - legalCount);
                    const incompleteFromResults = resultsList.filter(
                      (item) =>
                        item.label === 'metadata_error' &&
                        (item.triggered_rules ?? []).includes('R-INCOMPLETE-METADATA'),
                    ).length;
                    const incompleteCount =
                      summaryMap.incomplete_metadata ?? incompleteFromResults;
                    const rawMetaErr = summaryMap.metadata_error ?? 0;
                    const totalExpected = instantResult.total ?? resultsList.length;
                    const sumIfSeparate =
                      verifiedCount +
                      rawMetaErr +
                      incompleteCount +
                      hallucCount +
                      rawUnresolved +
                      resourceTotal;
                    const metadataErrorCount =
                      incompleteCount > 0 &&
                      (summaryMap.incomplete_metadata === undefined ||
                        (totalExpected > 0 && sumIfSeparate > totalExpected))
                        ? Math.max(0, rawMetaErr - incompleteCount)
                        : rawMetaErr;

                    const hasApplicableLayer1 = resultsList.some(
                      (item) =>
                        normalizeMappingStatusKey(item.mapping_status) !== 'not_applicable',
                    );

                    const elapsedDisplay =
                      typeof instantResult.elapsed_seconds === 'number' &&
                      instantResult.elapsed_seconds < 0.1
                        ? '< 0.1s'
                        : `${Number(instantResult.elapsed_seconds ?? 0).toFixed(1)}s`;

                    const verifiedDisplay = getVerdictDisplay('verified', lang);
                    const mismatchDisplay = getVerdictDisplay('metadata_error', lang);
                    const notFoundDisplay = getVerdictDisplay('suspected_hallucination', lang);
                    const unresolvedDisplay = getVerdictDisplay('unresolved', lang);

                    return (
                      <>
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex flex-wrap items-center gap-2 text-xs font-mono">
                            <Badge
                              data-testid="sandbox-elapsed-badge"
                              className="inline-flex items-center gap-1 bg-primary text-primary-foreground"
                            >
                              <Clock className="h-3 w-3 shrink-0" aria-hidden="true" />
                              <span>{elapsedDisplay}</span>
                            </Badge>

                            {!allInvalidInput && (
                              <>
                                <span className="px-2.5 py-1 rounded-lg border bg-emerald-50 border-emerald-200 dark:bg-emerald-950 dark:border-emerald-800 text-emerald-700 dark:text-emerald-300 font-semibold">
                                  {verifiedDisplay.label}: {verifiedCount}
                                </span>
                                <span className="px-2.5 py-1 rounded-lg border bg-amber-50 border-amber-200 dark:bg-amber-950 dark:border-amber-800 text-amber-800 dark:text-amber-300 font-semibold">
                                  {mismatchDisplay.label}: {metadataErrorCount}
                                </span>
                                {incompleteCount > 0 && (
                                  <span
                                    data-testid="sandbox-summary-incomplete"
                                    className="px-2.5 py-1 rounded-lg border bg-amber-100/80 border-amber-200 dark:bg-amber-950/80 dark:border-amber-800 text-amber-800 dark:text-amber-200 font-semibold"
                                  >
                                    {isVi ? 'Thiếu quy cách' : 'Incomplete Ref'}: {incompleteCount}
                                  </span>
                                )}
                                <span className="px-2.5 py-1 rounded-lg border bg-red-50 border-red-200 dark:bg-red-950 dark:border-red-800 text-red-700 dark:text-red-300 font-semibold">
                                  {notFoundDisplay.label}: {hallucCount}
                                </span>
                                {unresolvedCount > 0 && (
                                  <span
                                    data-testid="sandbox-summary-unresolved"
                                    className="px-2.5 py-1 rounded-lg border bg-slate-100 border-slate-200 dark:bg-slate-800 dark:border-slate-700 text-slate-700 dark:text-slate-300 font-semibold"
                                  >
                                    {unresolvedDisplay.label}: {unresolvedCount}
                                  </span>
                                )}
                                {webCount > 0 && (
                                  <span
                                    data-testid="sandbox-summary-resource"
                                    className="px-2.5 py-1 rounded-lg border bg-violet-50 border-violet-200 dark:bg-violet-950 dark:border-violet-800 text-violet-700 dark:text-violet-300 font-semibold"
                                  >
                                    {isVi ? 'Nguồn Web' : 'Web Source'}: {webCount}
                                  </span>
                                )}
                                {legalCount > 0 && (
                                  <span
                                    data-testid="sandbox-summary-legal"
                                    className="px-2.5 py-1 rounded-lg border bg-indigo-50 border-indigo-200 dark:bg-indigo-950 dark:border-indigo-800 text-indigo-700 dark:text-indigo-300 font-semibold"
                                  >
                                    {isVi ? 'Văn bản Pháp luật' : 'Legal Statute'}: {legalCount}
                                  </span>
                                )}
                              </>
                            )}

                            {invalidInputCount > 0 && (
                              <span
                                data-testid="sandbox-summary-invalid"
                                className="px-2.5 py-1 rounded-lg border bg-amber-50 border-amber-200 dark:bg-amber-950 dark:border-amber-800 text-amber-800 dark:text-amber-200 font-semibold"
                              >
                                {isVi ? 'Đầu vào chưa hợp lệ' : 'Invalid Input'}:{' '}
                                {invalidInputCount}
                              </span>
                            )}

                            {hasApplicableLayer1 && (
                              <span
                                data-testid="sandbox-summary-layer1"
                                className="px-2.5 py-1 rounded-lg border bg-violet-50 border-violet-200 dark:bg-violet-950 dark:border-violet-800 text-violet-700 dark:text-violet-300 font-semibold"
                              >
                                {isVi
                                  ? 'Lỗi liên kết trong bài ↔ danh mục'
                                  : 'In-text ↔ Ref Linking Issues'}
                                : {instantResult.summary.layer1_linking_issues}
                              </span>
                            )}
                          </div>

                          {!allInvalidInput && instantResult.remediation?.combined_bibtex && (
                            <button
                              type="button"
                              data-testid="sandbox-copy-bibtex-btn"
                              onClick={() => void handleCopyCombinedBibtex()}
                              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-mono font-semibold border border-slate-200 dark:border-slate-700 bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-[#FBFAF6] hover:bg-indigo-50 dark:hover:bg-slate-700 transition-colors cursor-pointer"
                            >
                              <IconSwap
                                active={copiedBibtex}
                                iconA={
                                  <Copy className="h-3.5 w-3.5 text-indigo-600 dark:text-[#FBFAF6]" />
                                }
                                iconB={
                                  <Check className="h-3.5 w-3.5 text-emerald-600 dark:text-emerald-300" />
                                }
                              />
                              <TextMorph
                                text={
                                  copiedBibtex
                                    ? isVi
                                      ? 'Đã sao chép BibTeX!'
                                      : 'Copied BibTeX!'
                                    : isVi
                                      ? 'Sao chép BibTeX chuẩn hóa'
                                      : 'Copy Standardized BibTeX'
                                }
                              />
                            </button>
                          )}
                        </div>

                        <div className="relative">
                          <div
                            className={
                              resultsList.length > 5
                                ? 'grid grid-cols-1 gap-2.5 max-h-[720px] overflow-y-auto pr-1 pb-10'
                                : 'grid grid-cols-1 gap-2.5 pb-2'
                            }
                          >
                            {resultsList.map((r, rIdx) => {
                              const rWithStance = r as SandboxVerdictWithStance;
                              const cardKey = `${r.index}-${rIdx}`;
                              const isInvalid = Boolean(r.is_invalid_input);
                              const isVer = !isInvalid && r.label === 'verified';
                              const isRes = !isInvalid && r.label === 'resource';
                              const isHalluc = !isInvalid && r.label === 'suspected_hallucination';
                              const isRetracted =
                                !isInvalid &&
                                (Boolean(r.is_retracted || r.features?.is_retracted) ||
                                  (r.triggered_rules ?? []).includes('R-RETRACTED-PAPER'));
                              const isUrlMismatch =
                                !isInvalid &&
                                (r.triggered_rules ?? []).includes('R-URL-CONTENT-MISMATCH');

                              const mappingKey = normalizeMappingStatusKey(r.mapping_status);
                              const isLayer1Applicable =
                                !isInvalid && mappingKey !== 'not_applicable';
                              const hasL1Issue = isLayer1Applicable && mappingKey !== 'matched';
                              const mappingDisplay = getMappingStatusDisplay(r.mapping_status, lang);

                              const rawHtmlMeta = (r.html_meta ?? r.features?.html_meta ?? null) as
                                | Record<string, unknown>
                                | null;
                              const fallbackHtmlTitle =
                                [
                                  rawHtmlMeta?.page_title,
                                  rawHtmlMeta?.citation_title,
                                  rawHtmlMeta?.og_title,
                                  rawHtmlMeta?.dc_title,
                                  rawHtmlMeta?.title,
                                  rawHtmlMeta?.observed_title,
                                ]
                                  .find(
                                    (val): val is string =>
                                      typeof val === 'string' && val.trim().length > 0,
                                  )
                                  ?.trim() ?? null;
                              const extractedWeb = extractObservedWebMeta(r);
                              const observedWeb = extractedWeb?.title
                                ? extractedWeb
                                : fallbackHtmlTitle
                                  ? {
                                      title: fallbackHtmlTitle,
                                      venue:
                                        extractedWeb?.venue ??
                                        (typeof rawHtmlMeta?.site_name === 'string'
                                          ? rawHtmlMeta.site_name
                                          : null),
                                      authors: extractedWeb?.authors ?? [],
                                      year: extractedWeb?.year ?? null,
                                      isArchived:
                                        extractedWeb?.isArchived ??
                                        r.url_status === 'archived_alive',
                                    }
                                  : extractedWeb;
                              const nonWebSources = (r.matched_sources ?? []).filter(
                                (s) =>
                                  s.source !== 'web_html_meta' && s.source !== 'wayback_html_meta',
                              );
                              const primarySource =
                                (r.matched_source &&
                                r.matched_source.source !== 'web_html_meta' &&
                                r.matched_source.source !== 'wayback_html_meta'
                                  ? r.matched_source
                                  : null) ??
                                (nonWebSources.length > 0 ? nonWebSources[0] : null);
                              const rawUrlStatus = r.url_status ?? r.features?.url_status;
                              const hasArchiveFallback =
                                Boolean(r.archive_url || r.features?.archive_url) ||
                                (r.triggered_rules ?? []).includes('R-WAYBACK-ARCHIVED');
                              const urlStatus =
                                rawUrlStatus === 'archived_alive' ||
                                (hasArchiveFallback &&
                                  rawUrlStatus !== 'alive' &&
                                  rawUrlStatus !== 'restricted_alive')
                                  ? 'archived_alive'
                                  : rawUrlStatus === 'alive' ||
                                      rawUrlStatus === 'restricted_alive' ||
                                      rawUrlStatus === 'dead_link' ||
                                      rawUrlStatus === 'fake_domain' ||
                                      rawUrlStatus === 'unchecked'
                                    ? rawUrlStatus
                                    : null;
                              const markerDisplay =
                                r.composite_label || r.sub_index || r.numeric_index != null
                                  ? getCitationMarkerLabel(r, r.index ? r.index - 1 : rIdx)
                                  : `#${r.index}`;

                              const verdictForExplain: Verdict = {
                                citation_id: `sandbox-${r.index}`,
                                citation_raw: r.citation_raw,
                                mapping_status: (r.mapping_status ||
                                  'matched') as Verdict['mapping_status'],
                                mapping_confidence: 1,
                                label: r.label as ValidationLabel,
                                confidence: r.confidence ?? 1,
                                reasoning: r.reasoning || '',
                                triggered_rules: r.triggered_rules ?? [],
                                mismatched_fields: r.mismatched_fields ?? [],
                                matched_sources:
                                  r.matched_sources ?? (r.matched_source ? [r.matched_source] : []),
                                url_status: r.url_status ?? r.features?.url_status ?? null,
                                url_status_code:
                                  r.url_status_code ?? r.features?.url_status_code ?? null,
                                archive_url: r.archive_url ?? r.features?.archive_url ?? null,
                                cited_url: r.cited_url ?? null,
                                html_meta: r.html_meta ?? r.features?.html_meta ?? null,
                                is_retracted: isRetracted,
                                composite_label: r.composite_label ?? null,
                                numeric_index: r.numeric_index ?? null,
                                sub_index: r.sub_index ?? null,
                                features: r.features,
                                is_overridden: false,
                              };

                              const rawExplanation = isVi
                                ? r.reasoning_vi || r.reasoning
                                : r.reasoning_en || r.reasoning;
                              const explanationText = formatSandboxExplanation(
                                rawExplanation,
                                verdictForExplain,
                                lang,
                              );

                              const rulesList = r.triggered_rules ?? [];
                              const isTechExpanded = Boolean(expandedTechCards[cardKey]);

                              // [SANDBOX-05] NEVER show "Official source found" on suspected_hallucination cards
                              const showObservedMeta =
                                !isInvalid &&
                                ((!isHalluc && Boolean(observedWeb || primarySource)) ||
                                  (isHalluc && isUrlMismatch && Boolean(observedWeb?.title)));

                              // [SANDBOX-09] Confidence %, field-level diff pills, clickable DOI/source link, Copy Fixed APA / BibTeX
                              const confidencePct =
                                !isInvalid && typeof r.confidence === 'number' && r.confidence > 0
                                  ? Math.round(r.confidence * 100)
                                  : null;
                              const diffPills =
                                !isInvalid && !isHalluc
                                  ? buildFieldDiffPills(r, primarySource, lang)
                                  : [];
                              const externalSourceLink =
                                !isInvalid && !isHalluc
                                  ? resolveSafeExternalSourceUrl(primarySource)
                                  : null;
                              const remediationEntry =
                                instantResult.remediation?.entries?.find(
                                  (entry) => entry.index === r.index,
                                ) ?? instantResult.remediation?.entries?.[rIdx];
                              const fixedApaText =
                                !isInvalid && !isHalluc
                                  ? r.remediated_apa?.trim() ||
                                    remediationEntry?.apa?.trim() ||
                                    remediationEntry?.remediated_text?.trim() ||
                                    buildFallbackApaFromSource(primarySource)
                                  : null;
                              const cardBibtexText =
                                !isInvalid && !isHalluc
                                  ? remediationEntry?.bibtex?.trim() ||
                                    buildFallbackBibtexFromSource(primarySource, r.index)
                                  : null;

                              // [SANDBOX-08] Stance & Best Evidence Sentence from claim_context
                              const stanceLabelRaw =
                                rWithStance.stance_label ?? r.features?.stance_label ?? null;
                              const bestEvidenceSentence =
                                rWithStance.best_evidence_sentence ??
                                r.features?.best_evidence_sentence ??
                                null;
                              const stanceDisplay = !isInvalid
                                ? getStanceDisplay(stanceLabelRaw, lang)
                                : null;

                              const localizedMappingNote = localizeMappingNote(r.mapping_note, lang);
                              const normalizedVenue = normalizeVenueDisplay(
                                observedWeb?.venue || primarySource?.venue,
                              );

                              return (
                                <div
                                  key={cardKey}
                                  data-testid={`sandbox-result-card-${r.index}`}
                                  data-verdict-label={isInvalid ? 'invalid_input' : r.label}
                                  className={`p-3 rounded-xl border text-xs space-y-1.5 ${
                                    isInvalid
                                      ? 'bg-amber-50/70 dark:bg-amber-950/30 border-amber-200 dark:border-amber-800'
                                      : isHalluc || isRetracted
                                        ? 'bg-red-50/70 dark:bg-red-950/30 border-red-200 dark:border-red-800'
                                        : isRes && !hasL1Issue
                                          ? 'bg-violet-50/60 dark:bg-violet-950/25 border-violet-200 dark:border-violet-800'
                                          : !isVer || hasL1Issue
                                            ? 'bg-amber-50/70 dark:bg-amber-950/30 border-amber-200 dark:border-amber-800'
                                            : 'bg-emerald-50/50 dark:bg-emerald-950/20 border-emerald-200 dark:border-emerald-800'
                                  }`}
                                >
                                  <div className="flex flex-wrap items-center justify-between gap-2">
                                    <div className="flex flex-wrap items-center gap-2 font-mono font-bold">
                                      <span>{markerDisplay}</span>
                                      {renderVerdictPill(r.label, r.triggered_rules, isInvalid)}
                                      {confidencePct !== null && (
                                        <span
                                          data-testid={`sandbox-confidence-pill-${r.index}`}
                                          className="px-2 py-0.5 rounded-full text-[10px] font-mono font-semibold bg-white/80 dark:bg-slate-900/80 text-slate-700 dark:text-slate-300 border border-slate-200/90 dark:border-slate-700"
                                        >
                                          {isVi
                                            ? `Tin cậy ${confidencePct}%`
                                            : `${confidencePct}% confidence`}
                                        </span>
                                      )}
                                      {isRetracted && (
                                        <span
                                          data-testid={`sandbox-retracted-pill-${r.index}`}
                                          className="px-2 py-0.5 rounded text-[10px] font-bold bg-red-600 text-white border border-red-700"
                                        >
                                          {isVi ? 'ĐÃ RÚT BÀI' : 'RETRACTED'}
                                        </span>
                                      )}
                                      {!isInvalid && urlStatus && (
                                        <span
                                          data-testid={`sandbox-url-status-${r.index}`}
                                          className={`px-2 py-0.5 rounded text-[10px] border ${
                                            isUrlMismatch
                                              ? 'bg-amber-100 text-amber-800 border-amber-300 dark:bg-amber-950 dark:text-amber-300 dark:border-amber-800'
                                              : urlStatus === 'unchecked'
                                                ? 'bg-slate-100 text-slate-600 border-slate-200 dark:bg-slate-800 dark:text-slate-300 dark:border-slate-700'
                                                : urlStatus === 'alive'
                                                  ? 'bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-950 dark:text-emerald-300 dark:border-emerald-800'
                                                  : urlStatus === 'restricted_alive' ||
                                                      urlStatus === 'archived_alive'
                                                    ? 'bg-amber-50 text-amber-800 border-amber-200 dark:bg-amber-950 dark:text-amber-300 dark:border-amber-800'
                                                    : 'bg-red-50 text-red-700 border-red-200 dark:bg-red-950 dark:text-red-300 dark:border-red-800'
                                          }`}
                                        >
                                          {isUrlMismatch
                                            ? isVi
                                              ? 'Nội dung trang không khớp'
                                              : 'Page content mismatch'
                                            : urlStatus === 'unchecked'
                                              ? isVi
                                                ? 'Đã khớp học thuật'
                                                : 'Academic Match'
                                              : urlStatus === 'alive'
                                                ? isVi
                                                  ? 'Đường dẫn hoạt động'
                                                  : 'Link works'
                                                : urlStatus === 'restricted_alive'
                                                  ? isVi
                                                    ? 'Trang web hạn chế truy cập tự động'
                                                    : 'Site restricts automated checks'
                                                  : urlStatus === 'archived_alive'
                                                    ? isVi
                                                      ? 'Bản lưu trữ web'
                                                      : 'Web archive copy'
                                                    : urlStatus === 'dead_link'
                                                      ? isVi
                                                        ? 'Liên kết không truy cập được'
                                                        : 'Link unreachable'
                                                      : isVi
                                                        ? 'Liên kết không hợp lệ'
                                                        : 'Invalid link'}
                                        </span>
                                      )}
                                      {isLayer1Applicable && (
                                        <span
                                          data-testid={`sandbox-layer1-badge-${r.index}`}
                                          className={`px-2 py-0.5 rounded text-[10px] font-medium ${
                                            hasL1Issue
                                              ? 'bg-violet-600 text-white'
                                              : 'bg-slate-200/80 dark:bg-slate-800 text-slate-700 dark:text-slate-300'
                                          }`}
                                        >
                                          {isVi ? 'Liên kết' : 'Link'}: {mappingDisplay.label}
                                        </span>
                                      )}
                                    </div>

                                    {!isInvalid && rulesList.length > 0 && (
                                      <button
                                        type="button"
                                        data-testid={`sandbox-tech-toggle-${r.index}`}
                                        aria-expanded={isTechExpanded}
                                        onClick={() => toggleTechCard(cardKey)}
                                        className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md font-mono text-[11px] text-slate-600 dark:text-slate-300 hover:bg-slate-200/70 dark:hover:bg-slate-800 transition-colors cursor-pointer"
                                      >
                                        <span>
                                          {isVi ? 'Chi tiết kỹ thuật' : 'Technical details'}
                                        </span>
                                        <ChevronDown
                                          className={`h-3 w-3 transition-transform duration-200 ${
                                            isTechExpanded ? 'rotate-180' : ''
                                          }`}
                                          aria-hidden="true"
                                        />
                                      </button>
                                    )}
                                  </div>

                                  <p className="font-mono text-[11px] text-slate-800 dark:text-slate-200 break-words [overflow-wrap:anywhere]">
                                    {r.citation_raw}
                                  </p>

                                  {/* Inline Field-Level Diff Pills ([SANDBOX-09]) */}
                                  {diffPills.length > 0 && (
                                    <div
                                      data-testid={`sandbox-diff-pills-${r.index}`}
                                      className="flex flex-wrap items-center gap-1.5"
                                    >
                                      {diffPills.map((pill) => (
                                        <span
                                          key={pill}
                                          className="inline-flex items-center px-2 py-0.5 rounded-md font-mono text-[10.5px] font-semibold bg-amber-100/90 text-amber-900 border border-amber-300/90 dark:bg-amber-950/70 dark:text-amber-200 dark:border-amber-800"
                                        >
                                          {pill}
                                        </span>
                                      ))}
                                    </div>
                                  )}

                                  {showObservedMeta && (
                                    <div
                                      data-testid={`sandbox-observed-meta-${r.index}`}
                                      className={`px-2.5 py-1.5 rounded-lg border font-mono text-[11px] space-y-0.5 ${
                                        isUrlMismatch
                                          ? 'bg-amber-100/70 dark:bg-amber-950/50 border-amber-300 dark:border-amber-800 text-amber-900 dark:text-amber-200'
                                          : isRes
                                            ? 'bg-white/80 dark:bg-slate-900/70 border-violet-200/80 dark:border-violet-800/70 text-slate-700 dark:text-slate-200'
                                            : 'bg-white/80 dark:bg-slate-900/70 border-slate-200/80 dark:border-slate-700/80 text-slate-700 dark:text-slate-200'
                                      }`}
                                    >
                                      {isUrlMismatch && observedWeb?.title ? (
                                        <div className="font-semibold">
                                          {isVi
                                            ? `Tiêu đề trang đích thực tế: "${observedWeb.title}"`
                                            : `Observed web page title: "${observedWeb.title}"`}
                                        </div>
                                      ) : !isHalluc && (observedWeb?.title || primarySource?.title) ? (
                                        <div className="font-semibold">
                                          {observedWeb?.title
                                            ? isVi
                                              ? 'Thông tin trên trang web: '
                                              : 'Found on web page: '
                                            : isVi
                                              ? 'Thông tin bài báo gốc: '
                                              : 'Official source found: '}
                                          {observedWeb?.title || primarySource?.title}
                                        </div>
                                      ) : null}
                                      {!isHalluc && (
                                        <div className="text-[10px] text-slate-500 dark:text-slate-400">
                                          {[
                                            (observedWeb?.authors?.length
                                              ? observedWeb.authors.join(', ')
                                              : primarySource?.authors?.join(', ')) || null,
                                            observedWeb?.year || primarySource?.year || null,
                                            normalizedVenue,
                                            primarySource?.source
                                              ? getSourceDisplayName(primarySource.source, lang, {
                                                  triggered_rules: r.triggered_rules,
                                                  external_ids: primarySource.external_ids,
                                                  venue: primarySource.venue,
                                                  title: primarySource.title,
                                                })
                                              : observedWeb
                                                ? getSourceDisplayName(
                                                    observedWeb.isArchived
                                                      ? 'wayback_html_meta'
                                                      : 'web_html_meta',
                                                    lang,
                                                  )
                                                : null,
                                          ]
                                            .filter(Boolean)
                                            .join(' · ')}
                                        </div>
                                      )}
                                    </div>
                                  )}

                                  {/* Claim vs. Abstract Stance & Best Evidence Strip ([SANDBOX-08]) */}
                                  {(stanceDisplay || bestEvidenceSentence) && (
                                    <div
                                      data-testid={`sandbox-stance-evidence-${r.index}`}
                                      className="px-2.5 py-2 rounded-lg border border-slate-200/90 dark:border-slate-700/90 bg-white/80 dark:bg-slate-900/70 space-y-1"
                                    >
                                      <div className="flex flex-wrap items-center gap-2">
                                        <span className="text-[10px] font-mono font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
                                          {isVi ? 'Đối chiếu nhận định' : 'Claim vs. Abstract'}
                                        </span>
                                        {stanceDisplay && (
                                          <span
                                            className={`px-2 py-0.5 rounded-full text-[10px] font-semibold border ${stanceDisplay.className}`}
                                          >
                                            {stanceDisplay.label}
                                          </span>
                                        )}
                                      </div>
                                      {bestEvidenceSentence && (
                                        <p className="text-[11px] italic text-slate-700 dark:text-slate-200 leading-relaxed">
                                          “{bestEvidenceSentence}”
                                        </p>
                                      )}
                                    </div>
                                  )}

                                  <p className="text-[11px] text-slate-600 dark:text-slate-300 break-words [overflow-wrap:anywhere] leading-relaxed">
                                    {explanationText}
                                    {isLayer1Applicable && localizedMappingNote
                                      ? ` · ${localizedMappingNote}`
                                      : ''}
                                  </p>

                                  {/* Scholarly Action Row: Clickable DOI/Source + Copy Fixed APA + Copy BibTeX ([SANDBOX-09/12]) */}
                                  {(externalSourceLink || fixedApaText || cardBibtexText) && (
                                    <div className="flex flex-wrap items-center gap-2 pt-1">
                                      {externalSourceLink && (
                                        <a
                                          href={externalSourceLink.href}
                                          target="_blank"
                                          rel="noopener noreferrer"
                                          data-testid={`sandbox-source-link-${r.index}`}
                                          className="inline-flex items-center gap-1 px-2 py-1 rounded-md border border-slate-200 dark:border-slate-700 bg-white/90 dark:bg-slate-900 text-[10.5px] font-mono font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors"
                                        >
                                          <ExternalLink className="h-3 w-3 shrink-0" aria-hidden="true" />
                                          <span className="max-w-[200px] truncate">
                                            {externalSourceLink.label}
                                          </span>
                                        </a>
                                      )}
                                      {fixedApaText && (
                                        <button
                                          type="button"
                                          data-testid={`sandbox-copy-apa-${r.index}`}
                                          onClick={() =>
                                            void handleCopyCardCitation(cardKey, 'apa', fixedApaText)
                                          }
                                          className="inline-flex items-center gap-1 px-2 py-1 rounded-md border border-slate-200 dark:border-slate-700 bg-white/90 dark:bg-slate-900 text-[10.5px] font-mono font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer"
                                        >
                                          {copiedCardKeys[cardKey] === 'apa' ? (
                                            <Check
                                              className="h-3 w-3 text-emerald-600 dark:text-emerald-300 shrink-0"
                                              aria-hidden="true"
                                            />
                                          ) : (
                                            <Copy className="h-3 w-3 shrink-0" aria-hidden="true" />
                                          )}
                                          <span>
                                            {copiedCardKeys[cardKey] === 'apa'
                                              ? isVi
                                                ? 'Đã chép APA!'
                                                : 'Copied APA!'
                                              : isVi
                                                ? 'Chép APA chuẩn'
                                                : 'Copy Fixed APA'}
                                          </span>
                                        </button>
                                      )}
                                      {cardBibtexText && (
                                        <button
                                          type="button"
                                          data-testid={`sandbox-copy-card-bibtex-${r.index}`}
                                          onClick={() =>
                                            void handleCopyCardCitation(
                                              cardKey,
                                              'bibtex',
                                              cardBibtexText,
                                            )
                                          }
                                          className="inline-flex items-center gap-1 px-2 py-1 rounded-md border border-slate-200 dark:border-slate-700 bg-white/90 dark:bg-slate-900 text-[10.5px] font-mono font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer"
                                        >
                                          {copiedCardKeys[cardKey] === 'bibtex' ? (
                                            <Check
                                              className="h-3 w-3 text-emerald-600 dark:text-emerald-300 shrink-0"
                                              aria-hidden="true"
                                            />
                                          ) : (
                                            <Copy className="h-3 w-3 shrink-0" aria-hidden="true" />
                                          )}
                                          <span>
                                            {copiedCardKeys[cardKey] === 'bibtex'
                                              ? isVi
                                                ? 'Đã chép BibTeX!'
                                                : 'Copied BibTeX!'
                                              : isVi
                                                ? 'Chép BibTeX'
                                                : 'Copy BibTeX'}
                                          </span>
                                        </button>
                                      )}
                                    </div>
                                  )}

                                  {!isInvalid && isTechExpanded && rulesList.length > 0 && (
                                    <div
                                      data-testid={`sandbox-tech-panel-${r.index}`}
                                      className="mt-1.5 pt-2 border-t border-slate-200/80 dark:border-slate-800 space-y-1.5 text-[11px]"
                                    >
                                      <div className="font-semibold text-[10.5px] uppercase tracking-wider text-slate-500 dark:text-slate-400">
                                        {isVi ? 'Chi tiết các bước đối chiếu' : 'Verification Checks Applied'}
                                      </div>
                                      <ul className="space-y-1">
                                        {Array.from(
                                          new Set(
                                            rulesList
                                              .map((rule) => getRuleDisplayName(rule, lang))
                                              .filter(Boolean),
                                          ),
                                        ).map((ruleLabel) => (
                                          <li
                                            key={ruleLabel}
                                            className="flex items-start gap-2 text-slate-600 dark:text-slate-300 leading-relaxed"
                                          >
                                            <span
                                              aria-hidden="true"
                                              className="mt-1.5 h-1.5 w-1.5 rounded-full bg-indigo-500/80 dark:bg-indigo-400/80 shrink-0"
                                            />
                                            <span>{ruleLabel}</span>
                                          </li>
                                        ))}
                                      </ul>
                                    </div>
                                  )}
                                </div>
                              );
                            })}
                          </div>

                          {resultsList.length > 5 && (
                            <div
                              data-testid="sandbox-results-scroll-hint"
                              aria-hidden="true"
                              className="pointer-events-none absolute inset-x-0 bottom-0 h-12 bg-gradient-to-t from-white via-white/85 to-transparent dark:from-slate-900 dark:via-slate-900/85 flex items-end justify-center pb-1.5"
                            >
                              <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-slate-100/95 dark:bg-slate-800/95 border border-slate-200 dark:border-slate-700 font-mono text-[10px] text-slate-600 dark:text-slate-300 shadow-sm">
                                <ChevronDown className="h-3 w-3" />
                                <span>
                                  {isVi
                                    ? `Cuộn để xem đủ ${resultsList.length} kết quả`
                                    : `Scroll to see all ${resultsList.length} results`}
                                </span>
                              </span>
                            </div>
                          )}
                        </div>

                        <DecisionSupportBanner variant="compact" lang={lang} />
                      </>
                    );
                  })()}
                </div>
              </m.div>
            )}
          </AnimatePresence>
        </CardResize>
      </div>

      <UpgradeModal
        open={upgradeOpen}
        onOpenChange={setUpgradeOpen}
        featureName={
          isVi
            ? 'Tạo & Kiểm tra bài mẫu PDF'
            : 'Sample PDF Verification'
        }
      />
    </Card>
  );
}
