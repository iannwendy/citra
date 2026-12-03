import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useLocation, useSearchParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import {
  Loader2,
  FileText,
  Trash2,
  Search,
  Clock,
  Upload,
  XCircle,
  RefreshCw,
  ChevronRight,
  ChevronLeft,
  AlertTriangle,
  Layers,
  User as UserIcon,
  FolderOpen,
} from 'lucide-react';
import { useAuth } from '@/contexts/AuthContext';
import { useToast } from '@/contexts/ToastContext';
import { ConfirmationModal } from '@/components/ConfirmationModal';
import { EssaySortSelect } from '@/components/EssaySortSelect';
import {
  DEFAULT_ESSAY_SORT,
  isValidEssaySortOption,
  sortEssays,
  type EssaySortOption,
} from '@/lib/essaySort';
import {
  formatCisScore,
  formatLocalizedDate,
  formatLocalizedDateTime,
  formatUserError,
  getCisBand,
  resolveAcademicLang,
  type CisBandKey,
} from '@/lib/academicTaxonomy';
import { matchesVietnameseSearch } from '@/lib/reportSelectors';
import {
  FileFormatIcon,
  getDocumentFormat,
} from '@/components/FileFormatIcon';
import { useRole } from '@/hooks/useRole';
import { useEssays, useDeleteEssay, type EssaySummary } from '@/hooks/useEssays';
import { Card } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Badge } from '@/components/ui/badge';
import { Alert, AlertDescription } from '@/components/ui/alert';

/* ============================================================
   CITRA — History Page Component
   Archived verification reports with URL-synced CIS band,
   format, sort, search (NFD/NFC Vietnamese), and pagination
   ============================================================ */

const PAGE_SIZE = 15;

type CisBandFilter = 'all' | CisBandKey;
type FileTypeFilter = 'all' | 'pdf' | 'docx' | 'bib_ris';

const VALID_BAND_FILTERS: ReadonlySet<string> = new Set([
  'all',
  'excellent',
  'good',
  'review',
  'critical',
]);

const VALID_TYPE_FILTERS: ReadonlySet<string> = new Set([
  'all',
  'pdf',
  'docx',
  'bib_ris',
]);

function parseBandParam(raw: string | null): CisBandFilter {
  return raw && VALID_BAND_FILTERS.has(raw) ? (raw as CisBandFilter) : 'all';
}

function parseTypeParam(raw: string | null): FileTypeFilter {
  return raw && VALID_TYPE_FILTERS.has(raw) ? (raw as FileTypeFilter) : 'all';
}

function parseSortParam(raw: string | null): EssaySortOption {
  return isValidEssaySortOption(raw) ? raw : DEFAULT_ESSAY_SORT;
}

function parsePageParam(raw: string | null): number {
  if (!raw || !/^\d+$/.test(raw)) return 1;
  const parsed = Number(raw);
  return parsed >= 1 ? parsed : 1;
}

function matchesEssayFileType(
  item: EssaySummary,
  fileType: FileTypeFilter,
): boolean {
  if (fileType === 'all') return true;
  const fmt = getDocumentFormat(item.filename);
  if (fileType === 'pdf') return fmt === 'pdf';
  if (fileType === 'docx') return fmt === 'docx';
  if (fileType === 'bib_ris') return fmt === 'bib' || fmt === 'ris';
  return true;
}

function matchesEssayCisBand(
  item: EssaySummary,
  cisBand: CisBandFilter,
): boolean {
  if (cisBand === 'all') return true;
  const jobStatus = (item.job_status || 'completed').toLowerCase();
  const isCompleted = jobStatus === 'completed';
  const isZeroCitations =
    typeof item.num_citations === 'number' && item.num_citations === 0;
  const score = item.cis_score;
  if (
    !isCompleted ||
    isZeroCitations ||
    typeof score !== 'number' ||
    !Number.isFinite(score)
  ) {
    return false;
  }
  return getCisBand(score).key === cisBand;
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

function formatHistoryFormatBadge(
  filename: string,
  numPages: number,
  lang: 'vi' | 'en',
  pagesPluralLabel: string,
): string {
  const fmt = getDocumentFormat(filename);
  if (fmt === 'bib') return 'BibTeX';
  if (fmt === 'ris') return 'RIS';
  const formatPrefix = fmt === 'docx' ? 'Word (.docx)' : 'PDF';
  if (numPages > 0) {
    const unit = lang !== 'vi' && numPages === 1 ? 'page' : pagesPluralLabel;
    return `${formatPrefix} · ${numPages} ${unit}`;
  }
  return formatPrefix;
}

function scrollHistoryToTop(): void {
  if (typeof document !== 'undefined') {
    const mainEl = document.getElementById('main-content');
    if (mainEl && typeof mainEl.scrollTo === 'function') {
      mainEl.scrollTo({ top: 0, behavior: 'smooth' });
    }
  }
  if (typeof window !== 'undefined' && typeof window.scrollTo === 'function') {
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }
}

export function HistoryPage() {
  const { t, i18n } = useTranslation();
  const location = useLocation();
  const [searchParams, setSearchParams] = useSearchParams();
  const toast = useToast();
  const { user } = useAuth();
  const { isTeacher, isAdmin, canBatchUpload } = useRole();
  const {
    data: items = [],
    isLoading,
    error,
    refetch,
    isFetching,
  } = useEssays();
  const deleteMutation = useDeleteEssay();
  const [confirmDeleteId, setConfirmDeleteId] = useState<number | null>(null);

  const searchQuery = searchParams.get('q') ?? '';
  const cisBand = parseBandParam(searchParams.get('band'));
  const fileType = parseTypeParam(searchParams.get('type'));
  const sortBy = parseSortParam(searchParams.get('sort'));
  const page = parsePageParam(searchParams.get('page'));

  const lang = resolveAcademicLang(i18n.resolvedLanguage || i18n.language);

  const updateQueryParams = useCallback(
    (
      patch: Partial<{
        q: string;
        band: CisBandFilter;
        type: FileTypeFilter;
        sort: EssaySortOption;
        page: number;
      }>,
    ) => {
      setSearchParams(
        (prev) => {
          const next = new URLSearchParams(prev);

          const nextQ = patch.q !== undefined ? patch.q : (prev.get('q') ?? '');
          const nextBand =
            patch.band !== undefined
              ? patch.band
              : parseBandParam(prev.get('band'));
          const nextType =
            patch.type !== undefined
              ? patch.type
              : parseTypeParam(prev.get('type'));
          const nextSort =
            patch.sort !== undefined
              ? patch.sort
              : parseSortParam(prev.get('sort'));
          const nextPage =
            patch.page !== undefined
              ? patch.page
              : parsePageParam(prev.get('page'));

          if (nextQ) next.set('q', nextQ);
          else next.delete('q');

          if (nextBand !== 'all') next.set('band', nextBand);
          else next.delete('band');

          if (nextType !== 'all') next.set('type', nextType);
          else next.delete('type');

          if (nextSort !== DEFAULT_ESSAY_SORT) next.set('sort', nextSort);
          else next.delete('sort');

          if (nextPage > 1) next.set('page', String(nextPage));
          else next.delete('page');

          return next;
        },
        { replace: true },
      );
    },
    [setSearchParams],
  );

  const setSearchQuery = (nextQ: string) =>
    updateQueryParams({ q: nextQ, page: 1 });
  const setCisBand = (nextBand: CisBandFilter) =>
    updateQueryParams({ band: nextBand, page: 1 });
  const setFileType = (nextType: FileTypeFilter) =>
    updateQueryParams({ type: nextType, page: 1 });
  const setSortBy = (nextSort: EssaySortOption) =>
    updateQueryParams({ sort: nextSort, page: 1 });
  const goToPage = (nextPage: number) => {
    updateQueryParams({ page: nextPage });
    scrollHistoryToTop();
  };

  const errorMessage = error
    ? formatUserError(error, lang, t('error.network'))
    : null;
  const deletingId = deleteMutation.isPending
    ? (deleteMutation.variables ?? null)
    : null;

  const confirmDeleteEssay = useMemo(
    () =>
      confirmDeleteId !== null
        ? items.find((item) => item.id === confirmDeleteId) ?? null
        : null,
    [confirmDeleteId, items],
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

  // Search-matched items using NFD/NFC accent-insensitive Vietnamese search ([HIST-01])
  const searchMatchedItems = useMemo(() => {
    if (!searchQuery.trim()) return items;
    return items.filter(
      (item) =>
        matchesVietnameseSearch(item.filename, searchQuery) ||
        (item.owner_username
          ? matchesVietnameseSearch(item.owner_username, searchQuery)
          : false) ||
        (item.class_name
          ? matchesVietnameseSearch(item.class_name, searchQuery)
          : false),
    );
  }, [items, searchQuery]);

  // Live chip counts cross-filtered against the opposite facet
  const bandCounts = useMemo(() => {
    const typeScoped = searchMatchedItems.filter((item) =>
      matchesEssayFileType(item, fileType),
    );
    const counts: Record<CisBandFilter, number> = {
      all: typeScoped.length,
      excellent: 0,
      good: 0,
      review: 0,
      critical: 0,
    };
    for (const item of typeScoped) {
      if (matchesEssayCisBand(item, 'excellent')) counts.excellent += 1;
      else if (matchesEssayCisBand(item, 'good')) counts.good += 1;
      else if (matchesEssayCisBand(item, 'review')) counts.review += 1;
      else if (matchesEssayCisBand(item, 'critical')) counts.critical += 1;
    }
    return counts;
  }, [searchMatchedItems, fileType]);

  const typeCounts = useMemo(() => {
    const bandScoped = searchMatchedItems.filter((item) =>
      matchesEssayCisBand(item, cisBand),
    );
    const counts: Record<FileTypeFilter, number> = {
      all: bandScoped.length,
      pdf: 0,
      docx: 0,
      bib_ris: 0,
    };
    for (const item of bandScoped) {
      const fmt = getDocumentFormat(item.filename);
      if (fmt === 'pdf') counts.pdf += 1;
      else if (fmt === 'docx') counts.docx += 1;
      else if (fmt === 'bib' || fmt === 'ris') counts.bib_ris += 1;
    }
    return counts;
  }, [searchMatchedItems, cisBand]);

  const filteredItems = useMemo(() => {
    const filtered = searchMatchedItems.filter(
      (item) =>
        matchesEssayFileType(item, fileType) &&
        matchesEssayCisBand(item, cisBand),
    );
    return sortEssays(filtered, sortBy);
  }, [searchMatchedItems, sortBy, cisBand, fileType]);

  const totalPages = Math.max(1, Math.ceil(filteredItems.length / PAGE_SIZE));
  const safePage = Math.min(page, totalPages);

  useEffect(() => {
    if (!isLoading && page > totalPages) {
      updateQueryParams({ page: totalPages });
    }
  }, [isLoading, page, totalPages, updateQueryParams]);

  const startIndex = (safePage - 1) * PAGE_SIZE;
  const paginatedItems = useMemo(
    () => filteredItems.slice(startIndex, startIndex + PAGE_SIZE),
    [filteredItems, startIndex],
  );
  const rangeStart = filteredItems.length === 0 ? 0 : startIndex + 1;
  const rangeEnd = Math.min(startIndex + PAGE_SIZE, filteredItems.length);

  const hasActiveFilters =
    Boolean(searchQuery.trim()) || cisBand !== 'all' || fileType !== 'all';

  const resetAllFilters = () => {
    updateQueryParams({ q: '', band: 'all', type: 'all', page: 1 });
  };

  const cisTooltip =
    lang === 'vi'
      ? 'Điểm trích dẫn (CIS, thang 0–100 — không phải điểm chấm bài viết): 85–100 Xuất sắc · 70–84 Khá tốt · 50–69 Cần rà soát · < 50 Cần kiểm tra kỹ'
      : 'Citation Score (CIS, 0–100 — reflects reference accuracy, not your essay grade): 85–100 Excellent · 70–84 Good · 50–69 Needs Review · < 50 Needs Careful Review';

  const cisBandOptions: Array<{
    key: CisBandFilter;
    label: string;
    activeClass: string;
  }> = [
    {
      key: 'all',
      label: lang === 'vi' ? 'Tất cả' : 'All',
      activeClass:
        'bg-slate-900 text-white border-slate-900 dark:bg-slate-100 dark:text-slate-900 dark:border-slate-100',
    },
    {
      key: 'excellent',
      label: `${getCisBand(95, lang).shortLabel} (85–100)`,
      activeClass:
        'bg-emerald-700 text-white border-emerald-700 dark:bg-emerald-500 dark:text-slate-950 dark:border-emerald-500',
    },
    {
      key: 'good',
      label: `${getCisBand(75, lang).shortLabel} (70–84)`,
      activeClass:
        'bg-sky-700 text-white border-sky-700 dark:bg-sky-400 dark:text-slate-950 dark:border-sky-400',
    },
    {
      key: 'review',
      label: `${getCisBand(60, lang).shortLabel} (50–69)`,
      activeClass:
        'bg-amber-700 text-white border-amber-700 dark:bg-amber-400 dark:text-slate-950 dark:border-amber-400',
    },
    {
      key: 'critical',
      label: `${getCisBand(30, lang).shortLabel} (< 50)`,
      activeClass:
        'bg-rose-700 text-white border-rose-700 dark:bg-rose-400 dark:text-slate-950 dark:border-rose-400',
    },
  ];

  const fileTypeOptions: Array<{ key: FileTypeFilter; label: string }> = [
    {
      key: 'all',
      label: lang === 'vi' ? 'Tất cả định dạng' : 'All formats',
    },
    { key: 'pdf', label: 'PDF' },
    { key: 'docx', label: 'Word (.docx)' },
    { key: 'bib_ris', label: 'BibTeX / RIS' },
  ];

  const currentReturnTo = `${location.pathname}${location.search}`;
  const currentReturnLabel = t('nav.history');

  return (
    <div className="space-y-6 pb-10">
      {/* Page Header Banner */}
      <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 p-5 sm:p-6 shadow-sm flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="space-y-1.5 min-w-0">
          <h1 className="font-solva-serif font-normal text-2xl sm:text-3xl tracking-tight text-slate-900 dark:text-slate-100">
            {t('history.title')}
          </h1>
          <p className="text-sm text-slate-600 dark:text-slate-400">
            {errorMessage
              ? lang === 'vi'
                ? 'Không thể tải số lượng tài liệu lúc này.'
                : 'Unable to load document count right now.'
              : t(
                  items.length === 1
                    ? 'history.documentCountOne'
                    : 'history.documentCountOther',
                  { count: items.length },
                )}
          </p>
        </div>

        <div className="flex items-center gap-2 sm:gap-2.5 flex-wrap shrink-0">
          {canBatchUpload && (
            <Button
              asChild
              variant="outline"
              size="sm"
              className="h-10 rounded-xl font-medium whitespace-nowrap"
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

      {/* Inline Error Alert with Retry (when cached items still exist) */}
      {errorMessage && items.length > 0 && (
        <Alert
          variant="destructive"
          data-testid="history-error-banner"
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
            data-testid="history-retry-btn"
            onClick={() => void refetch()}
            disabled={isFetching}
            className="h-8 rounded-xl shrink-0 bg-white dark:bg-slate-900"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${isFetching ? 'animate-spin' : ''}`} />
            <span>{t('common.retry')}</span>
          </Button>
        </Alert>
      )}

      {/* Archive List Card */}
      <Card className="p-0 overflow-hidden rounded-2xl border border-slate-200/90 dark:border-slate-800 bg-white dark:bg-slate-900 shadow-sm">
        {/* Top Toolbar */}
        <div className="px-4 sm:px-6 py-3.5 bg-slate-50/80 dark:bg-slate-900/90 border-b border-slate-200/80 dark:border-slate-800 space-y-3">
          <div
            data-testid="history-toolbar"
            className="flex flex-col xl:flex-row xl:flex-wrap xl:items-center justify-between gap-3 min-w-0"
          >
            <div className="flex items-center gap-2.5 min-w-0 flex-wrap">
              <h2 className="font-sans text-sm font-semibold text-slate-800 dark:text-slate-200">
                {lang === 'vi'
                  ? 'Các bài đã kiểm tra'
                  : 'Past Verification Reports'}
              </h2>
              <Badge
                variant="secondary"
                className="font-mono text-[11px] bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300 border border-slate-200/80 dark:border-slate-700 shrink-0"
              >
                {filteredItems.length} / {items.length}
              </Badge>
            </div>

            {/* Sort, Search & Inline Refresh Controls (bounded widths, zero overflow across 375–1440px) */}
            <div
              data-testid="history-toolbar-controls"
              className="flex flex-col sm:flex-row sm:flex-wrap items-stretch sm:items-center gap-2 w-full xl:w-auto min-w-0 max-w-full"
            >
              <EssaySortSelect
                value={sortBy}
                onChange={setSortBy}
                className="shrink-0"
              />
              <div className="flex items-center gap-2 flex-nowrap w-full sm:w-auto min-w-0 max-w-full">
                <div
                  data-testid="history-search-box"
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
                  onClick={() => void refetch()}
                  disabled={isFetching}
                  aria-label={
                    lang === 'vi' ? 'Làm mới lịch sử' : 'Refresh history'
                  }
                  title={t('common.refresh')}
                  className="h-9 w-9 shrink-0 rounded-xl bg-white dark:bg-slate-950 border-slate-200 dark:border-slate-700"
                >
                  <RefreshCw
                    className={`h-4 w-4 ${isFetching ? 'animate-spin' : ''}`}
                  />
                </Button>
              </div>
            </div>
          </div>

          {/* CIS Band & File Type Filter Chips with Live Counts */}
          {items.length > 0 && (
            <div className="flex flex-col md:flex-row md:items-center justify-between gap-2.5 pt-2 border-t border-slate-200/70 dark:border-slate-800/80">
              <div
                className="flex flex-wrap items-center gap-1.5"
                role="group"
                aria-label={
                  lang === 'vi'
                    ? 'Lọc theo mức điểm trích dẫn'
                    : 'Filter by Citation Score band'
                }
              >
                <span
                  title={cisTooltip}
                  className="text-xs font-medium text-slate-500 dark:text-slate-400 mr-0.5 whitespace-nowrap"
                >
                  {lang === 'vi' ? 'Điểm trích dẫn:' : 'Citation Score:'}
                </span>
                {cisBandOptions.map((opt) => {
                  const active = cisBand === opt.key;
                  const count = bandCounts[opt.key];
                  return (
                    <button
                      key={opt.key}
                      type="button"
                      data-testid={`history-cis-filter-${opt.key}`}
                      aria-pressed={active}
                      onClick={() => setCisBand(opt.key)}
                      className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-xs font-medium transition-colors whitespace-nowrap cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring ${
                        active
                          ? opt.activeClass
                          : 'bg-white dark:bg-slate-950 text-slate-600 dark:text-slate-300 border-slate-200 dark:border-slate-700 hover:border-slate-400 dark:hover:border-slate-600'
                      }`}
                    >
                      <span>{opt.label}</span>
                      <span
                        data-testid={`history-cis-count-${opt.key}`}
                        className="font-mono text-[11px] text-current opacity-75 tabular-nums"
                      >
                        {count}
                      </span>
                    </button>
                  );
                })}
              </div>

              <div
                className="flex flex-wrap items-center gap-1.5"
                role="group"
                aria-label={
                  lang === 'vi'
                    ? 'Lọc theo định dạng tệp'
                    : 'Filter by file format'
                }
              >
                {fileTypeOptions.map((opt) => {
                  const active = fileType === opt.key;
                  const count = typeCounts[opt.key];
                  return (
                    <button
                      key={opt.key}
                      type="button"
                      data-testid={`history-format-filter-${opt.key}`}
                      aria-pressed={active}
                      onClick={() => setFileType(opt.key)}
                      className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-xs font-medium transition-colors whitespace-nowrap cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring ${
                        active
                          ? 'bg-slate-900 text-white border-slate-900 dark:bg-slate-100 dark:text-slate-900 dark:border-slate-100'
                          : 'bg-white dark:bg-slate-950 text-slate-600 dark:text-slate-300 border-slate-200 dark:border-slate-700 hover:border-slate-400 dark:hover:border-slate-600'
                      }`}
                    >
                      <span>{opt.label}</span>
                      <span
                        data-testid={`history-format-count-${opt.key}`}
                        className="font-mono text-[11px] text-current opacity-75 tabular-nums"
                      >
                        {count}
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>
          )}
        </div>

        {/* Loading / Error Recovery / Empty / List */}
        {isLoading && items.length === 0 ? (
          <div className="p-14 flex flex-col items-center justify-center">
            <Loader2 className="h-8 w-8 text-slate-700 dark:text-slate-300 animate-spin mb-4" />
            <p className="text-sm text-slate-600 dark:text-slate-300">
              {t('dashboard.loadingDocuments')}
            </p>
          </div>
        ) : errorMessage && items.length === 0 ? (
          /* Error Recovery Card ([EDGE-08]) — NEVER renders "No documents yet" */
          <div
            data-testid="history-error-recovery"
            role="alert"
            className="p-10 sm:p-14 text-center space-y-4"
          >
            <div className="flex items-center justify-center w-14 h-14 rounded-2xl bg-rose-50 dark:bg-rose-950/60 border border-rose-200 dark:border-rose-800/80 mx-auto">
              <AlertTriangle className="h-7 w-7 text-rose-700 dark:text-rose-400" />
            </div>
            <div className="space-y-1.5 max-w-md mx-auto">
              <h3 className="font-sans text-lg font-semibold text-slate-900 dark:text-slate-100">
                {lang === 'vi'
                  ? 'Không thể tải lịch sử kiểm tra'
                  : 'Unable to load verification history'}
              </h3>
              <p className="text-sm text-slate-600 dark:text-slate-400">
                {errorMessage}
              </p>
            </div>
            <Button
              type="button"
              size="sm"
              data-testid="history-retry-btn"
              onClick={() => void refetch()}
              disabled={isFetching}
              className="h-10 px-5 rounded-xl bg-primary hover:bg-primary-hover text-primary-foreground font-semibold"
            >
              <RefreshCw
                className={`h-4 w-4 ${isFetching ? 'animate-spin' : ''}`}
              />
              <span>{t('common.retry')}</span>
            </Button>
          </div>
        ) : filteredItems.length === 0 ? (
          <div className="p-14 text-center">
            <div className="flex items-center justify-center w-16 h-16 rounded-2xl bg-slate-100 dark:bg-slate-800 border border-slate-200/80 dark:border-slate-700 mx-auto mb-4">
              <FileText className="h-8 w-8 text-slate-400 dark:text-slate-500" />
            </div>
            {hasActiveFilters ? (
              <>
                <h3 className="font-sans text-lg font-semibold text-slate-900 dark:text-slate-100 mb-1.5">
                  {t('dashboard.noDocumentsFound')}
                </h3>
                <p className="text-sm text-slate-600 dark:text-slate-400 mb-4">
                  {searchQuery
                    ? t('dashboard.noDocumentsMatch', { query: searchQuery })
                    : lang === 'vi'
                      ? 'Không có tài liệu nào khớp với bộ lọc đang chọn.'
                      : 'No documents match your active filters.'}
                </p>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={resetAllFilters}
                  className="rounded-xl"
                >
                  {lang === 'vi' ? 'Đặt lại bộ lọc' : 'Reset filters'}
                </Button>
              </>
            ) : (
              <>
                <h3 className="font-sans text-lg font-semibold text-slate-900 dark:text-slate-100 mb-1.5">
                  {t('dashboard.noDocumentsYet')}
                </h3>
                <p className="text-sm text-slate-600 dark:text-slate-400 mb-6 max-w-md mx-auto">
                  {isAdmin
                    ? t('dashboard.noDocumentsAdmin')
                    : isTeacher
                      ? t('dashboard.noDocumentsTeacher')
                      : t('dashboard.noDocumentsStudent')}
                </p>
                <Button
                  asChild
                  className="rounded-xl bg-primary hover:bg-primary-hover text-primary-foreground"
                >
                  <Link to="/upload">
                    <Upload className="h-4 w-4" />
                    {t('dashboard.uploadDocument')}
                  </Link>
                </Button>
              </>
            )}
          </div>
        ) : (
          <div className="t-skel-reveal p-4 sm:p-5 space-y-3">
            {paginatedItems.map((essay, idx) => {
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
                ? { returnTo: currentReturnTo, returnLabel: currentReturnLabel }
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
              const formatLabel = formatHistoryFormatBadge(
                essay.filename,
                essay.num_pages,
                lang,
                t('history.pages'),
              );
              const canDelete =
                isAdmin || (user != null && essay.user_id === user.id);

              return (
                <div
                  key={essay.id}
                  className="group relative p-4 sm:p-5 rounded-2xl bg-slate-50/60 dark:bg-slate-950/60 border border-slate-200/90 dark:border-slate-800 hover:bg-white dark:hover:bg-slate-900 hover:border-slate-300 dark:hover:border-slate-700 hover:shadow-sm transition-[background-color,border-color,box-shadow] duration-200 overflow-hidden"
                >
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 sm:gap-4 min-w-0">
                    <Link
                      to={targetHref}
                      state={reportLinkState}
                      data-testid="essay-item"
                      className="flex items-center gap-3 sm:gap-4 flex-1 min-w-0 w-full after:absolute after:inset-0 after:rounded-2xl after:content-[''] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring rounded-xl"
                    >
                      <FileFormatIcon filename={essay.filename} size="lg" />
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center gap-2 flex-wrap min-w-0">
                          <span className="font-mono text-[11px] font-bold px-2 py-0.5 rounded bg-slate-200/70 dark:bg-slate-800 text-slate-700 dark:text-slate-300 shrink-0">
                            #{startIndex + idx + 1}
                          </span>
                          <p
                            className="font-sans font-semibold text-sm sm:text-base text-slate-900 dark:text-slate-100 truncate min-w-0 flex-1 group-hover:underline underline-offset-4 transition-colors"
                            title={essay.filename}
                          >
                            {essay.filename}
                          </p>
                          {isQueued && (
                            <span
                              data-testid={`history-job-status-${essay.id}`}
                              className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[11px] font-medium bg-amber-50 dark:bg-amber-950/70 text-amber-800 dark:text-amber-300 border border-amber-200/80 dark:border-amber-800/80 shrink-0"
                            >
                              <span className="w-1.5 h-1.5 rounded-full bg-amber-500 animate-pulse" />
                              {lang === 'vi' ? 'Đang chờ lượt' : 'Queued'}
                            </span>
                          )}
                          {isProcessing && (
                            <span
                              data-testid={`history-job-status-${essay.id}`}
                              className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[11px] font-medium bg-sky-50 dark:bg-sky-950/70 text-sky-700 dark:text-sky-300 border border-sky-200/80 dark:border-sky-800/80 shrink-0"
                            >
                              <span className="w-1.5 h-1.5 rounded-full bg-sky-500 animate-pulse" />
                              {lang === 'vi' ? 'Đang xử lý' : 'Processing'}
                            </span>
                          )}
                          {isFailed && (
                            <span
                              data-testid={`history-job-status-${essay.id}`}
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
                              data-testid={`history-job-refund-${essay.id}`}
                              className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-medium bg-emerald-50 dark:bg-emerald-950/70 text-emerald-700 dark:text-emerald-300 border border-emerald-200/80 dark:border-emerald-800/80 shrink-0"
                            >
                              {lang === 'vi' ? 'Hoàn lượt' : 'Credit Refunded'}
                            </span>
                          )}
                        </div>
                        <div className="flex flex-wrap items-center gap-2 sm:gap-2.5 text-xs text-slate-500 dark:text-slate-400 mt-1.5">
                          <span className="inline-flex items-center px-2 py-0.5 rounded-md bg-white dark:bg-slate-900 border border-slate-200/80 dark:border-slate-800 text-slate-700 dark:text-slate-300 font-medium">
                            {formatLabel}
                          </span>
                          <span
                            data-testid={`history-essay-cis-${essay.id}`}
                            title={cisTooltip}
                            className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-md font-mono tabular-nums font-semibold ${cisTone}`}
                          >
                            {isZeroCitations
                              ? cisDisplay
                              : `${lang === 'vi' ? 'Điểm trích dẫn:' : 'Citation Score:'} ${cisDisplay}`}
                          </span>
                          <span
                            data-testid={`history-date-${essay.id}`}
                            title={formatLocalizedDateTime(essay.uploaded_at, lang)}
                            className="inline-flex items-center gap-1 font-mono"
                          >
                            <Clock className="h-3.5 w-3.5 text-slate-400" />
                            {formatLocalizedDate(essay.uploaded_at, lang)}
                          </span>
                          {(isTeacher || isAdmin) && essay.owner_username && (
                            <span
                              data-testid={`history-owner-badge-${essay.id}`}
                              className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 border border-slate-200/80 dark:border-slate-700 font-medium"
                            >
                              <UserIcon className="h-3 w-3" aria-hidden="true" />
                              <span>{essay.owner_username}</span>
                            </span>
                          )}
                          {(isTeacher || isAdmin) && essay.class_name && (
                            <span
                              data-testid={`history-class-badge-${essay.id}`}
                              className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-sky-50 dark:bg-sky-950/60 text-sky-700 dark:text-sky-300 border border-sky-200/80 dark:border-sky-800/70 font-medium"
                            >
                              <FolderOpen className="h-3 w-3" aria-hidden="true" />
                              <span>{essay.class_name}</span>
                            </span>
                          )}
                        </div>
                      </div>
                    </Link>

                    {/* Action Controls: open indicator separated cleanly from Trash delete button */}
                    <div className="flex items-center justify-between sm:justify-end gap-3 shrink-0 pt-2.5 sm:pt-0 border-t sm:border-t-0 border-slate-200/60 dark:border-slate-800/60">
                      <span className="pointer-events-none flex-1 sm:flex-initial inline-flex items-center justify-center gap-1.5 px-3.5 py-2 text-xs font-semibold whitespace-nowrap shrink-0 border border-slate-200/80 dark:border-slate-700 bg-slate-100/80 dark:bg-slate-800 rounded-xl text-slate-800 dark:text-slate-200 group-hover:bg-primary group-hover:text-primary-foreground group-hover:border-primary transition-colors">
                        <span>
                          {isInProgress
                            ? lang === 'vi'
                              ? 'Xem tiến trình'
                              : 'Live Progress'
                            : isFailed
                              ? lang === 'vi'
                                ? 'Chi tiết lỗi'
                                : 'View Error'
                              : t('dashboard.viewReport')}
                        </span>
                        <ChevronRight className="h-3.5 w-3.5 shrink-0 group-hover:translate-x-0.5 transition-transform" />
                      </span>

                      {canDelete && (
                        <div className="pl-2.5 border-l border-slate-200/80 dark:border-slate-800 shrink-0">
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              setConfirmDeleteId(essay.id);
                            }}
                            disabled={deletingId === essay.id}
                            className="relative z-10 inline-flex items-center justify-center p-2.5 min-h-10 min-w-10 rounded-xl text-slate-400 hover:text-red-600 dark:hover:text-red-400 hover:bg-red-50 dark:hover:bg-red-950/50 transition-colors disabled:opacity-50 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring"
                            title={t('common.delete')}
                            aria-label={`${t('common.delete')} ${essay.filename}`}
                          >
                            {deletingId === essay.id ? (
                              <Loader2 className="h-4 w-4 animate-spin" />
                            ) : (
                              <Trash2 className="h-4 w-4" />
                            )}
                          </button>
                        </div>
                      )}
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        )}

        {/* Stats & Pagination Footer */}
        {items.length > 0 && (
          <div className="px-4 sm:px-5 py-3 bg-slate-50/70 dark:bg-slate-900/70 border-t border-slate-200/80 dark:border-slate-800 flex flex-col sm:flex-row items-center justify-between gap-2.5 text-xs text-slate-500 dark:text-slate-400">
            <p data-testid="history-range-summary">
              {filteredItems.length === 0
                ? lang === 'vi'
                  ? `Hiển thị 0 trong ${items.length} tài liệu`
                  : `Showing 0 of ${items.length} documents`
                : lang === 'vi'
                  ? `Hiển thị ${rangeStart}–${rangeEnd} trong ${filteredItems.length} tài liệu${
                      filteredItems.length !== items.length
                        ? ` (tổng ${items.length})`
                        : ''
                    }`
                  : `Showing ${rangeStart}–${rangeEnd} of ${filteredItems.length} ${
                      filteredItems.length === 1 ? 'document' : 'documents'
                    }${
                      filteredItems.length !== items.length
                        ? ` (${items.length} total)`
                        : ''
                    }`}
            </p>

            {totalPages > 1 && (
              <div
                data-testid="history-pagination"
                className="flex items-center gap-2"
              >
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  data-testid="history-prev-page"
                  disabled={safePage <= 1}
                  onClick={() => goToPage(Math.max(1, safePage - 1))}
                  className="h-8 px-2.5 rounded-lg text-xs"
                >
                  <ChevronLeft className="h-3.5 w-3.5" />
                  <span>{lang === 'vi' ? 'Trước' : 'Prev'}</span>
                </Button>
                <span className="font-mono text-xs text-slate-700 dark:text-slate-300 px-1.5">
                  {lang === 'vi'
                    ? `Trang ${safePage} / ${totalPages}`
                    : `Page ${safePage} / ${totalPages}`}
                </span>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  data-testid="history-next-page"
                  disabled={safePage >= totalPages}
                  onClick={() => goToPage(Math.min(totalPages, safePage + 1))}
                  className="h-8 px-2.5 rounded-lg text-xs"
                >
                  <span>{lang === 'vi' ? 'Sau' : 'Next'}</span>
                  <ChevronRight className="h-3.5 w-3.5" />
                </Button>
              </div>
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
