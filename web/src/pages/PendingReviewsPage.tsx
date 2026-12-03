import { useEffect, useState, useCallback, useMemo, useRef } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import {
  ClipboardCheck,
  ExternalLink,
  AlertCircle,
  Loader2,
  AlertTriangle,
  Check,
  Flag,
  ArrowRight,
  User as UserIcon,
  GraduationCap,
  Layers,
  List,
  RotateCcw,
  Search,
  X,
  ArrowUpDown,
  ChevronLeft,
  ChevronRight,
  ShieldAlert,
  BookOpen,
} from 'lucide-react';
import {
  api,
  type PendingVerdict,
  type Class,
  type ValidationLabel,
} from '@/api/client';
import {
  formatUserError,
  getVerdictDisplay,
  resolveAcademicLang,
} from '@/lib/academicTaxonomy';
import {
  extractObservedWebMeta,
  getCitationMarkerLabel,
  isUrlResource,
} from '@/lib/verdictExplanation';
import {
  getTeacherReviewGuidance,
  type ReviewSeverityKey,
  type TeacherReviewGuidance,
} from '@/lib/teacherGuidance';
import { useToast } from '@/contexts/ToastContext';
import { toSafeExternalHref } from '@/lib/utils';
import { DecisionSupportBanner } from '@/components/DecisionSupportBanner';
import { FileFormatIcon } from '@/components/FileFormatIcon';
import { VerdictBadge } from '@/components/VerdictBadge';
import { Card } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Alert, AlertDescription } from '@/components/ui/alert';
import {
  StudioWindowHeader,
  SlidingFilterPills,
} from '@/components/ui/studio-visuals';
import {
  AccordionExpand,
  DonutChart,
  NumberPopIn,
  SuccessCheck,
  SymmetricChevron,
} from '@/components/ui/transitions';
import {
  m,
  AnimatePresence,
  TRANSITION_EXIT,
} from '@/components/ui/motion-primitives';

export const REVIEWS_PAGE_SIZE = 50;

type SeverityFilter = 'all' | ReviewSeverityKey;
type QueueViewMode = 'grouped' | 'flat';
type ReviewSortMode = 'urgent' | 'newest' | 'paper';
type ReviewStatusTab = 'pending' | 'resolved' | 'all';

interface RationaleChipSpec {
  id: string;
  en: string;
  vi: string;
}

const APPROVE_RATIONALE_CHIPS: RationaleChipSpec[] = [
  {
    id: 'verified_publisher_pdf',
    en: 'Verified publisher PDF',
    vi: 'Đã đối chiếu PDF gốc từ nhà xuất bản',
  },
  {
    id: 'minor_typo',
    en: 'Minor punctuation/title typo',
    vi: 'Lỗi chính tả/dấu câu nhẹ ở tiêu đề',
  },
  {
    id: 'print_archival',
    en: 'Print / archival source',
    vi: 'Nguồn bản in / tài liệu lưu trữ',
  },
];

const FLAG_RATIONALE_CHIPS: RationaleChipSpec[] = [
  {
    id: 'confirmed_fabricated',
    en: 'Confirmed fabricated source',
    vi: 'Xác nhận nguồn không tồn tại / bịa đặt',
  },
  {
    id: 'metadata_discrepancy',
    en: 'Incorrect author, year, or venue',
    vi: 'Sai thông tin tác giả, năm hoặc nơi xuất bản',
  },
  {
    id: 'confirmed_retracted',
    en: 'Confirmed retracted publication',
    vi: 'Xác nhận bài báo gốc đã bị rút bỏ',
  },
  {
    id: 'missing_bibliographic_info',
    en: 'Missing required bibliographic details',
    vi: 'Thiếu thông tin thư mục bắt buộc',
  },
];

function isHighRiskDismissal(
  item: PendingVerdict,
  actionType: 'approve' | 'flag',
  targetLabel: ValidationLabel,
): boolean {
  if (actionType !== 'approve') return false;
  const isRetracted =
    Boolean(item.is_retracted) ||
    Boolean(item.triggered_rules?.includes('R-RETRACTED-PAPER'));
  if (isRetracted) return true;
  const origLabel = normalizeOriginalLabel(String(item.label));
  return origLabel === 'suspected_hallucination' && targetLabel === 'verified';
}

function getDefaultRoutineChip(
  item: PendingVerdict,
  actionType: 'approve' | 'flag',
): RationaleChipSpec {
  const isRetracted =
    Boolean(item.is_retracted) ||
    Boolean(item.triggered_rules?.includes('R-RETRACTED-PAPER'));
  const origLabel = normalizeOriginalLabel(String(item.label));
  if (actionType === 'approve') {
    if (origLabel === 'metadata_error') {
      return APPROVE_RATIONALE_CHIPS[1]; // Minor punctuation/title typo
    }
    if (origLabel === 'unresolved') {
      return APPROVE_RATIONALE_CHIPS[2]; // Print / archival source
    }
    return APPROVE_RATIONALE_CHIPS[0]; // Verified publisher PDF
  }
  if (isRetracted) {
    return FLAG_RATIONALE_CHIPS[2]; // Confirmed retracted publication
  }
  if (origLabel === 'suspected_hallucination') {
    return FLAG_RATIONALE_CHIPS[0]; // Confirmed fabricated source
  }
  if (item.triggered_rules?.includes('R-INCOMPLETE-METADATA')) {
    return FLAG_RATIONALE_CHIPS[3]; // Missing required bibliographic details
  }
  return FLAG_RATIONALE_CHIPS[1]; // Incorrect author, year, or venue
}

interface EnrichedPendingItem {
  item: PendingVerdict;
  guidance: TeacherReviewGuidance;
  studentLabel: string | null;
  className: string | null;
}

interface SubmissionReviewGroup {
  essayId: number;
  filename: string;
  studentLabel: string | null;
  className: string | null;
  items: EnrichedPendingItem[];
}

interface PendingConfirmDraft {
  verdictId: number;
  actionType: 'approve' | 'flag';
  targetLabel: ValidationLabel;
  selectedChipId: string | null;
  note: string;
}

const SEVERITY_PRIORITY: Record<ReviewSeverityKey, number> = {
  critical: 0,
  warning: 1,
  incomplete: 2,
  uncertain: 3,
};

const SEVERITY_ACCENT_BAR: Record<ReviewSeverityKey, string> = {
  critical: 'bg-rose-500',
  warning: 'bg-amber-500',
  incomplete: 'bg-orange-400',
  uncertain: 'bg-slate-400',
};

const SEVERITY_CALLOUT_BOX: Record<ReviewSeverityKey, string> = {
  critical:
    'bg-rose-50/75 dark:bg-rose-950/30 border-rose-200/80 dark:border-rose-800/70 text-rose-950 dark:text-rose-100',
  warning:
    'bg-amber-50/75 dark:bg-amber-950/30 border-amber-200/80 dark:border-amber-800/70 text-amber-950 dark:text-amber-100',
  incomplete:
    'bg-orange-50/75 dark:bg-orange-950/30 border-orange-200/80 dark:border-orange-800/70 text-orange-950 dark:text-orange-100',
  uncertain:
    'bg-slate-50/90 dark:bg-slate-800/50 border-slate-200/80 dark:border-slate-700/80 text-slate-900 dark:text-slate-100',
};

const APPROVE_TARGET_OPTIONS: ValidationLabel[] = ['verified', 'resource'];
const FLAG_TARGET_OPTIONS: ValidationLabel[] = [
  'metadata_error',
  'suspected_hallucination',
  'unresolved',
];

function resolveStudentLabel(item: PendingVerdict): string | null {
  const full = item.student_name?.trim();
  if (full) return full;
  const uname = item.student_username?.trim();
  if (uname) return uname;
  return null;
}

function normalizeOriginalLabel(raw: string | undefined): ValidationLabel {
  const cleaned = String(raw ?? 'unresolved').trim().toLowerCase();
  switch (cleaned) {
    case 'verified':
    case 'metadata_error':
    case 'suspected_hallucination':
    case 'unresolved':
    case 'resource':
      return cleaned;
    case 'unverified':
    default:
      return 'unresolved';
  }
}

function parseTimestamp(value?: string | null): number {
  if (!value) return 0;
  const ts = Date.parse(value);
  return Number.isFinite(ts) ? ts : 0;
}

const ARXIV_REF_RE = /\barxiv\s*:|arxiv\.org\/(?:abs|pdf)\//i;
const REAL_DOI_RE = /\b10\.\d{4,9}\/\S+/i;
const BAD_DOI_RULE_IDS = new Set([
  'R-FABRICATED-DOI',
  'R-NONEXISTENT-DOI',
  'R-CHIMERIC-DOI-MISMATCH',
]);

/**
 * Plain-language refinement layer for busy university lecturers:
 * 1. Prevents false DOI blame on arXiv preprints that carry no 10.xxxx/ DOI.
 * 2. Ensures retracted publications never default to "Details Mismatch" (metadata_error).
 * 3. Smooths technical/abbreviated phrasing (CSDL, "trỏ sang", "dữ liệu tự động").
 */
function refineTeacherGuidance(
  item: PendingVerdict,
  base: TeacherReviewGuidance,
  lang: 'en' | 'vi',
): TeacherReviewGuidance {
  const rules = item.triggered_rules ?? [];
  const isRetracted =
    Boolean(item.is_retracted) || rules.includes('R-RETRACTED-PAPER');
  const rawText = item.citation_raw ?? '';
  const hasArxivRef = ARXIV_REF_RE.test(rawText);
  const hasDoiPattern = REAL_DOI_RE.test(rawText);

  let headline = base.headline;
  let actionHint = base.actionHint;
  let confirmButtonLabel = base.confirmButtonLabel;
  let confirmNewLabel = base.confirmNewLabel;

  // 1. Retracted paper: never default to 'metadata_error' ("Sai lệch thông tin")
  if (isRetracted) {
    confirmNewLabel = 'suspected_hallucination';
    confirmButtonLabel =
      lang === 'vi' ? 'Giữ cảnh báo bài đã rút' : 'Keep Retraction Warning';
  }

  // 2. arXiv preprint without a 10.xxxx/ DOI: never blame a nonexistent DOI
  const isDoiBlame =
    rules.some((rule) => BAD_DOI_RULE_IDS.has(rule)) ||
    /Mã DOI không tồn tại|Cited DOI does not exist|DOI.*không tồn tại|DOI.*different paper/i.test(
      headline,
    );
  const rawLabelLower = String(item.label ?? '').toLowerCase();
  if (
    !isRetracted &&
    hasArxivRef &&
    !hasDoiPattern &&
    (isDoiBlame || rawLabelLower === 'suspected_hallucination')
  ) {
    headline =
      lang === 'vi'
        ? 'Chưa tìm thấy bản ghi khớp cho bài tiền xuất bản (arXiv) này — cần đối chiếu thủ công'
        : 'No matching publication record found for this preprint — manual check recommended';
    actionHint =
      lang === 'vi'
        ? 'Mở bài tiền xuất bản trên arXiv để đối chiếu trực tiếp tác giả, tiêu đề và năm công bố trước khi xác nhận.'
        : 'Check the cited arXiv preprint directly to verify its authors, title, and year before confirming.';
  }

  // 3. Smooth awkward phrasing & CS abbreviations
  if (lang === 'vi') {
    headline = headline
      .replace(/trỏ sang/gi, 'dẫn tới')
      .replace(
        /Trích dẫn chưa đủ thông tin định danh học thuật/gi,
        'Trích dẫn còn thiếu thông tin cần thiết (tác giả, năm hoặc nơi xuất bản)',
      )
      .replace(
        /Hệ thống chưa đủ dữ liệu tự động để kết luận chắc chắn/gi,
        'Hệ thống chưa tìm đủ thông tin trực tuyến để xác minh tự động',
      );
    actionHint = actionHint
      .replace(/\bCSDL\b/g, 'thư viện học thuật')
      .replace(/trỏ sang/gi, 'dẫn tới');
  } else {
    headline = headline.replace(
      /Not enough automated evidence to confirm or refute/gi,
      'Not enough online records to verify automatically',
    );
  }

  return {
    ...base,
    headline,
    actionHint,
    confirmButtonLabel,
    confirmNewLabel,
  };
}

/**
 * PendingReviewsPage — Visual Action Studio for lecturer citation review.
 *
 * Groups flagged citations by student submission, translates verification signals
 * into a 1-line issue + 1-line action hint, and provides guarded inline confirmation
 * with explicit target status selection and Undo support.
 */
export function PendingReviewsPage() {
  const { t, i18n } = useTranslation();
  const lang = resolveAcademicLang(i18n.resolvedLanguage || i18n.language);
  const [searchParams, setSearchParams] = useSearchParams();
  const toast = useToast();

  const initialClassParam = useMemo(() => {
    const raw = searchParams.get('class_id');
    if (!raw) return null;
    const parsed = Number.parseInt(raw, 10);
    return Number.isFinite(parsed) && parsed > 0 ? parsed : null;
  }, [searchParams]);

  const [classes, setClasses] = useState<Class[]>([]);
  const [selectedClassId, setSelectedClassId] = useState<number | null>(
    initialClassParam,
  );
  const [statusTab, setStatusTab] = useState<ReviewStatusTab>('pending');
  const [offset, setOffset] = useState(0);
  const [hasNext, setHasNext] = useState(false);
  const [reviews, setReviews] = useState<PendingVerdict[]>([]);
  const [loadingClasses, setLoadingClasses] = useState(true);
  const [loadingReviews, setLoadingReviews] = useState(false);
  const [error, setError] = useState('');

  const [severityFilter, setSeverityFilter] = useState<SeverityFilter>('all');
  const [searchQuery, setSearchQuery] = useState('');
  const [sortMode, setSortMode] = useState<ReviewSortMode>('urgent');
  const [viewMode, setViewMode] = useState<QueueViewMode>('grouped');
  const [collapsedEssays, setCollapsedEssays] = useState<Record<number, boolean>>({});
  const [inFlightIds, setInFlightIds] = useState<Record<number, boolean>>({});
  const [resolvedSessionCount, setResolvedSessionCount] = useState(0);
  const [confirmDraft, setConfirmDraft] = useState<PendingConfirmDraft | null>(null);
  const [focusedVerdictId, setFocusedVerdictId] = useState<number | null>(null);
  const cardRefs = useRef<Map<number, HTMLElement>>(new Map());

  const reportReturnState = useMemo(
    () => ({
      returnTo:
        selectedClassId !== null
          ? `/teacher/reviews?class_id=${selectedClassId}`
          : '/teacher/reviews',
      returnLabel: lang === 'vi' ? 'Danh sách cần xem xét' : 'Review Queue',
    }),
    [lang, selectedClassId],
  );

  const classNameById = useMemo(() => {
    const map = new Map<number, string>();
    for (const c of classes) {
      map.set(c.id, c.name);
    }
    return map;
  }, [classes]);

  const loadClasses = useCallback(async () => {
    try {
      const data = await api.listMyClasses();
      setClasses(data);
      setSelectedClassId((prev) => {
        if (prev === null) return null;
        return data.some((c) => c.id === prev) ? prev : null;
      });
    } catch (e) {
      setError(
        formatUserError(
          e,
          lang,
          lang === 'vi' ? 'Không thể tải danh sách lớp học.' : 'Failed to load classes',
        ),
      );
    } finally {
      setLoadingClasses(false);
    }
  }, [lang]);

  const loadReviews = useCallback(
    async (
      cid: number | null,
      classList: Class[],
      status: ReviewStatusTab,
      pageOffset: number,
    ) => {
      if (classList.length === 0) {
        setReviews([]);
        setHasNext(false);
        return;
      }
      setLoadingReviews(true);
      setError('');
      try {
        if (cid === null) {
          if (classList.length === 1) {
            const single = classList[0];
            const data = await api.listPendingReviews(single.id, {
              status,
              limit: REVIEWS_PAGE_SIZE + 1,
              offset: pageOffset,
            });
            const normalized = data.map((item) => ({
              ...item,
              class_id: item.class_id ?? single.id,
              class_name: item.class_name ?? single.name,
            }));
            setHasNext(normalized.length > REVIEWS_PAGE_SIZE);
            setReviews(normalized.slice(0, REVIEWS_PAGE_SIZE));
          } else {
            const perClassLimit = Math.min(500, pageOffset + REVIEWS_PAGE_SIZE + 1);
            const results = await Promise.all(
              classList.map(async (c) => {
                const list = await api.listPendingReviews(c.id, {
                  status,
                  limit: perClassLimit,
                  offset: 0,
                });
                return list.map((item) => ({
                  ...item,
                  class_id: item.class_id ?? c.id,
                  class_name: item.class_name ?? c.name,
                }));
              }),
            );
            const seen = new Set<number>();
            const merged: PendingVerdict[] = [];
            for (const list of results) {
              for (const item of list) {
                if (!seen.has(item.verdict_id)) {
                  seen.add(item.verdict_id);
                  merged.push(item);
                }
              }
            }
            const pageSlice = merged.slice(
              pageOffset,
              pageOffset + REVIEWS_PAGE_SIZE + 1,
            );
            setHasNext(pageSlice.length > REVIEWS_PAGE_SIZE);
            setReviews(pageSlice.slice(0, REVIEWS_PAGE_SIZE));
          }
        } else {
          const selectedClass = classList.find((c) => c.id === cid);
          const data = await api.listPendingReviews(cid, {
            status,
            limit: REVIEWS_PAGE_SIZE + 1,
            offset: pageOffset,
          });
          const normalized = data.map((item) => ({
            ...item,
            class_id: item.class_id ?? cid,
            class_name: item.class_name ?? selectedClass?.name ?? null,
          }));
          setHasNext(normalized.length > REVIEWS_PAGE_SIZE);
          setReviews(normalized.slice(0, REVIEWS_PAGE_SIZE));
        }
      } catch (e) {
        setError(
          formatUserError(
            e,
            lang,
            lang === 'vi'
              ? 'Không thể tải danh sách cần xem xét.'
              : 'Could not load the review queue.',
          ),
        );
      } finally {
        setLoadingReviews(false);
      }
    },
    [lang],
  );

  useEffect(() => {
    void loadClasses();
  }, [loadClasses]);

  useEffect(() => {
    if (!loadingClasses && classes.length > 0) {
      void loadReviews(selectedClassId, classes, statusTab, offset);
    }
  }, [loadingClasses, classes, selectedClassId, statusTab, offset, loadReviews]);

  const handleSelectClass = useCallback(
    (nextCid: number | null) => {
      setSelectedClassId(nextCid);
      setOffset(0);
      setConfirmDraft(null);
      setSearchParams(
        (prev) => {
          const next = new URLSearchParams(prev);
          if (nextCid === null) {
            next.delete('class_id');
          } else {
            next.set('class_id', String(nextCid));
          }
          return next;
        },
        { replace: true },
      );
    },
    [setSearchParams],
  );

  const handleChangeStatusTab = useCallback((nextStatus: ReviewStatusTab) => {
    setStatusTab(nextStatus);
    setOffset(0);
    setConfirmDraft(null);
  }, []);

  const enrichedReviews = useMemo<EnrichedPendingItem[]>(
    () =>
      reviews.map((item) => {
        const resolvedClassName =
          item.class_name?.trim() ||
          (item.class_id != null ? classNameById.get(item.class_id) ?? null : null);
        const baseGuidance = getTeacherReviewGuidance(item, lang);
        return {
          item,
          guidance: refineTeacherGuidance(item, baseGuidance, lang),
          studentLabel: resolveStudentLabel(item),
          className: resolvedClassName,
        };
      }),
    [reviews, classNameById, lang],
  );

  const counts = useMemo(() => {
    let critical = 0;
    let warning = 0;
    let incomplete = 0;
    let uncertain = 0;
    for (const { guidance } of enrichedReviews) {
      if (guidance.severity === 'critical') critical += 1;
      else if (guidance.severity === 'warning') warning += 1;
      else if (guidance.severity === 'incomplete') incomplete += 1;
      else uncertain += 1;
    }
    return {
      total: enrichedReviews.length,
      critical,
      warning,
      incomplete,
      uncertain,
    };
  }, [enrichedReviews]);

  const filteredReviews = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    const matched = enrichedReviews.filter((entry) => {
      if (severityFilter !== 'all' && entry.guidance.severity !== severityFilter) {
        return false;
      }
      if (!q) return true;
      const { item, guidance, studentLabel, className } = entry;
      return (
        item.filename.toLowerCase().includes(q) ||
        (studentLabel ?? '').toLowerCase().includes(q) ||
        (item.student_username ?? '').toLowerCase().includes(q) ||
        (className ?? '').toLowerCase().includes(q) ||
        (item.citation_raw ?? '').toLowerCase().includes(q) ||
        guidance.headline.toLowerCase().includes(q)
      );
    });

    const sorted = [...matched];
    sorted.sort((a, b) => {
      if (sortMode === 'urgent') {
        const diff =
          SEVERITY_PRIORITY[a.guidance.severity] -
          SEVERITY_PRIORITY[b.guidance.severity];
        if (diff !== 0) return diff;
        return parseTimestamp(b.item.validated_at) - parseTimestamp(a.item.validated_at);
      }
      if (sortMode === 'paper') {
        const titleCmp = a.item.filename.localeCompare(b.item.filename);
        if (titleCmp !== 0) return titleCmp;
        return (
          SEVERITY_PRIORITY[a.guidance.severity] -
          SEVERITY_PRIORITY[b.guidance.severity]
        );
      }
      // newest
      return parseTimestamp(b.item.validated_at) - parseTimestamp(a.item.validated_at);
    });
    return sorted;
  }, [enrichedReviews, severityFilter, searchQuery, sortMode]);

  const submissionGroups = useMemo<SubmissionReviewGroup[]>(() => {
    const map = new Map<number, SubmissionReviewGroup>();
    for (const entry of filteredReviews) {
      const { item, studentLabel, className } = entry;
      const existing = map.get(item.essay_id);
      if (existing) {
        existing.items.push(entry);
        if (!existing.studentLabel && studentLabel) existing.studentLabel = studentLabel;
        if (!existing.className && className) existing.className = className;
      } else {
        map.set(item.essay_id, {
          essayId: item.essay_id,
          filename: item.filename,
          studentLabel,
          className,
          items: [entry],
        });
      }
    }
    const groups = Array.from(map.values());
    groups.sort((a, b) => {
      if (sortMode === 'paper') {
        return a.filename.localeCompare(b.filename);
      }
      if (sortMode === 'newest') {
        const aMax = Math.max(...a.items.map((x) => parseTimestamp(x.item.validated_at)));
        const bMax = Math.max(...b.items.map((x) => parseTimestamp(x.item.validated_at)));
        return bMax - aMax;
      }
      // urgent
      const aMin = Math.min(...a.items.map((x) => SEVERITY_PRIORITY[x.guidance.severity]));
      const bMin = Math.min(...b.items.map((x) => SEVERITY_PRIORITY[x.guidance.severity]));
      if (aMin !== bMin) return aMin - bMin;
      return b.items.length - a.items.length;
    });
    return groups;
  }, [filteredReviews, sortMode]);

  const totalPaperCount = useMemo(
    () => new Set(reviews.map((r) => r.essay_id)).size,
    [reviews],
  );

  // Flat ordered verdict IDs matching visible render order for J/K keyboard triage
  const orderedVisibleVerdictIds = useMemo(() => {
    if (viewMode === 'grouped') {
      const ids: number[] = [];
      for (const group of submissionGroups) {
        if (collapsedEssays[group.essayId]) continue;
        for (const entry of group.items) {
          ids.push(entry.item.verdict_id);
        }
      }
      return ids;
    }
    return filteredReviews.map((entry) => entry.item.verdict_id);
  }, [collapsedEssays, filteredReviews, submissionGroups, viewMode]);

  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      const key = event.key.toLowerCase();
      if (key !== 'j' && key !== 'k') return;
      const target = event.target as HTMLElement | null;
      if (
        target &&
        (target.tagName === 'INPUT' ||
          target.tagName === 'TEXTAREA' ||
          target.tagName === 'SELECT' ||
          target.isContentEditable)
      ) {
        return;
      }
      if (orderedVisibleVerdictIds.length === 0) return;
      event.preventDefault();
      setFocusedVerdictId((prev) => {
        const currentIdx = prev !== null ? orderedVisibleVerdictIds.indexOf(prev) : -1;
        let nextIdx: number;
        if (key === 'j') {
          nextIdx =
            currentIdx < 0
              ? 0
              : Math.min(orderedVisibleVerdictIds.length - 1, currentIdx + 1);
        } else {
          nextIdx =
            currentIdx < 0
              ? orderedVisibleVerdictIds.length - 1
              : Math.max(0, currentIdx - 1);
        }
        const nextId = orderedVisibleVerdictIds[nextIdx];
        const el = cardRefs.current.get(nextId);
        if (el) {
          el.scrollIntoView?.({ block: 'nearest', behavior: 'smooth' });
        }
        return nextId;
      });
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [orderedVisibleVerdictIds]);

  const handleUndoAdjudication = useCallback(
    async (originalItem: PendingVerdict, fromResolvedList = false) => {
      const revertReason =
        lang === 'vi'
          ? 'Hoàn tác thao tác đánh giá từ danh sách cần xem xét'
          : 'Reverted review decision from the review queue';
      setInFlightIds((prev) => ({ ...prev, [originalItem.verdict_id]: true }));
      try {
        const reverted = await api.revertVerdict(
          originalItem.essay_id,
          originalItem.verdict_id,
          revertReason,
        );
        const restoredItem: PendingVerdict = {
          ...originalItem,
          label: reverted?.label ?? originalItem.label,
          is_overridden: false,
          override_note: null,
          overridden_by: null,
          overridden_at: null,
        };
        if (statusTab === 'resolved') {
          setReviews((prev) =>
            prev.filter((x) => x.verdict_id !== originalItem.verdict_id),
          );
        } else if (statusTab === 'all') {
          setReviews((prev) =>
            prev.map((x) =>
              x.verdict_id === originalItem.verdict_id ? restoredItem : x,
            ),
          );
        } else {
          setReviews((prev) =>
            prev.some((x) => x.verdict_id === originalItem.verdict_id)
              ? prev.map((x) =>
                  x.verdict_id === originalItem.verdict_id ? restoredItem : x,
                )
              : [restoredItem, ...prev],
          );
        }
        if (!fromResolvedList) {
          setResolvedSessionCount((c) => Math.max(0, c - 1));
        }
        toast.info(
          lang === 'vi'
            ? 'Đã hoàn tác kết quả đánh giá'
            : 'Review decision undone',
          originalItem.filename,
        );
      } catch (e) {
        toast.error(
          lang === 'vi'
            ? 'Không thể hoàn tác kết quả đánh giá'
            : 'Failed to undo review decision',
          formatUserError(e, lang),
        );
      } finally {
        setInFlightIds((prev) => {
          const next = { ...prev };
          delete next[originalItem.verdict_id];
          return next;
        });
      }
    },
    [lang, statusTab, toast],
  );

  const handleAdjudicate = useCallback(
    async (
      r: PendingVerdict,
      newLabel: ValidationLabel,
      actionType: 'approve' | 'flag',
      customNote?: string,
    ) => {
      if (inFlightIds[r.verdict_id]) return;
      const trimmedNote = (customNote ?? '').trim();
      if (isHighRiskDismissal(r, actionType, newLabel) && trimmedNote.length < 5) {
        return;
      }
      setInFlightIds((prev) => ({ ...prev, [r.verdict_id]: true }));
      const isRetracted =
        Boolean(r.is_retracted) ||
        Boolean(r.triggered_rules?.includes('R-RETRACTED-PAPER'));
      const defaultReason =
        actionType === 'approve'
          ? lang === 'vi'
            ? 'Giảng viên xác nhận trích dẫn hợp lệ từ danh sách cần xem xét'
            : 'Instructor confirmed citation as valid from the review queue'
          : isRetracted
            ? lang === 'vi'
              ? 'Giảng viên giữ cảnh báo bài báo đã bị tạp chí rút bỏ từ danh sách cần xem xét'
              : 'Instructor kept retraction warning from the review queue'
            : lang === 'vi'
              ? `Giảng viên cập nhật kết quả (${getVerdictDisplay(newLabel, 'vi').label}) từ danh sách cần xem xét`
              : `Instructor updated review result (${getVerdictDisplay(newLabel, 'en').label}) from the review queue`;

      const finalReason =
        trimmedNote.length >= 5 ? trimmedNote : defaultReason;

      try {
        await api.overrideVerdict(r.essay_id, {
          verdict_id: String(r.verdict_id),
          new_label: newLabel,
          reason: finalReason,
        });
        if (statusTab === 'pending') {
          setReviews((prev) =>
            prev.filter((item) => item.verdict_id !== r.verdict_id),
          );
        } else {
          setReviews((prev) =>
            prev.map((item) =>
              item.verdict_id === r.verdict_id
                ? {
                    ...item,
                    label: newLabel,
                    is_overridden: true,
                    override_note: finalReason,
                  }
                : item,
            ),
          );
        }
        setConfirmDraft((prev) =>
          prev?.verdictId === r.verdict_id ? null : prev,
        );
        setResolvedSessionCount((c) => c + 1);
        const appliedLabel = getVerdictDisplay(newLabel, lang).label;
        toast.success(
          actionType === 'approve'
            ? lang === 'vi'
              ? `Đã cập nhật: ${appliedLabel}`
              : `Marked as ${appliedLabel}`
            : isRetracted
              ? lang === 'vi'
                ? 'Đã giữ cảnh báo bài báo đã rút'
                : 'Kept retraction warning'
              : lang === 'vi'
                ? `Đã ghi nhận: ${appliedLabel}`
                : `Recorded as ${appliedLabel}`,
          r.filename,
          {
            duration: 8000,
            action: {
              label: lang === 'vi' ? 'Hoàn tác' : 'Undo',
              onClick: () => {
                void handleUndoAdjudication(r, false);
              },
            },
          },
        );
      } catch (e) {
        toast.error(
          lang === 'vi'
            ? 'Không thể lưu kết quả đánh giá'
            : 'Failed to save review result',
          formatUserError(e, lang),
        );
      } finally {
        setInFlightIds((prev) => {
          const next = { ...prev };
          delete next[r.verdict_id];
          return next;
        });
      }
    },
    [handleUndoAdjudication, inFlightIds, lang, statusTab, toast],
  );

  const openConfirmBar = (
    r: PendingVerdict,
    actionType: 'approve' | 'flag',
    defaultTarget: ValidationLabel,
  ) => {
    setConfirmDraft((prev) => {
      if (prev && prev.verdictId === r.verdict_id && prev.actionType === actionType) {
        return null;
      }
      const highRisk = isHighRiskDismissal(r, actionType, defaultTarget);
      if (highRisk) {
        return {
          verdictId: r.verdict_id,
          actionType,
          targetLabel: defaultTarget,
          selectedChipId: null,
          note: '',
        };
      }
      const defaultChip = getDefaultRoutineChip(r, actionType);
      return {
        verdictId: r.verdict_id,
        actionType,
        targetLabel: defaultTarget,
        selectedChipId: defaultChip.id,
        note: lang === 'vi' ? defaultChip.vi : defaultChip.en,
      };
    });
  };

  const toggleGroup = (essayId: number) => {
    setCollapsedEssays((prev) => ({
      ...prev,
      [essayId]: !prev[essayId],
    }));
  };

  const renderCitationCard = (
    { item: r, guidance, studentLabel, className }: EnrichedPendingItem,
    showPaperMeta: boolean,
  ) => {
    const marker = getCitationMarkerLabel(r);
    const hasExplicitMarker = marker !== '[?]';
    const isRetracted =
      Boolean(r.is_retracted) ||
      Boolean(r.triggered_rules?.includes('R-RETRACTED-PAPER'));

    const rawHtmlMeta = (r.html_meta ?? null) as Record<string, unknown> | null;
    const fallbackHtmlTitle =
      [
        rawHtmlMeta?.page_title,
        rawHtmlMeta?.citation_title,
        rawHtmlMeta?.og_title,
        rawHtmlMeta?.dc_title,
        rawHtmlMeta?.title,
        rawHtmlMeta?.observed_title,
      ]
        .find((val): val is string => typeof val === 'string' && val.trim().length > 0)
        ?.trim() ?? null;
    const fallbackHtmlVenue =
      typeof rawHtmlMeta?.site_name === 'string' && rawHtmlMeta.site_name.trim()
        ? rawHtmlMeta.site_name.trim()
        : null;
    const extractedWeb = extractObservedWebMeta(r);
    const observedWeb = extractedWeb?.title
      ? extractedWeb
      : fallbackHtmlTitle
        ? {
            title: fallbackHtmlTitle,
            venue: extractedWeb?.venue ?? fallbackHtmlVenue,
            authors: extractedWeb?.authors ?? [],
            year: extractedWeb?.year ?? null,
            isArchived:
              extractedWeb?.isArchived ?? r.url_status === 'archived_alive',
          }
        : extractedWeb;

    const isUrlMismatch = Boolean(
      r.triggered_rules?.includes('R-URL-CONTENT-MISMATCH'),
    );
    const showObservedWeb =
      Boolean(observedWeb?.title) &&
      (isUrlMismatch ||
        isUrlResource({
          citation_raw: r.citation_raw ?? '',
          label: String(r.label),
          triggered_rules: r.triggered_rules,
        }) ||
        Boolean(r.html_meta));

    const badgeVerdict: ValidationLabel =
      String(r.label).toLowerCase() === 'unverified'
        ? 'unresolved'
        : ((r.label as ValidationLabel) || 'unresolved');

    const showUrlStatusPill =
      Boolean(r.url_status) && r.url_status !== 'unchecked';
    const isBusy = Boolean(inFlightIds[r.verdict_id]);
    const activeDraft =
      confirmDraft?.verdictId === r.verdict_id ? confirmDraft : null;
    const reportHref = `/verification/report/${r.essay_id}?citation=${r.verdict_id}`;
    const isKeyboardFocused = focusedVerdictId === r.verdict_id;
    const topMatch = r.matched_sources?.[0] ?? null;
    const hasInlinePublishedRecord = Boolean(
      topMatch &&
        (topMatch.title ||
          (topMatch.authors && topMatch.authors.length > 0) ||
          topMatch.year ||
          topMatch.venue ||
          topMatch.doi),
    );
    const safePublishedHref = toSafeExternalHref(
      topMatch?.doi
        ? topMatch.doi.startsWith('http')
          ? topMatch.doi
          : `https://doi.org/${topMatch.doi}`
        : topMatch?.url,
    );

    return (
      <m.article
        key={r.verdict_id}
        ref={(el) => {
          if (el) {
            cardRefs.current.set(r.verdict_id, el);
          } else {
            cardRefs.current.delete(r.verdict_id);
          }
        }}
        layout
        exit={{ opacity: 0, y: -6, transition: TRANSITION_EXIT }}
        data-testid={`pending-review-row-${r.verdict_id}`}
        data-keyboard-focused={isKeyboardFocused ? 'true' : 'false'}
        className={`relative w-full text-left px-4 sm:px-5 py-4 hover:bg-slate-50/70 dark:hover:bg-slate-800/35 focus-within:bg-slate-50/80 dark:focus-within:bg-slate-800/40 transition-colors group ${
          isKeyboardFocused
            ? 'bg-sky-50/50 dark:bg-sky-950/20 ring-2 ring-inset ring-sky-500/60'
            : ''
        }`}
      >
        <span
          aria-hidden="true"
          className={`absolute left-0 top-3 bottom-3 w-1 rounded-r-full ${SEVERITY_ACCENT_BAR[guidance.severity]}`}
        />

        <div className="space-y-2.5 pl-1">
          {/* Top badges + Student & Class context */}
          <div className="flex items-start justify-between gap-2 flex-wrap">
            <div className="flex items-center gap-2 flex-wrap min-w-0">
              {hasExplicitMarker && (
                <span
                  data-testid={`pending-marker-${r.verdict_id}`}
                  className="px-2 py-0.5 rounded-md bg-indigo-50 dark:bg-indigo-950/80 border border-indigo-200/80 dark:border-indigo-800/80 text-indigo-700 dark:text-indigo-300 text-xs font-mono font-bold"
                >
                  {marker}
                </span>
              )}

              <VerdictBadge
                verdict={badgeVerdict}
                triggeredRules={r.triggered_rules}
                size="sm"
              />

              {isRetracted && (
                <span
                  data-testid={`pending-retracted-${r.verdict_id}`}
                  className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-red-600 text-white text-[11px] font-semibold"
                >
                  <AlertTriangle className="h-3 w-3" />
                  {lang === 'vi' ? 'Bài báo gốc đã bị rút' : 'Paper Retracted'}
                </span>
              )}

              {showUrlStatusPill && (
                <span
                  data-testid={`pending-url-status-${r.verdict_id}`}
                  className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-medium border ${
                    r.url_status === 'alive' || r.url_status === 'restricted_alive'
                      ? 'bg-emerald-50 dark:bg-emerald-950/70 border-emerald-200 dark:border-emerald-800 text-emerald-700 dark:text-emerald-300'
                      : r.url_status === 'archived_alive'
                        ? 'bg-amber-50 dark:bg-amber-950/70 border-amber-200 dark:border-amber-800 text-amber-800 dark:text-amber-300'
                        : 'bg-rose-50 dark:bg-rose-950/70 border-rose-200 dark:border-rose-800 text-rose-700 dark:text-rose-300'
                  }`}
                >
                  {r.url_status === 'alive'
                    ? lang === 'vi'
                      ? 'Liên kết hoạt động'
                      : 'Link Active'
                    : r.url_status === 'restricted_alive'
                      ? lang === 'vi'
                        ? 'Trang web hạn chế truy cập tự động'
                        : 'Access-restricted website'
                      : r.url_status === 'archived_alive'
                        ? (() => {
                            const safeArchiveHref = toSafeExternalHref(r.archive_url);
                            return safeArchiveHref ? (
                              <a
                                href={safeArchiveHref}
                                target="_blank"
                                rel="noopener noreferrer"
                                onClick={(e) => e.stopPropagation()}
                                className="underline hover:text-amber-950 dark:hover:text-amber-100"
                              >
                                {lang === 'vi' ? 'Bản lưu trữ web' : 'Web Archive'}
                              </a>
                            ) : lang === 'vi' ? (
                              'Bản lưu trữ web'
                            ) : (
                              'Web Archive'
                            );
                          })()
                        : r.url_status === 'fake_domain'
                          ? lang === 'vi'
                            ? '✕ Địa chỉ web không tồn tại'
                            : '✕ Website Not Found'
                          : lang === 'vi'
                            ? '✕ Liên kết hỏng'
                            : '✕ Dead Link'}
                </span>
              )}
            </div>

            {/* Student & Class badges only in flat list view (grouped view already shows them in group header) */}
            {showPaperMeta && (studentLabel || className) && (
              <div className="flex items-center gap-1.5 flex-wrap text-[11px]">
                {studentLabel && (
                  <span
                    data-testid={`pending-student-${r.verdict_id}`}
                    className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-slate-100 dark:bg-slate-800 border border-slate-200/80 dark:border-slate-700 text-slate-700 dark:text-slate-300 font-medium"
                  >
                    <UserIcon className="h-3 w-3 text-slate-400 shrink-0" />
                    <span>{studentLabel}</span>
                  </span>
                )}
                {className && (
                  <span
                    data-testid={`pending-class-${r.verdict_id}`}
                    className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-indigo-50/90 dark:bg-indigo-950/70 border border-indigo-200/80 dark:border-indigo-800/80 text-indigo-700 dark:text-indigo-300 font-medium"
                  >
                    <GraduationCap className="h-3 w-3 shrink-0" />
                    <span>{className}</span>
                  </span>
                )}
              </div>
            )}
          </div>

          {/* Full Paper Filename in List view (real <Link>, zero non-semantic wrapper click) */}
          {showPaperMeta && (
            <div className="flex items-start gap-2 text-xs text-slate-600 dark:text-slate-300">
              <FileFormatIcon filename={r.filename} size="xs" />
              <Link
                to={reportHref}
                state={reportReturnState}
                className="font-semibold text-slate-800 dark:text-slate-100 hover:text-indigo-600 dark:hover:text-indigo-400 hover:underline break-words leading-snug focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring rounded"
              >
                {r.filename}
              </Link>
            </div>
          )}

          {/* Plain-language Issue + Teacher Action Guidance */}
          <div
            className={`px-3.5 py-2.5 rounded-xl border ${SEVERITY_CALLOUT_BOX[guidance.severity]}`}
          >
            <p className="text-sm font-semibold leading-snug">
              {guidance.headline}
            </p>
            <p className="mt-1 text-xs opacity-85 flex items-start gap-1.5 leading-relaxed">
              <ArrowRight className="h-3.5 w-3.5 mt-0.5 shrink-0" />
              <span>{guidance.actionHint}</span>
            </p>
          </div>

          {showObservedWeb && observedWeb?.title && (
            <div
              data-testid={`pending-observed-meta-${r.verdict_id}`}
              className="px-3 py-2 rounded-xl bg-amber-50/80 dark:bg-amber-950/40 border border-amber-200/80 dark:border-amber-800/80 text-xs text-amber-900 dark:text-amber-200 break-words"
            >
              {lang === 'vi'
                ? `Tiêu đề thực tế của đường dẫn: "${observedWeb.title}"`
                : `Actual page title at this link: "${observedWeb.title}"`}
              {observedWeb.venue ? ` (${observedWeb.venue})` : ''}
            </div>
          )}

          {/* Zero-Bounce Inline Diff: Cited vs. Published Record ([TEACHER-04]) */}
          {hasInlinePublishedRecord && topMatch ? (
            <div
              data-testid={`pending-inline-diff-${r.verdict_id}`}
              className="grid grid-cols-1 md:grid-cols-2 gap-2.5 rounded-xl border border-slate-200/80 dark:border-slate-700/80 bg-slate-50/60 dark:bg-slate-900/50 p-3 text-xs"
            >
              <div className="space-y-1 min-w-0">
                <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
                  {lang === 'vi' ? 'Trích dẫn trong bài' : 'Cited in Paper'}
                </p>
                <p className="font-serif text-slate-700 dark:text-slate-200 break-words [overflow-wrap:anywhere] select-text leading-relaxed">
                  &ldquo;{r.citation_raw || '—'}&rdquo;
                </p>
              </div>
              <div className="space-y-1 min-w-0 md:border-l md:border-slate-200/80 md:dark:border-slate-700/80 md:pl-3">
                <div className="flex items-center justify-between gap-2">
                  <p className="text-[11px] font-semibold uppercase tracking-wide text-sky-700 dark:text-sky-300 inline-flex items-center gap-1">
                    <BookOpen className="h-3 w-3 shrink-0" />
                    <span>
                      {lang === 'vi' ? 'Bản ghi xuất bản' : 'Published Record'}
                    </span>
                  </p>
                  {safePublishedHref && (
                    <a
                      href={safePublishedHref}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1 text-[11px] font-medium text-sky-700 dark:text-sky-300 hover:underline shrink-0"
                    >
                      <span>{topMatch.doi ? 'DOI' : lang === 'vi' ? 'Nguồn' : 'Link'}</span>
                      <ExternalLink className="h-3 w-3" />
                    </a>
                  )}
                </div>
                {topMatch.title && (
                  <p className="font-medium text-slate-900 dark:text-slate-100 break-words leading-snug">
                    {topMatch.title}
                  </p>
                )}
                <p className="text-[11px] text-slate-600 dark:text-slate-300 break-words">
                  {[
                    topMatch.authors && topMatch.authors.length > 0
                      ? topMatch.authors.slice(0, 4).join(', ') +
                        (topMatch.authors.length > 4 ? ' et al.' : '')
                      : null,
                    topMatch.year ? `(${topMatch.year})` : null,
                    topMatch.venue || null,
                  ]
                    .filter(Boolean)
                    .join(' · ') || '—'}
                </p>
              </div>
            </div>
          ) : (
            /* Quoted citation — select-text enabled so lecturers can copy-paste to Google Scholar */
            r.citation_raw && (
              <p className="text-xs sm:text-[13px] font-serif text-slate-600 dark:text-slate-300 line-clamp-2 break-words [overflow-wrap:anywhere] pl-2.5 border-l-2 border-slate-200 dark:border-slate-700 select-text cursor-text">
                &ldquo;{r.citation_raw}&rdquo;
              </p>
            )
          )}

          {/* Resolved audit note banner when inspecting Resolved / All tabs */}
          {r.is_overridden && (
            <div
              data-testid={`pending-resolved-banner-${r.verdict_id}`}
              className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 rounded-xl bg-emerald-50/70 dark:bg-emerald-950/35 border border-emerald-200/80 dark:border-emerald-800/70 text-xs text-emerald-900 dark:text-emerald-200"
            >
              <div className="min-w-0 space-y-0.5">
                <p className="font-semibold">
                  {lang === 'vi' ? 'Đã được giảng viên xem xét' : 'Reviewed by instructor'}
                  {r.overridden_by ? ` · ${r.overridden_by}` : ''}
                </p>
                {r.override_note && (
                  <p className="text-[11px] opacity-90 break-words">
                    {r.override_note}
                  </p>
                )}
              </div>
              <button
                type="button"
                disabled={isBusy}
                data-testid={`pending-revert-btn-${r.verdict_id}`}
                onClick={() => void handleUndoAdjudication(r, true)}
                className="inline-flex items-center gap-1.5 px-2.5 py-1.5 min-h-[40px] md:min-h-0 rounded-lg border border-emerald-300 dark:border-emerald-700 bg-white dark:bg-slate-900 text-xs font-medium text-emerald-800 dark:text-emerald-200 hover:bg-emerald-50 dark:hover:bg-emerald-950/60 transition-colors cursor-pointer disabled:opacity-50"
              >
                <RotateCcw className="h-3.5 w-3.5" />
                <span>{lang === 'vi' ? 'Hoàn tác về chờ duyệt' : 'Revert to Pending'}</span>
              </button>
            </div>
          )}

          {/* Guarded Teacher Actions + Real <Link> to Report */}
          <div className="pt-1 space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  disabled={isBusy}
                  aria-expanded={activeDraft?.actionType === 'approve'}
                  data-testid={`pending-approve-btn-${r.verdict_id}`}
                  onClick={() => openConfirmBar(r, 'approve', 'verified')}
                  className={`inline-flex items-center gap-1.5 px-3 py-2 md:py-1.5 min-h-[40px] md:min-h-0 rounded-xl text-xs font-semibold shadow-sm transition-colors disabled:opacity-50 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-500 ${
                    activeDraft?.actionType === 'approve'
                      ? 'bg-emerald-800 text-white ring-2 ring-emerald-500/30'
                      : 'bg-emerald-700 hover:bg-emerald-800 text-white'
                  }`}
                >
                  {isBusy ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <Check className="h-3.5 w-3.5" />
                  )}
                  <span>{lang === 'vi' ? 'Xác nhận hợp lệ' : 'Mark as Valid'}</span>
                </button>

                <button
                  type="button"
                  disabled={isBusy}
                  aria-expanded={activeDraft?.actionType === 'flag'}
                  data-testid={`pending-confirm-issue-btn-${r.verdict_id}`}
                  onClick={() => openConfirmBar(r, 'flag', guidance.confirmNewLabel)}
                  className={`inline-flex items-center gap-1.5 px-3 py-2 md:py-1.5 min-h-[40px] md:min-h-0 rounded-xl border text-xs font-medium transition-colors disabled:opacity-50 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-amber-500 ${
                    activeDraft?.actionType === 'flag'
                      ? 'bg-amber-50 dark:bg-amber-950/60 border-amber-400 dark:border-amber-600 text-amber-900 dark:text-amber-100 ring-2 ring-amber-500/20'
                      : 'bg-white dark:bg-slate-900 hover:bg-amber-50 dark:hover:bg-amber-950/40 border-slate-200 dark:border-slate-700 hover:border-amber-300 dark:hover:border-amber-700 text-slate-700 dark:text-slate-200 hover:text-amber-800 dark:hover:text-amber-200'
                  }`}
                >
                  <Flag className="h-3.5 w-3.5 text-amber-700 dark:text-amber-400" />
                  <span>{guidance.confirmButtonLabel}</span>
                </button>
              </div>

              <Link
                to={reportHref}
                state={reportReturnState}
                data-testid={`pending-open-report-link-${r.verdict_id}`}
                className="inline-flex items-center gap-1 px-2.5 py-2 md:py-1.5 min-h-[40px] md:min-h-0 rounded-xl text-xs font-medium text-indigo-700 dark:text-indigo-300 hover:bg-indigo-50 dark:hover:bg-indigo-950/60 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500"
              >
                <span>{lang === 'vi' ? 'Xem vị trí trong bài' : 'View in Report'}</span>
                <ExternalLink className="h-3.5 w-3.5" />
              </Link>
            </div>

            {/* Guarded inline confirmation bar with risk-tiered 1-click rationale chips (#60 consensus [TEACHER-05]) */}
            {activeDraft && (() => {
              const highRisk = isHighRiskDismissal(
                r,
                activeDraft.actionType,
                activeDraft.targetLabel,
              );
              const chipList =
                activeDraft.actionType === 'approve'
                  ? APPROVE_RATIONALE_CHIPS
                  : FLAG_RATIONALE_CHIPS;
              const trimmedNoteLen = activeDraft.note.trim().length;
              const rationaleSatisfied =
                !highRisk ||
                Boolean(activeDraft.selectedChipId) ||
                trimmedNoteLen >= 5;

              return (
                <div
                  data-testid={`pending-confirm-bar-${r.verdict_id}`}
                  className="p-3 rounded-xl bg-slate-50 dark:bg-slate-800/80 border border-slate-200 dark:border-slate-700 space-y-2.5"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-slate-800 dark:text-slate-100">
                      {activeDraft.actionType === 'approve'
                        ? lang === 'vi'
                          ? 'Lưu kết quả là:'
                          : 'Save result as:'
                        : isRetracted
                          ? lang === 'vi'
                            ? 'Giữ cảnh báo bài báo đã bị rút:'
                            : 'Keep retraction warning as:'
                          : lang === 'vi'
                            ? 'Chọn mức cảnh báo giữ lại:'
                            : 'Choose warning status to keep:'}
                    </span>
                    <div className="flex flex-wrap items-center gap-1.5">
                      {(activeDraft.actionType === 'approve'
                        ? APPROVE_TARGET_OPTIONS
                        : FLAG_TARGET_OPTIONS
                      ).map((opt) => {
                        const disp = getVerdictDisplay(opt, lang);
                        const selected = activeDraft.targetLabel === opt;
                        return (
                          <button
                            key={opt}
                            type="button"
                            aria-pressed={selected}
                            data-testid={`pending-target-option-${r.verdict_id}-${opt}`}
                            onClick={() =>
                              setConfirmDraft((prev) =>
                                prev ? { ...prev, targetLabel: opt } : prev,
                              )
                            }
                            className={`px-2.5 py-1.5 md:py-1 min-h-[36px] md:min-h-0 rounded-lg border text-xs font-medium transition-colors cursor-pointer ${
                              selected
                                ? `${disp.badgeClass} ring-2 ring-indigo-500/25 font-semibold`
                                : 'bg-white dark:bg-slate-900 border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800'
                            }`}
                          >
                            {disp.label}
                          </button>
                        );
                      })}
                    </div>
                  </div>

                  {/* 1-Click Structured Academic Rationale Chips */}
                  <div className="space-y-1.5">
                    <span className="text-[11px] font-medium text-slate-600 dark:text-slate-300 block">
                      {lang === 'vi'
                        ? 'Chọn nhanh lý do học thuật:'
                        : 'Quick academic rationale:'}
                    </span>
                    <div
                      className="flex flex-wrap items-center gap-1.5"
                      data-testid={`pending-rationale-chips-${r.verdict_id}`}
                    >
                      {chipList.map((chip) => {
                        const chipText = lang === 'vi' ? chip.vi : chip.en;
                        const isSelected = activeDraft.selectedChipId === chip.id;
                        return (
                          <button
                            key={chip.id}
                            type="button"
                            aria-pressed={isSelected}
                            data-testid={`pending-rationale-chip-${r.verdict_id}-${chip.id}`}
                            onClick={() =>
                              setConfirmDraft((prev) =>
                                prev
                                  ? {
                                      ...prev,
                                      selectedChipId: chip.id,
                                      note: chipText,
                                    }
                                  : prev,
                              )
                            }
                            className={`px-2.5 py-1.5 md:py-1 min-h-[36px] md:min-h-0 rounded-lg border text-[11px] font-medium transition-colors cursor-pointer ${
                              isSelected
                                ? 'bg-primary text-primary-foreground border-primary shadow-sm'
                                : 'bg-white dark:bg-slate-900 border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800'
                            }`}
                          >
                            {chipText}
                          </button>
                        );
                      })}
                    </div>
                  </div>

                  {highRisk && !rationaleSatisfied && (
                    <div
                      data-testid={`pending-high-risk-guard-${r.verdict_id}`}
                      className="flex items-start gap-2 px-2.5 py-2 rounded-lg bg-amber-50 dark:bg-amber-950/50 border border-amber-200/80 dark:border-amber-800/80 text-[11px] text-amber-900 dark:text-amber-200"
                    >
                      <ShieldAlert className="h-3.5 w-3.5 shrink-0 mt-0.5 text-amber-700 dark:text-amber-400" />
                      <span>
                        {lang === 'vi'
                          ? 'Gỡ cảnh báo mức cao: vui lòng chọn một lý do mẫu phía trên hoặc nhập ghi chú tối thiểu 5 ký tự trước khi lưu.'
                          : 'High-risk dismissal: please select a rationale chip above or enter at least 5 characters before saving.'}
                      </span>
                    </div>
                  )}

                  <p
                    data-testid={`pending-confirm-impact-${r.verdict_id}`}
                    className="text-[11px] text-slate-600 dark:text-slate-300 leading-relaxed"
                  >
                    {activeDraft.actionType === 'approve'
                      ? lang === 'vi'
                        ? 'Đánh dấu mục này đã được giảng viên xem xét và gỡ cảnh báo trên báo cáo của sinh viên.'
                        : 'Marks this item as reviewed by the instructor and clears the warning on the student’s report.'
                      : lang === 'vi'
                        ? 'Đánh dấu mục này đã được giảng viên xem xét và vẫn giữ cảnh báo hiển thị trên báo cáo của sinh viên.'
                        : 'Marks this item as reviewed by the instructor while keeping the alert visible on the student’s report.'}
                  </p>

                  <div className="flex flex-col sm:flex-row sm:items-center gap-2">
                    <Input
                      type="text"
                      value={activeDraft.note}
                      onChange={(e) =>
                        setConfirmDraft((prev) =>
                          prev
                            ? {
                                ...prev,
                                selectedChipId: null,
                                note: e.target.value,
                              }
                            : prev,
                        )
                      }
                      data-testid={`pending-confirm-note-${r.verdict_id}`}
                      placeholder={
                        highRisk
                          ? lang === 'vi'
                            ? 'Bắt buộc chọn lý do mẫu hoặc nhập tối thiểu 5 ký tự…'
                            : 'Select a rationale chip or enter at least 5 characters…'
                          : lang === 'vi'
                            ? 'Ghi chú ngắn cho lịch sử duyệt (tùy chọn, VD: Đã đối chiếu bản gốc)…'
                            : 'Optional note for review history (e.g., Checked against original PDF)…'
                      }
                      aria-label={lang === 'vi' ? 'Ghi chú đánh giá' : 'Review note'}
                      className="h-9 md:h-8 text-xs rounded-lg bg-white dark:bg-slate-900 flex-1"
                    />
                    <div className="flex items-center justify-end gap-1.5 shrink-0">
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        disabled={isBusy}
                        data-testid={`pending-confirm-cancel-${r.verdict_id}`}
                        onClick={() => setConfirmDraft(null)}
                        className="h-10 md:h-8 px-3 text-xs rounded-lg"
                      >
                        {t('common.cancel')}
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        disabled={isBusy || !rationaleSatisfied}
                        data-testid={`pending-confirm-submit-${r.verdict_id}`}
                        onClick={() =>
                          void handleAdjudicate(
                            r,
                            activeDraft.targetLabel,
                            activeDraft.actionType,
                            activeDraft.note,
                          )
                        }
                        className={`h-10 md:h-8 px-3 text-xs rounded-lg gap-1.5 ${
                          activeDraft.actionType === 'approve'
                            ? 'bg-emerald-700 hover:bg-emerald-800 text-white'
                            : 'bg-amber-800 hover:bg-amber-900 text-white'
                        }`}
                      >
                        {isBusy && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                        <span>{lang === 'vi' ? 'Lưu kết quả' : 'Save Review'}</span>
                      </Button>
                    </div>
                  </div>
                </div>
              );
            })()}
          </div>
        </div>
      </m.article>
    );
  };

  const filterCards: Array<{
    key: SeverityFilter;
    label: string;
    count: number;
    dotClass: string;
    activeClass: string;
    valueClass: string;
    testId: string;
  }> = [
    {
      key: 'all',
      label: lang === 'vi' ? 'Tất cả' : 'All',
      count: counts.total,
      dotClass: 'bg-indigo-500',
      activeClass:
        'border-indigo-400 dark:border-indigo-600 ring-2 ring-indigo-500/15 bg-indigo-50/40 dark:bg-indigo-950/30',
      valueClass: 'text-slate-900 dark:text-slate-100',
      testId: 'pending-kpi-all',
    },
    {
      key: 'critical',
      label: getVerdictDisplay('suspected_hallucination', lang).label,
      count: counts.critical,
      dotClass: 'bg-rose-500',
      activeClass:
        'border-rose-400 dark:border-rose-600 ring-2 ring-rose-500/15 bg-rose-50/40 dark:bg-rose-950/30',
      valueClass: 'text-rose-600 dark:text-rose-400',
      testId: 'pending-kpi-critical',
    },
    {
      key: 'warning',
      label: getVerdictDisplay('metadata_error', lang).label,
      count: counts.warning,
      dotClass: 'bg-amber-500',
      activeClass:
        'border-amber-400 dark:border-amber-600 ring-2 ring-amber-500/15 bg-amber-50/40 dark:bg-amber-950/30',
      valueClass: 'text-amber-800 dark:text-amber-400',
      testId: 'pending-kpi-warning',
    },
    {
      key: 'incomplete',
      label: lang === 'vi' ? 'Thiếu thông tin trích dẫn' : 'Incomplete Citation',
      count: counts.incomplete,
      dotClass: 'bg-orange-400',
      activeClass:
        'border-orange-400 dark:border-orange-600 ring-2 ring-orange-500/15 bg-orange-50/40 dark:bg-orange-950/30',
      valueClass: 'text-orange-700 dark:text-orange-400',
      testId: 'pending-kpi-incomplete',
    },
    {
      key: 'uncertain',
      label: getVerdictDisplay('unresolved', lang).label,
      count: counts.uncertain,
      dotClass: 'bg-slate-400',
      activeClass:
        'border-slate-400 dark:border-slate-500 ring-2 ring-slate-500/15 bg-slate-100/70 dark:bg-slate-800/70',
      valueClass: 'text-slate-700 dark:text-slate-200',
      testId: 'pending-kpi-unresolved',
    },
  ];

  const hasActiveFilters = severityFilter !== 'all' || searchQuery.trim().length > 0;

  return (
    <div className="space-y-5 pb-10">
      {/* Clean Action-First Header */}
      <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 p-5 sm:p-6 shadow-sm flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-3.5 min-w-0">
          <div className="w-11 h-11 rounded-2xl bg-amber-50 dark:bg-amber-950/80 border border-amber-200/70 dark:border-amber-800/70 flex items-center justify-center shrink-0">
            <ClipboardCheck className="h-5 w-5 text-amber-800 dark:text-amber-400" />
          </div>
          <div className="min-w-0">
            <h1 className="font-display text-2xl sm:text-3xl font-normal text-slate-900 dark:text-white tracking-tight">
              {lang === 'vi' ? 'Danh sách cần xem xét' : 'Review Queue'}
            </h1>
            <p className="text-sm text-slate-500 dark:text-slate-400 mt-0.5">
              {lang === 'vi'
                ? 'Kiểm tra các trích dẫn cần xác minh từ bài nộp của sinh viên và cập nhật kết quả đánh giá.'
                : 'Inspect flagged citations from student submissions and confirm your final review result.'}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2.5 flex-wrap shrink-0">
          <span
            className="hidden lg:inline-flex items-center gap-1 px-2.5 py-1 rounded-xl bg-slate-50 dark:bg-slate-800/70 border border-slate-200/80 dark:border-slate-700 text-[11px] font-mono text-slate-500 dark:text-slate-400"
            title={
              lang === 'vi'
                ? 'Nhấn J / K để di chuyển nhanh giữa các trích dẫn'
                : 'Press J / K to move between citations'
            }
          >
            <kbd className="px-1 py-0.5 rounded bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 text-[10px]">
              J
            </kbd>
            <kbd className="px-1 py-0.5 rounded bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 text-[10px]">
              K
            </kbd>
            <span className="font-sans">
              {lang === 'vi' ? 'di chuyển' : 'navigate'}
            </span>
          </span>
          {resolvedSessionCount > 0 && (
            <span className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-emerald-50 dark:bg-emerald-950/70 border border-emerald-200/80 dark:border-emerald-800/70 text-xs font-semibold text-emerald-700 dark:text-emerald-300">
              <SuccessCheck size={14} />
              <span>
                {lang === 'vi'
                  ? `Đã xem xét ${resolvedSessionCount} mục`
                  : `${resolvedSessionCount} reviewed`}
              </span>
            </span>
          )}
          <span
            data-testid="pending-header-count-pill"
            className="inline-flex items-center gap-2 px-3 py-1.5 rounded-xl bg-slate-100 dark:bg-slate-800 text-xs font-medium text-slate-700 dark:text-slate-200"
          >
            <span
              className={`w-2 h-2 rounded-full ${
                counts.total > 0
                  ? 'bg-amber-500 animate-pulse'
                  : statusTab === 'pending'
                    ? 'bg-emerald-500'
                    : 'bg-slate-400'
              }`}
            />
            <span>
              {counts.total > 0
                ? lang === 'vi'
                  ? `${counts.total} mục trên ${totalPaperCount} bài nộp`
                  : `${counts.total} ${counts.total === 1 ? 'item' : 'items'} across ${totalPaperCount} ${totalPaperCount === 1 ? 'paper' : 'papers'}`
                : statusTab === 'resolved'
                  ? lang === 'vi'
                    ? 'Chưa có trích dẫn nào đã duyệt'
                    : 'No reviewed citations yet'
                  : statusTab === 'all'
                    ? lang === 'vi'
                      ? 'Chưa có trích dẫn nào'
                      : 'No citations yet'
                    : lang === 'vi'
                      ? 'Đã xem xét xong'
                      : 'All reviewed'}
            </span>
          </span>
        </div>
      </div>

      {/* BUG-23: Prominent Decision-Support Framing Banner */}
      <DecisionSupportBanner variant="compact" lang={lang} />

      {error && (
        <Alert variant="destructive" className="rounded-2xl">
          <AlertCircle className="h-4 w-4" />
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}

      {loadingClasses ? (
        <div className="flex items-center justify-center py-12">
          <Loader2 className="h-6 w-6 text-indigo-600 dark:text-indigo-400 animate-spin" />
          <span className="ml-3 text-slate-500 text-sm">{t('common.loading')}</span>
        </div>
      ) : classes.length === 0 ? (
        <Card className="rounded-2xl border-dashed border-slate-300 dark:border-slate-700 p-12 text-center space-y-3">
          <div>
            <p className="text-slate-700 dark:text-slate-300 font-medium">
              {lang === 'vi'
                ? 'Bạn chưa tạo lớp học nào.'
                : "You haven't created any classes yet."}
            </p>
            <p className="text-sm text-slate-500 mt-1">
              {lang === 'vi'
                ? 'Hãy tạo lớp học và nhận bài nộp từ sinh viên để bắt đầu rà soát trích dẫn.'
                : 'Create a class to receive student submissions and review flagged citations here.'}
            </p>
          </div>
          <Button asChild size="sm" variant="outline" className="rounded-xl">
            <Link to="/teacher/classes">
              {lang === 'vi' ? 'Đến trang Lớp học của tôi' : 'Go to My Classes'}
            </Link>
          </Button>
        </Card>
      ) : (
        <>
          {/* Priority Summary Overview: Summary Donut + Non-Truncating Responsive Filter Cards */}
          <div className="space-y-3.5">
            <Card className="p-4 sm:p-5 rounded-2xl bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 shadow-sm flex items-center gap-4">
              <DonutChart
                size={76}
                thickness={10}
                segments={
                  counts.total > 0
                    ? [
                        { value: counts.critical, color: '#f43f5e' },
                        { value: counts.warning, color: '#f59e0b' },
                        { value: counts.incomplete, color: '#fb923c' },
                        { value: counts.uncertain, color: '#94a3b8' },
                      ]
                    : [
                        {
                          value: 1,
                          color: statusTab === 'pending' ? '#10b981' : '#94a3b8',
                        },
                      ]
                }
                centerContent={
                  counts.total > 0 ? (
                    <span className="text-lg font-bold font-mono tabular-nums text-slate-900 dark:text-slate-100">
                      <NumberPopIn value={counts.total} />
                    </span>
                  ) : statusTab === 'pending' ? (
                    <SuccessCheck size={20} className="text-emerald-500" />
                  ) : (
                    <span className="text-lg font-bold font-mono tabular-nums text-slate-500 dark:text-slate-400">
                      0
                    </span>
                  )
                }
              />
              <div className="min-w-0 flex-1 space-y-1">
                <p
                  data-testid="pending-summary-title"
                  className="text-sm font-sans font-semibold text-slate-900 dark:text-slate-100"
                >
                  {counts.total > 0
                    ? lang === 'vi'
                      ? 'Phân loại mức độ ưu tiên'
                      : 'Priority Summary'
                    : statusTab === 'resolved'
                      ? lang === 'vi'
                        ? 'Chưa có trích dẫn nào đã duyệt'
                        : 'No reviewed citations yet'
                      : statusTab === 'all'
                        ? lang === 'vi'
                          ? 'Chưa có trích dẫn nào'
                          : 'No citations found'
                        : lang === 'vi'
                          ? 'Hoàn tất xem xét!'
                          : 'All Reviewed!'}
                </p>
                <p className="text-xs text-slate-500 dark:text-slate-400 leading-relaxed">
                  {counts.total > 0
                    ? lang === 'vi'
                      ? 'Chọn một nhóm bên dưới để lọc và ưu tiên kiểm tra các trích dẫn cần chú ý trước.'
                      : 'Choose a category below to filter and focus on similar citation issues first.'
                    : statusTab === 'resolved'
                      ? lang === 'vi'
                        ? 'Các trích dẫn bạn đã xác nhận hoặc đánh dấu sẽ hiển thị tại đây để tra cứu hoặc hoàn tác.'
                        : 'Citations you approve or flag will appear here so you can audit or revert decisions.'
                      : statusTab === 'all'
                        ? lang === 'vi'
                          ? 'Khi sinh viên nộp bài vào lớp này, các trích dẫn cần rà soát và đã duyệt sẽ hiển thị tại đây.'
                          : 'Once students submit papers in this class, flagged and reviewed citations will appear here.'
                        : lang === 'vi'
                          ? 'Tất cả trích dẫn cần chú ý trong lớp đã được giảng viên xem xét.'
                          : 'All flagged citations across your classes have been reviewed.'}
                </p>
              </div>
            </Card>

            <div className="grid grid-cols-2 sm:grid-cols-3 xl:grid-cols-5 gap-3">
              {filterCards.map((fc, idx) => {
                const active = severityFilter === fc.key;
                const isFifthOrphan = idx === 4;
                return (
                  <button
                    key={fc.key}
                    type="button"
                    data-testid={fc.testId}
                    aria-pressed={active}
                    onClick={() =>
                      setSeverityFilter((prev) =>
                        prev === fc.key && fc.key !== 'all' ? 'all' : fc.key,
                      )
                    }
                    className={`text-left p-3.5 rounded-2xl bg-white dark:bg-slate-900 border transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 flex flex-col justify-between gap-2 ${
                      isFifthOrphan ? 'col-span-2 sm:col-span-1' : ''
                    } ${
                      active
                        ? fc.activeClass
                        : 'border-slate-200/90 dark:border-slate-800 hover:border-slate-300 dark:hover:border-slate-700 shadow-sm'
                    }`}
                  >
                    <div className="flex items-start gap-1.5">
                      <span
                        className={`w-2 h-2 rounded-full shrink-0 mt-1 ${fc.dotClass}`}
                      />
                      <span className="text-xs font-medium text-slate-700 dark:text-slate-300 leading-snug break-words">
                        {fc.label}
                      </span>
                    </div>
                    <p
                      className={`text-2xl font-bold font-mono tabular-nums ${fc.valueClass}`}
                    >
                      <NumberPopIn value={fc.count} />
                    </p>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Review Queue Studio Container */}
          <div className="rounded-2xl border border-slate-200/90 dark:border-slate-800 bg-white dark:bg-slate-900 shadow-sm overflow-hidden">
            <StudioWindowHeader
              title={lang === 'vi' ? 'DANH SÁCH CẦN XEM XÉT' : 'REVIEW QUEUE'}
              badge={
                <Badge
                  variant="secondary"
                  className="font-mono text-[11px] bg-indigo-50 text-indigo-700 dark:bg-indigo-950 dark:text-indigo-300 border border-indigo-200/60 dark:border-indigo-800/60"
                >
                  {filteredReviews.length} / {reviews.length}
                </Badge>
              }
              rightSlot={
                <div className="flex flex-wrap items-center gap-2">
                  <SlidingFilterPills
                    value={statusTab}
                    onChange={handleChangeStatusTab}
                    ariaLabel={lang === 'vi' ? 'Trạng thái duyệt' : 'Review status'}
                    options={[
                      {
                        key: 'pending',
                        testId: 'pending-status-tab-pending',
                        label: lang === 'vi' ? 'Chờ duyệt' : 'Pending',
                      },
                      {
                        key: 'resolved',
                        testId: 'pending-status-tab-resolved',
                        label: lang === 'vi' ? 'Đã duyệt' : 'Resolved',
                      },
                      {
                        key: 'all',
                        testId: 'pending-status-tab-all',
                        label: lang === 'vi' ? 'Tất cả' : 'All',
                      },
                    ]}
                  />

                  <div
                    role="group"
                    aria-label={t('teacher.filterByClass')}
                    className="flex flex-wrap items-center gap-1.5"
                  >
                    <button
                      type="button"
                      data-testid="pending-filter-all-classes"
                      onClick={() => handleSelectClass(null)}
                      aria-pressed={selectedClassId === null}
                      className={`px-3 py-1.5 min-h-[36px] md:min-h-0 rounded-lg text-xs font-medium transition-colors cursor-pointer focus:outline-none focus:ring-2 focus:ring-indigo-500 ${
                        selectedClassId === null
                          ? 'bg-primary text-primary-foreground shadow-sm'
                          : 'bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 hover:bg-slate-200 dark:hover:bg-slate-700'
                      }`}
                    >
                      {lang === 'vi' ? 'Tất cả lớp' : 'All Classes'}
                    </button>
                    {classes.map((c) => {
                      const isActive = selectedClassId === c.id;
                      return (
                        <button
                          type="button"
                          key={c.id}
                          onClick={() => handleSelectClass(c.id)}
                          aria-pressed={isActive}
                          className={`px-3 py-1.5 min-h-[36px] md:min-h-0 rounded-lg text-xs font-medium transition-colors cursor-pointer focus:outline-none focus:ring-2 focus:ring-indigo-500 ${
                            isActive
                              ? 'bg-primary text-primary-foreground shadow-sm'
                              : 'bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 hover:bg-slate-200 dark:hover:bg-slate-700'
                          }`}
                        >
                          {c.name}
                        </button>
                      );
                    })}
                  </div>

                  <SlidingFilterPills
                    value={viewMode}
                    onChange={setViewMode}
                    ariaLabel={lang === 'vi' ? 'Chế độ hiển thị' : 'Display mode'}
                    options={[
                      {
                        key: 'grouped',
                        label: (
                          <>
                            <Layers className="h-3.5 w-3.5" />
                            <span>
                              {lang === 'vi' ? 'Gom theo bài nộp' : 'Group by Paper'}
                            </span>
                          </>
                        ),
                      },
                      {
                        key: 'flat',
                        label: (
                          <>
                            <List className="h-3.5 w-3.5" />
                            <span>
                              {lang === 'vi' ? 'Danh sách trích dẫn' : 'All Citations'}
                            </span>
                          </>
                        ),
                      },
                    ]}
                  />
                </div>
              }
            />

            {/* Search & Sort Toolbar */}
            {reviews.length > 0 && (
              <div className="px-4 sm:px-5 py-3 bg-slate-50/60 dark:bg-slate-950/40 border-b border-slate-200/80 dark:border-slate-800 flex flex-col sm:flex-row sm:items-center gap-2.5">
                <div className="relative flex-1 min-w-0">
                  <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-slate-400 pointer-events-none" />
                  <Input
                    type="text"
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    data-testid="pending-search-input"
                    placeholder={
                      lang === 'vi'
                        ? 'Tìm theo tên bài, sinh viên, lớp hoặc nội dung trích dẫn…'
                        : 'Search by paper filename, student, class, or citation text…'
                    }
                    aria-label={
                      lang === 'vi'
                        ? 'Tìm kiếm trong danh sách cần xem xét'
                        : 'Search review queue'
                    }
                    className="h-9 pl-9 pr-8 text-xs rounded-xl bg-white dark:bg-slate-900"
                  />
                  {searchQuery && (
                    <button
                      type="button"
                      onClick={() => setSearchQuery('')}
                      aria-label={lang === 'vi' ? 'Xóa tìm kiếm' : 'Clear search'}
                      className="absolute right-2.5 top-1/2 -translate-y-1/2 p-0.5 rounded text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 cursor-pointer"
                    >
                      <X className="h-3.5 w-3.5" />
                    </button>
                  )}
                </div>

                <div className="relative sm:w-64 shrink-0">
                  <ArrowUpDown className="absolute left-3 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-slate-400 pointer-events-none" />
                  <select
                    value={sortMode}
                    onChange={(e) => setSortMode(e.target.value as ReviewSortMode)}
                    data-testid="pending-sort-select"
                    aria-label={
                      lang === 'vi'
                        ? 'Sắp xếp danh sách cần xem xét'
                        : 'Sort review queue'
                    }
                    className="h-9 w-full pl-8 pr-8 rounded-xl border border-input bg-white dark:bg-slate-900 text-xs font-medium text-slate-700 dark:text-slate-200 focus:outline-none focus:ring-2 focus:ring-indigo-500 cursor-pointer"
                  >
                    <option value="urgent">
                      {lang === 'vi'
                        ? 'Ưu tiên lỗi nặng nhất'
                        : 'Most serious issues first'}
                    </option>
                    <option value="newest">
                      {lang === 'vi' ? 'Mới cập nhật nhất' : 'Newest first'}
                    </option>
                    <option value="paper">
                      {lang === 'vi' ? 'Tên bài nộp (A → Z)' : 'Paper title (A → Z)'}
                    </option>
                  </select>
                </div>
              </div>
            )}

            {loadingReviews ? (
              <div className="p-12 flex items-center justify-center gap-2.5 text-sm text-slate-500">
                <Loader2 className="h-5 w-5 animate-spin text-indigo-600" />
                <span>{t('common.loading')}</span>
              </div>
            ) : reviews.length === 0 ? (
              <div
                data-testid="pending-empty-state"
                className="p-12 text-center space-y-2"
              >
                {statusTab === 'pending' ? (
                  <>
                    <div className="w-12 h-12 rounded-2xl bg-emerald-50 dark:bg-emerald-950/60 border border-emerald-200/70 dark:border-emerald-800/70 flex items-center justify-center mx-auto text-emerald-700 dark:text-emerald-400">
                      <SuccessCheck size={22} />
                    </div>
                    <p className="text-base font-semibold text-slate-900 dark:text-slate-100">
                      {lang === 'vi'
                        ? 'Không có trích dẫn nào cần xem xét'
                        : 'No citations awaiting review'}
                    </p>
                    <p className="text-xs text-slate-500 dark:text-slate-400">
                      {lang === 'vi'
                        ? 'Hiện chưa có trích dẫn nào cần giảng viên kiểm tra thủ công.'
                        : 'No citations need manual review right now.'}
                    </p>
                  </>
                ) : (
                  <>
                    <div className="w-12 h-12 rounded-2xl bg-slate-100 dark:bg-slate-800 border border-slate-200/80 dark:border-slate-700 flex items-center justify-center mx-auto text-slate-500 dark:text-slate-400">
                      <ClipboardCheck className="h-5 w-5" />
                    </div>
                    <p className="text-base font-semibold text-slate-900 dark:text-slate-100">
                      {statusTab === 'resolved'
                        ? lang === 'vi'
                          ? 'Chưa có trích dẫn nào đã duyệt'
                          : 'No reviewed citations yet'
                        : lang === 'vi'
                          ? 'Chưa có trích dẫn nào trong lớp'
                          : 'No flagged or reviewed citations yet'}
                    </p>
                    <p className="text-xs text-slate-500 dark:text-slate-400">
                      {statusTab === 'resolved'
                        ? lang === 'vi'
                          ? 'Chuyển sang tab Chờ duyệt để kiểm tra các trích dẫn đang chờ xử lý.'
                          : 'Switch to Pending to review citations awaiting lecturer judgment.'
                        : lang === 'vi'
                          ? 'Các trích dẫn cần kiểm tra từ bài nộp của sinh viên sẽ xuất hiện tại đây.'
                          : 'Flagged and reviewed citations from student submissions will appear here.'}
                    </p>
                  </>
                )}
              </div>
            ) : filteredReviews.length === 0 ? (
              <div className="p-10 text-center space-y-3">
                <p className="text-sm font-medium text-slate-700 dark:text-slate-300">
                  {lang === 'vi'
                    ? 'Không còn mục nào khớp với bộ lọc hiện tại.'
                    : 'No items match the active search or category filter.'}
                </p>
                {hasActiveFilters && (
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    data-testid="pending-reset-severity-btn"
                    onClick={() => {
                      setSeverityFilter('all');
                      setSearchQuery('');
                    }}
                    className="gap-1.5 rounded-xl"
                  >
                    <RotateCcw className="h-3.5 w-3.5" />
                    {lang === 'vi'
                      ? `Xem tất cả ${reviews.length} mục còn lại`
                      : `Show all ${reviews.length} remaining items`}
                  </Button>
                )}
              </div>
            ) : viewMode === 'grouped' ? (
              <div className="p-3.5 sm:p-4 space-y-3.5 bg-slate-50/40 dark:bg-slate-950/30">
                <AnimatePresence initial={false}>
                  {submissionGroups.map((group) => {
                    const isOpen = !collapsedEssays[group.essayId];

                    return (
                      <m.div
                        key={group.essayId}
                        layout
                        exit={{ opacity: 0, y: -8, transition: TRANSITION_EXIT }}
                        className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 shadow-sm overflow-hidden"
                      >
                        <div className="px-4 py-3 bg-slate-50/80 dark:bg-slate-800/50 border-b border-slate-200/70 dark:border-slate-800 flex flex-wrap items-center justify-between gap-2.5">
                          <button
                            type="button"
                            onClick={() => toggleGroup(group.essayId)}
                            aria-expanded={isOpen}
                            className="flex flex-wrap items-center gap-2 min-w-0 flex-1 text-left cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 rounded-lg"
                          >
                            <FileFormatIcon filename={group.filename} size="xs" />
                            <span className="font-sans font-semibold text-sm sm:text-base text-slate-900 dark:text-white break-words">
                              {group.filename}
                            </span>
                            {group.studentLabel && (
                              <span
                                data-testid={`pending-group-student-${group.essayId}`}
                                className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-white dark:bg-slate-900 border border-slate-200/80 dark:border-slate-700 text-xs text-slate-600 dark:text-slate-300 shrink-0"
                              >
                                <UserIcon className="h-3 w-3 text-slate-400" />
                                {group.studentLabel}
                              </span>
                            )}
                            {group.className && (
                              <span
                                data-testid={`pending-group-class-${group.essayId}`}
                                className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-indigo-50/90 dark:bg-indigo-950/70 border border-indigo-200/80 dark:border-indigo-800/80 text-xs text-indigo-700 dark:text-indigo-300 font-medium shrink-0"
                              >
                                <GraduationCap className="h-3 w-3" />
                                {group.className}
                              </span>
                            )}
                            <span className="px-2 py-0.5 rounded-full bg-amber-100/80 dark:bg-amber-950/80 text-amber-800 dark:text-amber-300 text-xs font-semibold shrink-0">
                              {lang === 'vi'
                                ? `${group.items.length} mục`
                                : `${group.items.length} ${group.items.length === 1 ? 'item' : 'items'}`}
                            </span>
                          </button>

                          <div className="flex items-center gap-2 shrink-0">
                            <Link
                              to={`/verification/report/${group.essayId}`}
                              state={reportReturnState}
                              data-testid={`pending-full-report-link-${group.essayId}`}
                              className="inline-flex items-center gap-1 px-2.5 py-2 md:py-1 min-h-[40px] md:min-h-0 rounded-lg text-xs font-medium text-slate-600 dark:text-slate-300 hover:text-indigo-600 dark:hover:text-indigo-400 hover:bg-white dark:hover:bg-slate-800 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500"
                            >
                              <span>
                                {lang === 'vi' ? 'Mở toàn bộ bài' : 'Full Report'}
                              </span>
                              <ExternalLink className="h-3 w-3" />
                            </Link>
                            <button
                              type="button"
                              onClick={() => toggleGroup(group.essayId)}
                              aria-label={
                                isOpen
                                  ? lang === 'vi'
                                    ? 'Thu gọn bài nộp'
                                    : 'Collapse paper'
                                  : lang === 'vi'
                                    ? 'Mở rộng bài nộp'
                                    : 'Expand paper'
                              }
                              className="p-2 md:p-1.5 min-h-[40px] min-w-[40px] md:min-h-0 md:min-w-0 inline-flex items-center justify-center rounded-lg text-slate-400 hover:text-slate-700 dark:hover:text-slate-200 hover:bg-white dark:hover:bg-slate-800 transition-colors cursor-pointer"
                            >
                              <SymmetricChevron open={isOpen} size={15} />
                            </button>
                          </div>
                        </div>

                        <AccordionExpand open={isOpen}>
                          <div className="divide-y divide-slate-100 dark:divide-slate-800">
                            <AnimatePresence initial={false}>
                              {group.items.map((entry) =>
                                renderCitationCard(entry, false),
                              )}
                            </AnimatePresence>
                          </div>
                        </AccordionExpand>
                      </m.div>
                    );
                  })}
                </AnimatePresence>
              </div>
            ) : (
              <div className="divide-y divide-slate-100 dark:divide-slate-800">
                <AnimatePresence initial={false}>
                  {filteredReviews.map((entry) => renderCitationCard(entry, true))}
                </AnimatePresence>
              </div>
            )}

            {/* Pagination Footer ([TEACHER-04]) */}
            {(offset > 0 || hasNext) && (
              <div
                data-testid="pending-pagination"
                className="px-4 py-3 border-t border-slate-200/80 dark:border-slate-800 flex flex-wrap items-center justify-between gap-3 text-xs text-slate-500 dark:text-slate-400"
              >
                <span className="font-medium text-slate-700 dark:text-slate-300">
                  {lang === 'vi'
                    ? `Trang ${Math.floor(offset / REVIEWS_PAGE_SIZE) + 1}`
                    : `Page ${Math.floor(offset / REVIEWS_PAGE_SIZE) + 1}`}
                </span>
                <div className="flex items-center gap-2">
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    data-testid="pending-prev-page"
                    disabled={loadingReviews || offset === 0}
                    onClick={() =>
                      setOffset((o) => Math.max(0, o - REVIEWS_PAGE_SIZE))
                    }
                    className="min-h-[40px] md:min-h-0"
                  >
                    <ChevronLeft className="h-3.5 w-3.5" />
                    {lang === 'vi' ? 'Trang trước' : 'Previous'}
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    data-testid="pending-next-page"
                    disabled={loadingReviews || !hasNext}
                    onClick={() => setOffset((o) => o + REVIEWS_PAGE_SIZE)}
                    className="min-h-[40px] md:min-h-0"
                  >
                    {lang === 'vi' ? 'Trang sau' : 'Next'}
                    <ChevronRight className="h-3.5 w-3.5" />
                  </Button>
                </div>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
}
