import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import {
  FileText,
  Upload,
  Search,
  Clock,
  Trash2,
  RefreshCw,
  AlertTriangle,
  CheckCircle2,
  Loader2,
  Eye,
  Scale,
  XCircle,
  TrendingUp,
  Layers,
  ArrowUp,
  ArrowDown,
  ArrowUpDown,
  GraduationCap,
  ClipboardCheck,
  ArrowRight,
  Info,
  Sparkles,
  Users,
  Activity,
  User as UserIcon,
  FolderOpen,
} from 'lucide-react';
import { api, type EssayStats, type TeacherDashboard } from '@/api/client';
import { useAuth } from '@/contexts/AuthContext';
import { useToast } from '@/contexts/ToastContext';
import { ConfirmationModal } from '@/components/ConfirmationModal';
import { EssaySortSelect } from '@/components/EssaySortSelect';
import {
  DEFAULT_ESSAY_SORT,
  sortEssays,
  toggleEssayColumnSort,
  getEssayColumnAriaSort,
  type EssaySortOption,
  type EssaySortColumn,
} from '@/lib/essaySort';
import {
  formatCisScore,
  formatLocalizedDate,
  formatLocalizedDateTime,
  formatUserError,
  getCisBand,
  getVerdictDisplay,
  resolveAcademicLang,
} from '@/lib/academicTaxonomy';
import { matchesVietnameseSearch } from '@/lib/reportSelectors';
import { SCHOLARLY_APIS_LABEL } from '@/lib/productFacts';
import {
  FileFormatIcon,
  getDocumentFormat,
} from '@/components/FileFormatIcon';
import { useRole } from '@/hooks/useRole';
import {
  useEssays,
  useDeleteEssay,
  useDashboardStats,
  type DashboardStats,
} from '@/hooks/useEssays';
import { Card } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Badge } from '@/components/ui/badge';
import { Alert, AlertDescription } from '@/components/ui/alert';
import { NumberPopIn } from '@/components/ui/transitions';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';

/* ============================================================
   CITRA — Dashboard Page Component (Lean Solva Consensus #62)
   4 balanced KPIs + compact 1-line Verdict Distribution bar +
   10-row Recent Activity + 0px window drag-over & empty-state drop
   ============================================================ */

const RECENT_ACTIVITY_LIMIT = 10;
const ACCEPTED_DROP_EXTENSIONS = ['.pdf', '.docx', '.bib', '.ris'];

const DEFAULT_STATS: DashboardStats = {
  total_documents: 0,
  total_citations: 0,
  avg_cis_score: null,
  verified_rate: 0,
};

function isSupportedUploadFile(filename: string): boolean {
  const dotIdx = filename.lastIndexOf('.');
  if (dotIdx < 0) return false;
  return ACCEPTED_DROP_EXTENSIONS.includes(filename.slice(dotIdx).toLowerCase());
}

function formatLocaleInteger(value: number, lang: 'vi' | 'en'): string {
  return new Intl.NumberFormat(lang === 'vi' ? 'vi-VN' : 'en-US').format(value);
}

function getCisBadgeClass(
  score: number | null | undefined,
  isUnscannable: boolean,
): string {
  if (isUnscannable || typeof score !== 'number' || !Number.isFinite(score)) {
    return 'bg-slate-100 text-slate-600 border border-slate-200/80 dark:bg-slate-800 dark:text-slate-300 dark:border-slate-700';
  }
  return getCisBand(score).badgeClass;
}

function getAvgCisCardTone(
  score: number | null | undefined,
  hasError: boolean,
): { color: string; iconBox: string } {
  if (hasError || typeof score !== 'number' || !Number.isFinite(score)) {
    return {
      color: 'text-slate-600 dark:text-slate-400',
      iconBox:
        'bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-400 border-slate-200/80 dark:border-slate-700',
    };
  }
  const bandKey = getCisBand(score).key;
  switch (bandKey) {
    case 'excellent':
      return {
        color: 'text-emerald-700 dark:text-emerald-400',
        iconBox:
          'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400 border-emerald-500/20',
      };
    case 'good':
      return {
        color: 'text-sky-700 dark:text-sky-300',
        iconBox:
          'bg-sky-500/10 text-sky-700 dark:text-sky-300 border-sky-500/20',
      };
    case 'review':
      return {
        color: 'text-amber-800 dark:text-amber-400',
        iconBox:
          'bg-amber-500/10 text-amber-800 dark:text-amber-400 border-amber-500/20',
      };
    case 'critical':
      return {
        color: 'text-rose-700 dark:text-rose-400',
        iconBox:
          'bg-rose-500/10 text-rose-700 dark:text-rose-400 border-rose-500/20',
      };
  }
}

function formatDocumentMeta(
  filename: string,
  numPages: number,
  lang: 'vi' | 'en',
): string {
  const fmt = getDocumentFormat(filename);
  if (fmt === 'bib') return 'BibTeX';
  if (fmt === 'ris') return 'RIS';
  const formatLabel = fmt === 'docx' ? 'Word (.docx)' : 'PDF';
  if (numPages > 0) {
    const pageUnit =
      lang === 'vi' ? 'trang' : numPages === 1 ? 'page' : 'pages';
    return `${formatLabel} · ${numPages} ${pageUnit}`;
  }
  return formatLabel;
}

function isValidEssayStatsPayload(value: unknown): value is EssayStats {
  if (!value || typeof value !== 'object') return false;
  const v = value as Record<string, unknown>;
  return (
    typeof v.verified === 'number' &&
    typeof v.metadata_error === 'number' &&
    typeof v.suspected_hallucination === 'number'
  );
}

export function DashboardPage() {
  const { t, i18n } = useTranslation();
  const navigate = useNavigate();
  const toast = useToast();
  const { user } = useAuth();
  const { isTeacher, isAdmin, canBatchUpload } = useRole();
  const { data: essays = [], isLoading, error, refetch, isFetching } = useEssays();
  const {
    data: stats = DEFAULT_STATS,
    incompleteMetadataCount,
    refetchStats,
  } = useDashboardStats();
  const deleteMutation = useDeleteEssay();
  const [searchQuery, setSearchQuery] = useState('');
  const [sortBy, setSortBy] = useState<EssaySortOption>(DEFAULT_ESSAY_SORT);
  const [confirmDeleteId, setConfirmDeleteId] = useState<number | null>(null);
  const [teacherOverview, setTeacherOverview] = useState<TeacherDashboard | null>(
    null,
  );
  const [windowDragActive, setWindowDragActive] = useState(false);
  const [emptyDropActive, setEmptyDropActive] = useState(false);
  const windowDragDepthRef = useRef(0);
  const emptyDragDepthRef = useRef(0);

  const lang = resolveAcademicLang(i18n.resolvedLanguage || i18n.language);

  const errorMessage = error
    ? formatUserError(error, lang, t('error.network'))
    : null;

  const {
    data: verdictStats = null,
    refetch: refetchDistribution,
  } = useQuery({
    queryKey: ['dashboard-verdict-distribution', essays.length],
    queryFn: async () => {
      try {
        const res = await api.getEssayStats();
        return isValidEssayStatsPayload(res) ? res : null;
      } catch {
        return null;
      }
    },
    enabled: essays.length > 0 && !errorMessage,
    staleTime: 30_000,
    retry: false,
  });

  useEffect(() => {
    if (!isTeacher || typeof api.getTeacherDashboard !== 'function') {
      setTeacherOverview(null);
      return;
    }
    let cancelled = false;
    api
      .getTeacherDashboard()
      .then((res) => {
        if (!cancelled && res && typeof res === 'object') {
          setTeacherOverview(res);
        }
      })
      .catch(() => {
        if (!cancelled) setTeacherOverview(null);
      });
    return () => {
      cancelled = true;
    };
  }, [isTeacher]);

  const handoffDroppedFileToUpload = useCallback(
    (droppedFile: File) => {
      if (!isSupportedUploadFile(droppedFile.name)) {
        toast.error(t('upload.onlyPdfSupported'));
        return;
      }
      navigate('/upload', { state: { droppedFile } });
    },
    [navigate, t, toast],
  );

  // Zero-chrome 0px-at-rest window drag-over overlay (#62 Consensus)
  useEffect(() => {
    const hasDraggedFiles = (e: DragEvent): boolean => {
      const types = e.dataTransfer?.types;
      if (!types) return false;
      return Array.from(types).includes('Files');
    };

    const onDragEnter = (e: DragEvent) => {
      if (!hasDraggedFiles(e)) return;
      e.preventDefault();
      windowDragDepthRef.current += 1;
      setWindowDragActive(true);
    };

    const onDragOver = (e: DragEvent) => {
      if (!hasDraggedFiles(e)) return;
      e.preventDefault();
    };

    const onDragLeave = (e: DragEvent) => {
      if (!hasDraggedFiles(e)) return;
      windowDragDepthRef.current = Math.max(0, windowDragDepthRef.current - 1);
      if (windowDragDepthRef.current === 0) {
        setWindowDragActive(false);
      }
    };

    const onDrop = (e: DragEvent) => {
      windowDragDepthRef.current = 0;
      setWindowDragActive(false);
      if (!hasDraggedFiles(e)) return;
      e.preventDefault();
      const dropped = e.dataTransfer?.files?.[0];
      if (dropped) {
        handoffDroppedFileToUpload(dropped);
      }
    };

    window.addEventListener('dragenter', onDragEnter);
    window.addEventListener('dragover', onDragOver);
    window.addEventListener('dragleave', onDragLeave);
    window.addEventListener('drop', onDrop);
    return () => {
      window.removeEventListener('dragenter', onDragEnter);
      window.removeEventListener('dragover', onDragOver);
      window.removeEventListener('dragleave', onDragLeave);
      window.removeEventListener('drop', onDrop);
    };
  }, [handoffDroppedFileToUpload]);

  const deletingId = deleteMutation.isPending
    ? (deleteMutation.variables ?? null)
    : null;

  const confirmDeleteEssay = useMemo(
    () =>
      confirmDeleteId !== null
        ? essays.find((e) => e.id === confirmDeleteId) ?? null
        : null,
    [confirmDeleteId, essays],
  );

  const handleDelete = async () => {
    const id = confirmDeleteId;
    if (id == null) return;
    setConfirmDeleteId(null);
    try {
      await deleteMutation.mutateAsync(id);
      toast.success(t('dashboard.documentDeleted'));
    } catch (err) {
      toast.error(formatUserError(err, lang, t('dashboard.deleteFailed')));
    }
  };

  // Filter essays by NFD/NFC accent-insensitive Vietnamese search ([HIST-01]) and sort
  const filteredEssays = useMemo(() => {
    const filtered = essays.filter(
      (essay) =>
        matchesVietnameseSearch(essay.filename, searchQuery) ||
        (essay.owner_username
          ? matchesVietnameseSearch(essay.owner_username, searchQuery)
          : false) ||
        (essay.class_name
          ? matchesVietnameseSearch(essay.class_name, searchQuery)
          : false),
    );
    return sortEssays(filtered, sortBy);
  }, [essays, searchQuery, sortBy]);

  const visibleEssays = useMemo(
    () => filteredEssays.slice(0, RECENT_ACTIVITY_LIMIT),
    [filteredEssays],
  );
  const hasOverflowHistory =
    essays.length > RECENT_ACTIVITY_LIMIT ||
    filteredEssays.length > RECENT_ACTIVITY_LIMIT;
  const historyAllHref = searchQuery.trim()
    ? `/history?q=${encodeURIComponent(searchQuery.trim())}`
    : '/history';

  const cisTooltip =
    lang === 'vi'
      ? 'Điểm trích dẫn (CIS, thang 0–100 — phản ánh độ chính xác tài liệu tham khảo, không phải điểm bài viết): 85–100 Xuất sắc · 70–84 Khá tốt · 50–69 Cần rà soát · < 50 Cần kiểm tra kỹ'
      : 'Citation Score (CIS, 0–100 — reflects reference accuracy, not your essay grade): 85–100 Excellent · 70–84 Good · 50–69 Needs Review · < 50 Needs Careful Review';

  const renderSortHeaderButton = (
    column: EssaySortColumn,
    label: string,
    title?: string,
  ) => {
    const ariaSort = getEssayColumnAriaSort(sortBy, column);
    const isActive = ariaSort !== 'none';
    return (
      <button
        type="button"
        title={title}
        data-testid={`dashboard-sort-col-${column}`}
        onClick={() => setSortBy((prev) => toggleEssayColumnSort(prev, column))}
        className={`group/sort inline-flex items-center gap-1 font-mono text-[11px] uppercase tracking-wider transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring rounded ${
          isActive
            ? 'text-slate-900 dark:text-slate-100 font-bold'
            : 'text-slate-500 dark:text-slate-400 hover:text-slate-800 dark:hover:text-slate-200'
        }`}
      >
        <span>{label}</span>
        {ariaSort === 'ascending' ? (
          <ArrowUp className="h-3 w-3 shrink-0" aria-hidden="true" />
        ) : ariaSort === 'descending' ? (
          <ArrowDown className="h-3 w-3 shrink-0" aria-hidden="true" />
        ) : (
          <ArrowUpDown
            className="hidden lg:inline-block h-3 w-3 opacity-45 group-hover/sort:opacity-90 shrink-0 transition-opacity"
            aria-hidden="true"
          />
        )}
      </button>
    );
  };

  const hasError = Boolean(errorMessage);
  const avgCisTone = getAvgCisCardTone(stats.avg_cis_score, hasError);

  // 4 balanced KPI cards (#62 Consensus)
  const statCards = [
    {
      id: 'documents',
      label: t('dashboard.totalDocuments'),
      value: hasError
        ? '—'
        : formatLocaleInteger(stats.total_documents, lang),
      sub:
        lang === 'vi'
          ? 'Tài liệu học thuật đã kiểm tra'
          : 'Checked academic documents',
      tooltip: undefined as string | undefined,
      icon: FileText,
      color: 'text-slate-900 dark:text-slate-100',
      iconBox:
        'bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300 border-slate-200/80 dark:border-slate-700',
    },
    {
      id: 'citations',
      label: t('dashboard.totalCitations'),
      value: hasError
        ? '—'
        : formatLocaleInteger(stats.total_citations, lang),
      sub:
        lang === 'vi'
          ? 'Tổng số trích dẫn đã tìm thấy'
          : 'Total citations found across your files',
      tooltip: undefined as string | undefined,
      icon: Scale,
      color: 'text-emerald-700 dark:text-emerald-400',
      iconBox:
        'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400 border-emerald-500/20',
    },
    {
      id: 'cis',
      label: lang === 'vi' ? 'Điểm trích dẫn TB' : 'Avg. Citation Score',
      value: hasError ? '—' : formatCisScore(stats.avg_cis_score),
      sub:
        lang === 'vi'
          ? 'Độ chính xác trích dẫn (0–100, không phải điểm bài viết)'
          : 'Citation accuracy (0–100, not an essay grade)',
      tooltip: cisTooltip,
      icon: TrendingUp,
      color: avgCisTone.color,
      iconBox: avgCisTone.iconBox,
    },
    {
      id: 'verified',
      label: t('dashboard.verifiedRate'),
      value: hasError
        ? '—'
        : stats.verified_rate > 0
          ? `${stats.verified_rate}%`
          : '—',
      sub:
        lang === 'vi'
          ? `Đối chiếu trên ${SCHOLARLY_APIS_LABEL} thư viện học thuật`
          : `Checked across ${SCHOLARLY_APIS_LABEL} scholarly libraries`,
      tooltip: undefined as string | undefined,
      icon: CheckCircle2,
      color: 'text-sky-700 dark:text-sky-300',
      iconBox:
        'bg-sky-500/10 text-sky-700 dark:text-sky-300 border-sky-500/20',
    },
  ];

  // Compact 1-line Verdict Distribution bar segments (#62 Consensus + RC-3)
  const verdictDistribution = useMemo(() => {
    if (!verdictStats || hasError || essays.length === 0) return null;
    const verified = Math.max(0, verdictStats.verified ?? 0);
    const metadataError = Math.max(0, verdictStats.metadata_error ?? 0);
    const suspected = Math.max(0, verdictStats.suspected_hallucination ?? 0);
    const unresolved = Math.max(0, verdictStats.unresolved ?? 0);
    const resource = Math.max(0, verdictStats.resource ?? 0);
    const total = verified + metadataError + suspected + unresolved + resource;
    if (total <= 0) return null;

    const segments = [
      {
        key: 'verified' as const,
        label: getVerdictDisplay('verified', lang).label,
        count: verified,
        barClass: 'bg-emerald-500 dark:bg-emerald-400',
        dotClass: 'bg-emerald-500',
      },
      {
        key: 'metadata_error' as const,
        label: getVerdictDisplay('metadata_error', lang).label,
        count: metadataError,
        barClass: 'bg-amber-500 dark:bg-amber-400',
        dotClass: 'bg-amber-500',
      },
      {
        key: 'suspected_hallucination' as const,
        label: getVerdictDisplay('suspected_hallucination', lang).label,
        count: suspected,
        barClass: 'bg-rose-500 dark:bg-rose-400',
        dotClass: 'bg-rose-500',
      },
      ...(unresolved > 0
        ? [
            {
              key: 'unresolved' as const,
              label: getVerdictDisplay('unresolved', lang).label,
              count: unresolved,
              barClass: 'bg-slate-400 dark:bg-slate-500',
              dotClass: 'bg-slate-400',
            },
          ]
        : []),
      {
        key: 'resource' as const,
        label: getVerdictDisplay('resource', lang).label,
        count: resource,
        barClass: 'bg-violet-500 dark:bg-violet-400',
        dotClass: 'bg-violet-500',
      },
    ];

    return { total, segments };
  }, [verdictStats, hasError, essays.length, lang]);

  const handleRetryAll = () => {
    void refetch();
    void refetchStats();
    void refetchDistribution();
  };

  return (
    <div className="space-y-6 pb-8">
      {/* 0px-at-rest Full-Window Drag-Over Overlay (#62 Consensus) */}
      {windowDragActive && (
        <div
          data-testid="dashboard-drop-overlay"
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/45 backdrop-blur-sm p-6 pointer-events-none"
        >
          <div className="max-w-md w-full rounded-2xl border-2 border-dashed border-primary bg-white/95 dark:bg-slate-900/95 px-8 py-10 text-center shadow-2xl space-y-3">
            <div className="w-14 h-14 mx-auto rounded-2xl bg-slate-100 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 flex items-center justify-center">
              <Upload className="h-7 w-7 text-slate-900 dark:text-slate-100" />
            </div>
            <p className="font-solva-serif font-light text-2xl text-slate-900 dark:text-slate-100">
              {lang === 'vi'
                ? 'Thả tệp để bắt đầu kiểm tra ngay'
                : 'Drop your file to start checking'}
            </p>
            <p className="text-xs text-slate-600 dark:text-slate-400">
              {lang === 'vi'
                ? 'Hỗ trợ PDF (.pdf), Word (.docx), BibTeX (.bib) và RIS (.ris)'
                : 'Supports PDF (.pdf), Word (.docx), BibTeX (.bib), and RIS (.ris)'}
            </p>
          </div>
        </div>
      )}

      {/* Page Header Banner */}
      <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 p-5 sm:p-6 shadow-sm flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="space-y-1.5 min-w-0">
          <h1 className="font-solva-serif font-normal text-2xl sm:text-3xl tracking-tight text-slate-900 dark:text-slate-100">
            {t('dashboard.title')}
          </h1>
          <p className="text-sm text-slate-600 dark:text-slate-400">
            {t('dashboard.subtitle')}
          </p>
        </div>

        <div className="flex items-center gap-2 sm:gap-2.5 flex-wrap shrink-0">
          {canBatchUpload && (
            <Button
              asChild
              variant="outline"
              size="sm"
              className="h-10 rounded-xl font-medium border-slate-200 dark:border-slate-700 whitespace-nowrap"
            >
              <Link to="/batch-upload" data-testid="batch-check-link">
                <Layers className="h-4 w-4 text-slate-700 dark:text-slate-300" />
                <span>{t('nav.batchCheck')}</span>
              </Link>
            </Button>
          )}
          <Button
            asChild
            size="sm"
            className="h-10 px-4 rounded-xl bg-primary hover:bg-primary-hover text-primary-foreground font-semibold shadow-sm btn-shimmer whitespace-nowrap"
          >
            <Link to="/upload">
              <Upload className="h-4 w-4" />
              {t('dashboard.newCheck')}
            </Link>
          </Button>
        </div>
      </div>

      {/* Teacher Quick Teaching Overview Banner */}
      {isTeacher && (
        <div
          data-testid="dashboard-teacher-overview"
          className="rounded-2xl bg-gradient-to-r from-slate-50 via-white to-slate-50/90 dark:from-slate-900 dark:via-slate-900 dark:to-slate-900 border border-slate-200/90 dark:border-slate-800 p-4 sm:p-5 shadow-sm flex flex-col md:flex-row md:items-center justify-between gap-4"
        >
          <div className="flex items-start gap-3 min-w-0">
            <div className="p-2.5 rounded-xl bg-slate-100 dark:bg-slate-800 text-slate-800 dark:text-slate-200 border border-slate-200/80 dark:border-slate-700 shrink-0">
              <GraduationCap className="h-5 w-5" />
            </div>
            <div className="min-w-0 space-y-1">
              <h2 className="font-sans text-sm sm:text-base font-semibold text-slate-900 dark:text-white">
                {lang === 'vi'
                  ? 'Không gian Giảng dạy & Rà soát'
                  : 'Teaching & Citation Review'}
              </h2>
              <p className="text-xs text-slate-600 dark:text-slate-400">
                {teacherOverview
                  ? lang === 'vi'
                    ? `${teacherOverview.total_classes} lớp học · ${teacherOverview.total_students} sinh viên · ${teacherOverview.pending_reviews} trích dẫn chờ duyệt`
                    : `${teacherOverview.total_classes} ${teacherOverview.total_classes === 1 ? 'class' : 'classes'} · ${teacherOverview.total_students} ${teacherOverview.total_students === 1 ? 'student' : 'students'} · ${teacherOverview.pending_reviews} pending ${teacherOverview.pending_reviews === 1 ? 'review' : 'reviews'}`
                  : lang === 'vi'
                    ? 'Quản lý các lớp học phần và rà soát các trích dẫn cần giảng viên xác nhận.'
                    : 'Manage your classes and review flagged student citations.'}
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2 shrink-0">
            <Button
              asChild
              variant="outline"
              size="sm"
              className="h-9 rounded-xl font-semibold border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 whitespace-nowrap"
            >
              <Link to="/teacher/classes" data-testid="dashboard-teacher-classes-link">
                <GraduationCap className="h-3.5 w-3.5 text-slate-700 dark:text-slate-300" />
                <span>{lang === 'vi' ? 'Lớp học của tôi' : 'My Classes'}</span>
                <ArrowRight className="h-3.5 w-3.5 opacity-60" />
              </Link>
            </Button>
            <Button
              asChild
              size="sm"
              className="h-9 rounded-xl font-semibold bg-primary hover:bg-primary-hover text-primary-foreground whitespace-nowrap"
            >
              <Link to="/teacher/reviews" data-testid="dashboard-teacher-reviews-link">
                <ClipboardCheck className="h-3.5 w-3.5" />
                <span>{lang === 'vi' ? 'Duyệt trích dẫn' : 'Review Citations'}</span>
                {teacherOverview && teacherOverview.pending_reviews > 0 && (
                  <span
                    data-testid="dashboard-teacher-pending-count"
                    className="ml-0.5 inline-flex items-center justify-center min-w-[1.25rem] h-5 px-1.5 rounded-full text-[11px] font-mono font-bold bg-amber-400 text-slate-950"
                  >
                    {teacherOverview.pending_reviews}
                  </span>
                )}
              </Link>
            </Button>
          </div>
        </div>
      )}

      {/* 4 Balanced Aggregate Metric Cards */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4">
        {statCards.map((card) => {
          const Icon = card.icon;
          return (
            <Card
              key={card.id}
              data-testid={`dashboard-kpi-${card.id}`}
              title={card.tooltip}
              className="card group relative overflow-hidden rounded-2xl bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 p-3.5 sm:p-5 shadow-sm hover:shadow-md hover:-translate-y-0.5 hover:border-slate-300 dark:hover:border-slate-700 transition-[box-shadow,transform,border-color] duration-200"
            >
              <div className="flex items-start justify-between gap-3 mb-3">
                <div className={`p-2.5 rounded-xl border ${card.iconBox}`}>
                  <Icon className="h-5 w-5" />
                </div>
              </div>
              <p
                data-testid={`dashboard-kpi-value-${card.id}`}
                className={`text-xl sm:text-2xl xl:text-3xl font-bold font-mono tabular-nums tracking-tight ${card.color}`}
              >
                <NumberPopIn value={card.value} />
              </p>
              <div className="flex items-center gap-1.5 flex-wrap mt-1">
                <p className="text-sm font-semibold text-slate-800 dark:text-slate-200 inline-flex items-center gap-1">
                  <span>{card.label}</span>
                  {card.tooltip && (
                    <Info
                      className="h-3.5 w-3.5 text-slate-400 shrink-0"
                      aria-hidden="true"
                    />
                  )}
                </p>
                {!hasError && card.id === 'citations' && incompleteMetadataCount > 0 && (
                  <span
                    data-testid="dashboard-incomplete-ref-chip"
                    title={
                      lang === 'vi'
                        ? 'Các mục tài liệu tham khảo còn thiếu tác giả, năm xuất bản hoặc nơi công bố'
                        : 'Reference entries missing author, publication year, or journal/publisher'
                    }
                    className="inline-flex items-center px-1.5 py-0.5 rounded-md text-[10px] font-medium bg-amber-50 text-amber-800 border border-amber-200 dark:bg-amber-950/60 dark:text-amber-300 dark:border-amber-800/70"
                  >
                    {lang === 'vi'
                      ? `${incompleteMetadataCount} mục thiếu thông tin trích dẫn`
                      : `${incompleteMetadataCount} incomplete ${incompleteMetadataCount === 1 ? 'reference' : 'references'}`}
                  </span>
                )}
              </div>
              <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5 leading-snug">
                {card.sub}
              </p>
            </Card>
          );
        })}
      </div>

      {/* Compact 1-Line Verdict Distribution Bar (#62 Consensus) */}
      {verdictDistribution && (
        <div
          data-testid="dashboard-verdict-distribution"
          className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 px-4 sm:px-5 py-3.5 shadow-sm space-y-2.5"
        >
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <span className="font-sans font-semibold text-slate-700 dark:text-slate-200">
              {lang === 'vi' ? 'Phân bố kết quả trích dẫn' : 'Verdict Distribution'}
            </span>
            <div className="flex flex-wrap items-center gap-x-3.5 gap-y-1 text-slate-600 dark:text-slate-300">
              {verdictDistribution.segments.map((seg) => (
                <span
                  key={seg.key}
                  data-testid={`dashboard-verdict-seg-${seg.key}`}
                  className="inline-flex items-center gap-1.5 whitespace-nowrap"
                >
                  <span
                    className={`w-2 h-2 rounded-full shrink-0 ${seg.dotClass}`}
                    aria-hidden="true"
                  />
                  <span>{seg.label}</span>
                  <span className="font-mono font-semibold text-slate-900 dark:text-slate-100 tabular-nums">
                    {formatLocaleInteger(seg.count, lang)}
                  </span>
                </span>
              ))}
            </div>
          </div>
          <div
            className="h-2 w-full rounded-full overflow-hidden flex bg-slate-100 dark:bg-slate-800"
            role="img"
            aria-label={
              lang === 'vi'
                ? 'Biểu đồ phân bố phán quyết trích dẫn'
                : 'Citation verdict distribution bar'
            }
          >
            {verdictDistribution.segments.map((seg) => {
              if (seg.count <= 0) return null;
              const pct = (seg.count / verdictDistribution.total) * 100;
              return (
                <div
                  key={seg.key}
                  style={{ width: `${pct}%` }}
                  title={`${seg.label}: ${formatLocaleInteger(seg.count, lang)} (${Math.round(pct)}%)`}
                  className={`h-full transition-[width] duration-300 ${seg.barClass}`}
                />
              );
            })}
          </div>
        </div>
      )}

      {/* Inline Error Alert with Retry (when cached rows exist alongside an error) */}
      {errorMessage && essays.length > 0 && (
        <Alert
          variant="destructive"
          data-testid="dashboard-error-banner"
          className="rounded-2xl flex items-center justify-between gap-3"
        >
          <div className="flex items-center gap-2.5 min-w-0">
            <AlertTriangle className="h-5 w-5 shrink-0" />
            <AlertDescription>{errorMessage}</AlertDescription>
          </div>
          <Button
            type="button"
            variant="outline"
            size="sm"
            data-testid="dashboard-retry-btn"
            onClick={handleRetryAll}
            disabled={isFetching}
            className="h-8 rounded-xl shrink-0 bg-white dark:bg-slate-900"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${isFetching ? 'animate-spin' : ''}`} />
            <span>{t('common.retry')}</span>
          </Button>
        </Alert>
      )}

      {/* Document Registry & Recent Activity */}
      <Card className="p-0 overflow-hidden rounded-2xl border border-slate-200/90 dark:border-slate-800 bg-white dark:bg-slate-900 shadow-sm">
        {/* Top Toolbar */}
        <div
          data-testid="dashboard-toolbar"
          className="px-4 sm:px-6 py-3.5 bg-slate-50/80 dark:bg-slate-900/90 border-b border-slate-200/80 dark:border-slate-800 flex flex-col xl:flex-row xl:flex-wrap xl:items-center justify-between gap-3 min-w-0"
        >
          <div className="flex items-center gap-2.5 min-w-0 flex-wrap">
            <h2 className="font-sans text-sm font-semibold text-slate-800 dark:text-slate-200">
              {t('dashboard.recentActivity')}
            </h2>
            <Badge
              variant="secondary"
              className="font-mono text-[11px] bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300 border border-slate-200/80 dark:border-slate-700 shrink-0"
            >
              {visibleEssays.length} / {essays.length}
            </Badge>
            {hasOverflowHistory && (
              <Link
                to={historyAllHref}
                data-testid="dashboard-view-all-history"
                className="inline-flex items-center gap-1 text-xs font-medium text-slate-700 dark:text-slate-300 hover:text-slate-950 dark:hover:text-white underline underline-offset-4 transition-colors whitespace-nowrap"
              >
                <span>
                  {lang === 'vi'
                    ? `Xem tất cả ${formatLocaleInteger(essays.length, lang)} trong Lịch sử`
                    : `View all ${formatLocaleInteger(essays.length, lang)} in History`}
                </span>
                <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            )}
          </div>

          {/* Sort, Search & Inline Refresh Controls (bounded widths, zero overflow across 375–1440px) */}
          <div
            data-testid="dashboard-toolbar-controls"
            className="flex flex-col sm:flex-row sm:flex-wrap items-stretch sm:items-center gap-2 w-full xl:w-auto min-w-0 max-w-full"
          >
            <EssaySortSelect
              value={sortBy}
              onChange={setSortBy}
              className="shrink-0"
            />
            <div className="flex items-center gap-2 flex-nowrap w-full sm:w-auto min-w-0 max-w-full">
              <div
                data-testid="dashboard-search-box"
                className="relative flex-1 sm:flex-none w-full sm:w-52 lg:w-56 xl:w-64 min-w-0"
              >
                <Search
                  className="absolute left-3.5 top-1/2 -translate-y-1/2 h-4 w-4 text-slate-400 dark:text-slate-500 pointer-events-none"
                  aria-hidden="true"
                />
                <Input
                  type="text"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder={t('dashboard.searchPlaceholder')}
                  aria-label={
                    lang === 'vi' ? 'Tìm kiếm tài liệu' : 'Search documents'
                  }
                  className="h-9 w-full pl-9 pr-8 text-xs rounded-xl bg-white dark:bg-slate-950 border-slate-200 dark:border-slate-800"
                />
                {searchQuery && (
                  <button
                    type="button"
                    onClick={() => setSearchQuery('')}
                    aria-label={
                      lang === 'vi' ? 'Xóa tìm kiếm' : 'Clear search'
                    }
                    className="absolute right-2.5 top-1/2 -translate-y-1/2 p-0.5 text-slate-400 hover:text-slate-600 dark:hover:text-slate-300"
                  >
                    <XCircle className="h-4 w-4" />
                  </button>
                )}
              </div>
              <Button
                type="button"
                variant="outline"
                size="icon"
                onClick={handleRetryAll}
                disabled={isFetching}
                aria-label={
                  lang === 'vi'
                    ? 'Làm mới danh sách tài liệu'
                    : 'Refresh essays list'
                }
                title={t('common.refresh')}
                className="h-9 w-9 shrink-0 rounded-xl border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950"
              >
                <RefreshCw
                  className={`h-4 w-4 ${isFetching ? 'animate-spin' : ''}`}
                />
              </Button>
            </div>
          </div>
        </div>

        {/* Loading / Error Recovery / Empty State / Table */}
        {isLoading && essays.length === 0 ? (
          <div className="p-14 flex flex-col items-center justify-center">
            <Loader2 className="h-8 w-8 text-slate-700 dark:text-slate-300 animate-spin mb-4" />
            <p className="text-sm text-slate-600 dark:text-slate-300">
              {t('dashboard.loadingDocuments')}
            </p>
          </div>
        ) : errorMessage && essays.length === 0 ? (
          /* Error Recovery Card ([DASH-03], [EDGE-08]) — NEVER renders "No documents yet" */
          <div
            data-testid="dashboard-error-recovery"
            role="alert"
            className="p-10 sm:p-14 text-center space-y-4"
          >
            <div className="flex items-center justify-center w-14 h-14 rounded-2xl bg-rose-50 dark:bg-rose-950/60 border border-rose-200 dark:border-rose-800/80 mx-auto">
              <AlertTriangle className="h-7 w-7 text-rose-700 dark:text-rose-400" />
            </div>
            <div className="space-y-1.5 max-w-md mx-auto">
              <h3 className="font-sans text-lg font-semibold text-slate-900 dark:text-slate-100">
                {lang === 'vi'
                  ? 'Không thể tải danh sách tài liệu'
                  : 'Unable to load your documents'}
              </h3>
              <p className="text-sm text-slate-600 dark:text-slate-400">
                {errorMessage}
              </p>
            </div>
            <Button
              type="button"
              size="sm"
              data-testid="dashboard-retry-btn"
              onClick={handleRetryAll}
              disabled={isFetching}
              className="h-10 px-5 rounded-xl bg-primary hover:bg-primary-hover text-primary-foreground font-semibold"
            >
              <RefreshCw
                className={`h-4 w-4 ${isFetching ? 'animate-spin' : ''}`}
              />
              <span>{t('common.retry')}</span>
            </Button>
          </div>
        ) : filteredEssays.length === 0 ? (
          searchQuery ? (
            <div className="p-14 text-center">
              <div className="flex items-center justify-center w-16 h-16 rounded-2xl bg-slate-100 dark:bg-slate-800 border border-slate-200/80 dark:border-slate-700 mx-auto mb-4">
                <FileText className="h-8 w-8 text-slate-400 dark:text-slate-500" />
              </div>
              <h3 className="font-sans text-lg font-semibold text-slate-900 dark:text-slate-100 mb-1.5">
                {t('dashboard.noDocumentsFound')}
              </h3>
              <p className="text-sm text-slate-600 dark:text-slate-400 mb-4">
                {t('dashboard.noDocumentsMatch', { query: searchQuery })}
              </p>
              <Button
                variant="outline"
                size="sm"
                onClick={() => setSearchQuery('')}
                className="rounded-xl"
              >
                {t('dashboard.clearSearch')}
              </Button>
            </div>
          ) : (
            /* Empty-state-only drop-ready card with role-appropriate CTAs (#62 + [UX-03]) */
            <div
              data-testid="dashboard-empty-state"
              onDragEnter={(e) => {
                e.preventDefault();
                e.stopPropagation();
                emptyDragDepthRef.current += 1;
                setEmptyDropActive(true);
              }}
              onDragOver={(e) => {
                e.preventDefault();
                e.stopPropagation();
              }}
              onDragLeave={(e) => {
                e.preventDefault();
                e.stopPropagation();
                emptyDragDepthRef.current = Math.max(
                  0,
                  emptyDragDepthRef.current - 1,
                );
                if (emptyDragDepthRef.current === 0) {
                  setEmptyDropActive(false);
                }
              }}
              onDrop={(e) => {
                e.preventDefault();
                e.stopPropagation();
                emptyDragDepthRef.current = 0;
                setEmptyDropActive(false);
                const dropped = e.dataTransfer?.files?.[0];
                if (dropped) {
                  handoffDroppedFileToUpload(dropped);
                }
              }}
              className="p-6 sm:p-10"
            >
              <div
                className={`rounded-2xl border-2 border-dashed p-8 sm:p-10 text-center transition-colors ${
                  emptyDropActive
                    ? 'border-primary bg-slate-100/80 dark:bg-slate-800/70'
                    : 'border-slate-300/90 dark:border-slate-700 bg-slate-50/60 dark:bg-slate-950/50'
                }`}
              >
                <div className="flex items-center justify-center w-14 h-14 rounded-2xl bg-white dark:bg-slate-900 border border-slate-200/80 dark:border-slate-700 mx-auto mb-4 shadow-sm">
                  <Upload className="h-6 w-6 text-slate-700 dark:text-slate-300" />
                </div>
                <h3 className="font-sans text-lg font-semibold text-slate-900 dark:text-slate-100 mb-1.5">
                  {t('dashboard.noDocumentsYet')}
                </h3>
                <p className="text-sm text-slate-600 dark:text-slate-400 mb-2 max-w-md mx-auto">
                  {isAdmin
                    ? t('dashboard.noDocumentsAdmin')
                    : isTeacher
                      ? t('dashboard.noDocumentsTeacher')
                      : t('dashboard.noDocumentsStudent')}
                </p>
                <p className="text-xs text-slate-500 dark:text-slate-400 mb-6">
                  {lang === 'vi'
                    ? 'Kéo thả tệp .pdf, .docx, .bib hoặc .ris vào đây để bắt đầu kiểm tra ngay.'
                    : 'Drop a .pdf, .docx, .bib, or .ris file anywhere here to start checking immediately.'}
                </p>

                <div className="flex flex-wrap items-center justify-center gap-2.5">
                  {isTeacher ? (
                    <>
                      <Button
                        asChild
                        className="rounded-xl bg-primary hover:bg-primary-hover text-primary-foreground font-semibold"
                      >
                        <Link
                          to="/teacher/classes"
                          data-testid="dashboard-empty-teacher-classes-cta"
                        >
                          <GraduationCap className="h-4 w-4" />
                          <span>
                            {lang === 'vi' ? 'Quản lý lớp học' : 'Manage Classes'}
                          </span>
                        </Link>
                      </Button>
                      <Button asChild variant="outline" className="rounded-xl">
                        <Link to="/upload">
                          <Upload className="h-4 w-4" />
                          <span>{t('dashboard.uploadDocument')}</span>
                        </Link>
                      </Button>
                      {canBatchUpload && (
                        <Button asChild variant="outline" className="rounded-xl">
                          <Link to="/batch-upload">
                            <Layers className="h-4 w-4" />
                            <span>{t('nav.batchCheck')}</span>
                          </Link>
                        </Button>
                      )}
                    </>
                  ) : isAdmin ? (
                    <>
                      <Button
                        asChild
                        className="rounded-xl bg-primary hover:bg-primary-hover text-primary-foreground font-semibold"
                      >
                        <Link
                          to="/upload"
                          data-testid="dashboard-empty-admin-upload-cta"
                        >
                          <Upload className="h-4 w-4" />
                          <span>{t('dashboard.uploadDocument')}</span>
                        </Link>
                      </Button>
                      <Button asChild variant="outline" className="rounded-xl">
                        <Link
                          to="/admin/users"
                          data-testid="dashboard-empty-admin-users-cta"
                        >
                          <Users className="h-4 w-4" />
                          <span>
                            {lang === 'vi' ? 'Quản lý tài khoản' : 'Manage Accounts'}
                          </span>
                        </Link>
                      </Button>
                      <Button asChild variant="outline" className="rounded-xl">
                        <Link to="/admin/system">
                          <Activity className="h-4 w-4" />
                          <span>
                            {lang === 'vi' ? 'Trạng thái hệ thống' : 'System Health'}
                          </span>
                        </Link>
                      </Button>
                    </>
                  ) : (
                    <>
                      <Button
                        asChild
                        className="rounded-xl bg-primary hover:bg-primary-hover text-primary-foreground font-semibold"
                      >
                        <Link
                          to="/upload"
                          data-testid="dashboard-empty-student-upload-cta"
                        >
                          <Upload className="h-4 w-4" />
                          <span>{t('dashboard.uploadDocument')}</span>
                        </Link>
                      </Button>
                      <Button asChild variant="outline" className="rounded-xl">
                        <Link
                          to="/sandbox"
                          data-testid="dashboard-empty-student-sandbox-cta"
                        >
                          <Sparkles className="h-4 w-4" />
                          <span>{t('nav.liveSandbox')}</span>
                        </Link>
                      </Button>
                    </>
                  )}
                </div>
              </div>
            </div>
          )
        ) : (
          <Table className="t-skel-reveal block md:table">
            <TableHeader className="hidden md:table-header-group">
              <TableRow className="bg-slate-50/50 dark:bg-slate-900/50 border-b border-slate-200/80 dark:border-slate-800">
                <TableHead
                  aria-sort={getEssayColumnAriaSort(sortBy, 'name')}
                  className="w-full font-mono text-[11px] uppercase tracking-wider text-slate-500 dark:text-slate-400 py-3 px-3.5 xl:px-5"
                >
                  {renderSortHeaderButton('name', t('dashboard.tableDocument'))}
                </TableHead>
                <TableHead className="whitespace-nowrap font-mono text-[11px] uppercase tracking-wider text-slate-500 dark:text-slate-400 py-3 px-2 xl:px-4">
                  {lang === 'vi' ? 'Trích dẫn' : 'Citations'}
                </TableHead>
                <TableHead
                  aria-sort={getEssayColumnAriaSort(sortBy, 'cis')}
                  className="whitespace-nowrap font-mono text-[11px] uppercase tracking-wider text-slate-500 dark:text-slate-400 py-3 px-2 xl:px-4"
                >
                  {renderSortHeaderButton(
                    'cis',
                    lang === 'vi' ? 'Điểm trích dẫn' : 'Citation Score',
                    cisTooltip,
                  )}
                </TableHead>
                <TableHead
                  aria-sort={getEssayColumnAriaSort(sortBy, 'date')}
                  className="whitespace-nowrap font-mono text-[11px] uppercase tracking-wider text-slate-500 dark:text-slate-400 py-3 px-2 xl:px-4"
                >
                  {renderSortHeaderButton('date', t('dashboard.tableUploaded'))}
                </TableHead>
                <TableHead className="whitespace-nowrap font-mono text-[11px] uppercase tracking-wider text-slate-500 dark:text-slate-400 py-3 px-3.5 xl:px-5 text-right">
                  {t('dashboard.tableActions')}
                </TableHead>
              </TableRow>
            </TableHeader>
            <TableBody className="block md:table-row-group divide-y divide-slate-100 dark:divide-slate-800/80">
              {visibleEssays.map((essay) => {
                const jobStatus = (essay.job_status || 'completed').toLowerCase();
                const isQueued = jobStatus === 'queued';
                const isProcessing = jobStatus === 'processing';
                const isInProgress = isQueued || isProcessing;
                const isFailed = jobStatus === 'failed';
                const targetHref =
                  isInProgress || isFailed
                    ? `/verification/processing/${essay.id}`
                    : `/verification/report/${essay.id}`;
                const reportLinkState = targetHref.startsWith('/verification/report/')
                  ? { returnTo: '/dashboard', returnLabel: t('nav.dashboard') }
                  : undefined;

                const isZeroCitations =
                  !isInProgress &&
                  !isFailed &&
                  typeof essay.num_citations === 'number' &&
                  essay.num_citations === 0;
                const isUnscannableCis = isFailed || isInProgress || isZeroCitations;
                const cisDisplay = isZeroCitations
                  ? lang === 'vi'
                    ? 'Chưa có trích dẫn'
                    : 'No citations'
                  : formatCisScore(essay.cis_score, {
                      isUnscannable: isFailed || isInProgress,
                    });
                const cisTone = getCisBadgeClass(
                  essay.cis_score,
                  isUnscannableCis,
                );

                // Citations column display (#62 Consensus)
                let citationsCellDisplay = '—';
                if (!isInProgress && !isFailed) {
                  if (
                    typeof essay.num_citations === 'number' &&
                    essay.num_citations === 0
                  ) {
                    citationsCellDisplay =
                      lang === 'vi' ? '0 trích dẫn' : '0 citations';
                  } else if (
                    typeof essay.num_citations === 'number' &&
                    typeof essay.num_verified === 'number'
                  ) {
                    citationsCellDisplay =
                      lang === 'vi'
                        ? `${essay.num_verified}/${essay.num_citations} xác minh`
                        : `${essay.num_verified}/${essay.num_citations} verified`;
                  } else if (typeof essay.num_citations === 'number') {
                    citationsCellDisplay =
                      lang === 'vi'
                        ? `${essay.num_citations} trích dẫn`
                        : `${essay.num_citations} ${essay.num_citations === 1 ? 'citation' : 'citations'}`;
                  }
                }

                // Ownership check ([DASH-02] P1): only Admin or essay owner may delete
                const canDelete =
                  isAdmin || (user != null && essay.user_id === user.id);

                return (
                  <TableRow
                    key={essay.id}
                    className="flex flex-col md:table-row p-3.5 md:p-0 gap-2 md:gap-0 group hover:bg-slate-50/80 dark:hover:bg-slate-900/60 transition-colors"
                  >
                    <TableCell className="py-0 md:py-3.5 px-0 md:px-3.5 xl:px-5 min-w-0 w-full md:max-w-0 overflow-hidden">
                      <div className="flex items-center gap-2.5 xl:gap-3 min-w-0">
                        <FileFormatIcon filename={essay.filename} size="md" />
                        <div className="min-w-0 flex-1">
                          <div className="flex items-center gap-2 flex-wrap min-w-0">
                            <Link
                              to={targetHref}
                              state={reportLinkState}
                              title={essay.filename}
                              data-testid={`dashboard-essay-link-${essay.id}`}
                              className="font-sans text-sm font-medium text-slate-900 dark:text-slate-100 hover:underline underline-offset-4 truncate min-w-0 max-w-full block transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring rounded"
                            >
                              {essay.filename}
                            </Link>
                            {isQueued && (
                              <span
                                data-testid={`job-status-badge-${essay.id}`}
                                className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[11px] font-medium bg-amber-50 dark:bg-amber-950/70 text-amber-800 dark:text-amber-300 border border-amber-200/80 dark:border-amber-800/80 shrink-0"
                              >
                                <span className="w-1.5 h-1.5 rounded-full bg-amber-500 animate-pulse" />
                                {lang === 'vi' ? 'Đang chờ lượt' : 'Queued'}
                              </span>
                            )}
                            {isProcessing && (
                              <span
                                data-testid={`job-status-badge-${essay.id}`}
                                className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[11px] font-medium bg-sky-50 dark:bg-sky-950/70 text-sky-700 dark:text-sky-300 border border-sky-200/80 dark:border-sky-800/80 shrink-0"
                              >
                                <span className="w-1.5 h-1.5 rounded-full bg-sky-500 animate-pulse" />
                                {lang === 'vi' ? 'Đang xử lý' : 'Processing'}
                              </span>
                            )}
                            {isFailed && (
                              <span
                                data-testid={`job-status-badge-${essay.id}`}
                                title={
                                  essay.job_error
                                    ? formatUserError(essay.job_error, lang)
                                    : undefined
                                }
                                className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-medium bg-rose-50 dark:bg-rose-950/70 text-rose-700 dark:text-rose-300 border border-rose-200/80 dark:border-rose-800/80 shrink-0"
                              >
                                <AlertTriangle className="h-3 w-3" />
                                {lang === 'vi' ? 'Thất bại' : 'Failed'}
                              </span>
                            )}
                            {isFailed && essay.quota_charged === false && (
                              <span
                                data-testid={`job-refund-badge-${essay.id}`}
                                className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-medium bg-emerald-50 dark:bg-emerald-950/70 text-emerald-700 dark:text-emerald-300 border border-emerald-200/80 dark:border-emerald-800/80 shrink-0"
                              >
                                {lang === 'vi' ? 'Hoàn lượt' : 'Credit Refunded'}
                              </span>
                            )}
                          </div>
                          <div className="flex flex-wrap items-center gap-1.5 mt-0.5 min-w-0">
                            <p className="text-xs text-slate-500 dark:text-slate-400 truncate">
                              {formatDocumentMeta(
                                essay.filename,
                                essay.num_pages,
                                lang,
                              )}
                            </p>
                            {(isTeacher || isAdmin) && essay.owner_username && (
                              <span
                                data-testid={`dashboard-owner-badge-${essay.id}`}
                                className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-md text-[10px] font-medium bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300 border border-slate-200/80 dark:border-slate-700 shrink-0"
                              >
                                <UserIcon className="h-2.5 w-2.5" aria-hidden="true" />
                                <span>{essay.owner_username}</span>
                              </span>
                            )}
                            {(isTeacher || isAdmin) && essay.class_name && (
                              <span
                                data-testid={`dashboard-class-badge-${essay.id}`}
                                className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-md text-[10px] font-medium bg-sky-50 text-sky-700 dark:bg-sky-950/60 dark:text-sky-300 border border-sky-200/80 dark:border-sky-800/70 shrink-0"
                              >
                                <FolderOpen className="h-2.5 w-2.5" aria-hidden="true" />
                                <span>{essay.class_name}</span>
                              </span>
                            )}
                          </div>
                        </div>
                      </div>
                    </TableCell>
                    <TableCell className="py-0 md:py-4 px-0 md:px-2 xl:px-4 whitespace-nowrap flex items-center justify-between md:table-cell">
                      <span className="md:hidden text-[11px] font-medium uppercase text-slate-400">
                        {lang === 'vi' ? 'Trích dẫn' : 'Citations'}
                      </span>
                      <span
                        data-testid={`dashboard-essay-citations-${essay.id}`}
                        className="inline-flex items-center px-2.5 py-0.5 rounded-md bg-slate-100 dark:bg-slate-800 text-xs font-mono tabular-nums font-medium text-slate-700 dark:text-slate-300"
                      >
                        {citationsCellDisplay}
                      </span>
                    </TableCell>
                    <TableCell className="py-0 md:py-4 px-0 md:px-2 xl:px-4 whitespace-nowrap flex items-center justify-between md:table-cell">
                      <span className="md:hidden text-[11px] font-medium uppercase text-slate-400">
                        {lang === 'vi' ? 'Điểm trích dẫn' : 'Citation Score'}
                      </span>
                      <span
                        data-testid={`essay-cis-${essay.id}`}
                        title={cisTooltip}
                        className={`inline-flex items-center px-2.5 py-0.5 rounded-md text-xs font-mono tabular-nums font-semibold ${cisTone}`}
                      >
                        {cisDisplay}
                      </span>
                    </TableCell>
                    <TableCell className="py-0 md:py-4 px-0 md:px-2 xl:px-4 whitespace-nowrap flex items-center justify-between md:table-cell">
                      <span className="md:hidden text-[11px] font-medium uppercase text-slate-400">
                        {t('dashboard.tableUploaded')}
                      </span>
                      <div
                        title={formatLocalizedDateTime(essay.uploaded_at, lang)}
                        className="flex items-center gap-1.5 text-xs font-mono text-slate-600 dark:text-slate-300 whitespace-nowrap"
                      >
                        <Clock className="h-3.5 w-3.5 text-slate-400 shrink-0" />
                        {formatLocalizedDate(essay.uploaded_at, lang)}
                      </div>
                    </TableCell>
                    <TableCell className="py-1 md:py-4 px-0 md:px-3.5 xl:px-5 whitespace-nowrap text-right">
                      <div className="flex items-center justify-end gap-1.5 pt-2 md:pt-0 border-t md:border-t-0 border-slate-100 dark:border-slate-800/60">
                        <Link
                          to={targetHref}
                          state={reportLinkState}
                          data-testid={`dashboard-primary-action-${essay.id}`}
                          className="flex-1 md:flex-initial inline-flex items-center justify-center gap-1.5 px-3 py-1.5 text-xs font-semibold whitespace-nowrap shrink-0 rounded-xl bg-slate-100 dark:bg-slate-800 text-slate-800 dark:text-slate-200 border border-slate-200/80 dark:border-slate-700 hover:bg-primary hover:text-primary-foreground hover:border-primary transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring"
                        >
                          <Eye className="h-3.5 w-3.5 shrink-0" />
                          {isInProgress
                            ? lang === 'vi'
                              ? 'Xem tiến trình'
                              : 'Live Progress'
                            : isFailed
                              ? lang === 'vi'
                                ? 'Chi tiết lỗi'
                                : 'View Error'
                              : t('dashboard.viewReport')}
                        </Link>
                        {canDelete && (
                          <button
                            type="button"
                            onClickCapture={(e) => {
                              e.preventDefault();
                              e.stopPropagation();
                              setConfirmDeleteId(essay.id);
                            }}
                            disabled={deletingId === essay.id}
                            className="p-2 shrink-0 rounded-xl text-slate-400 hover:text-red-600 dark:hover:text-red-400 hover:bg-red-50 dark:hover:bg-red-950/50 transition-colors disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring"
                            title={t('common.delete')}
                            aria-label={`${t('common.delete')} ${essay.filename}`}
                          >
                            {deletingId === essay.id ? (
                              <Loader2 className="h-4 w-4 animate-spin" />
                            ) : (
                              <Trash2 className="h-4 w-4" />
                            )}
                          </button>
                        )}
                      </div>
                    </TableCell>
                  </TableRow>
                );
              })}
            </TableBody>
          </Table>
        )}

        {/* Footer Bar */}
        {essays.length > 0 && (
          <div className="px-4 sm:px-5 py-3 bg-slate-50/70 dark:bg-slate-900/70 border-t border-slate-200/80 dark:border-slate-800 flex flex-col sm:flex-row items-center justify-between gap-2 text-xs text-slate-500 dark:text-slate-400">
            <p>
              {t('dashboard.showingCount', {
                shown: visibleEssays.length,
                total: essays.length,
              })}
            </p>
            {hasOverflowHistory && (
              <Link
                to={historyAllHref}
                data-testid="dashboard-footer-view-all"
                className="inline-flex items-center gap-1 font-semibold text-slate-800 dark:text-slate-200 hover:underline underline-offset-4"
              >
                <span>
                  {lang === 'vi'
                    ? `Xem tất cả ${formatLocaleInteger(essays.length, lang)} trong Lịch sử`
                    : `View all ${formatLocaleInteger(essays.length, lang)} in History`}
                </span>
                <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            )}
          </div>
        )}
      </Card>

      <ConfirmationModal
        isOpen={confirmDeleteId !== null}
        title={
          confirmDeleteEssay
            ? lang === 'vi'
              ? `Xóa vĩnh viễn "${confirmDeleteEssay.filename}"?`
              : `Permanently delete "${confirmDeleteEssay.filename}"?`
            : t('dashboard.deleteConfirmTitle')
        }
        message={
          confirmDeleteEssay
            ? lang === 'vi'
              ? `Báo cáo và kết quả phân tích của "${confirmDeleteEssay.filename}" sẽ bị xóa vĩnh viễn và không thể khôi phục.`
              : `This will permanently remove "${confirmDeleteEssay.filename}" and its verification report. This action cannot be undone.`
            : t('dashboard.deleteConfirmMessage')
        }
        confirmLabel={t('common.delete')}
        cancelLabel={t('common.cancel')}
        variant="danger"
        onConfirm={handleDelete}
        onCancel={() => setConfirmDeleteId(null)}
      />
    </div>
  );
}
