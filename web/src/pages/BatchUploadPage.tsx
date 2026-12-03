import { useCallback, useState, useRef, useEffect, useMemo } from 'react';
import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import type { TFunction } from 'i18next';
import {
  Upload,
  Loader2,
  CheckCircle2,
  AlertCircle,
  Clock,
  RefreshCw,
  ExternalLink,
  Trash2,
  GraduationCap,
  ArrowRight,
  ShieldCheck,
  Sparkles,
  Lock,
  Plus,
  Layers,
  Check,
  AlertTriangle,
  X,
} from 'lucide-react';
import { api } from '../api/client';
import { useRole } from '@/hooks/useRole';
import type { Class } from '@/api/client';
import {
  BATCH_CONCURRENCY,
  batchTiming,
  useVerificationProgress,
  type BatchFileItem,
  type BatchFileStatus,
} from '@/contexts/VerificationProgressContext';
import { FileFormatIcon } from '@/components/FileFormatIcon';
import { DecisionSupportBanner } from '@/components/DecisionSupportBanner';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Progress } from '@/components/ui/progress';
import { Select } from '@/components/ui/select';
import { Label } from '@/components/ui/label';
import { UpgradeModal } from '@/components/UpgradeModal';
import { useToast } from '@/contexts/ToastContext';
import { getQuotaView, isUnlimitedValue } from '@/lib/quotaDisplay';
import {
  formatCisScore,
  formatUserError,
  getCisBand,
  resolveAcademicLang,
} from '@/lib/academicTaxonomy';
import { normalizeVietnameseSearch } from '@/lib/reportSelectors';
import {
  NumberPopIn,
  MatrixDotLoader,
  SuccessCheck,
  AvatarGroupHover,
} from '@/components/ui/transitions';

export { BATCH_CONCURRENCY, batchTiming };

/* ============================================================
   CITRA — Batch Upload Page
   Upload multiple PDF, DOCX, BibTeX, or RIS files for batch
   citation verification with persistent background queue.
   ============================================================ */

const ACCEPTED_EXTENSIONS = ['.pdf', '.docx', '.bib', '.ris'];

function isReloadDetachedItem(
  item: BatchFileItem,
  reloadInterruptedMsg: string,
): boolean {
  if (item.status !== 'failed' || item.essayId != null || Boolean(item.file)) {
    return false;
  }
  const err = String(item.error ?? '').trim();
  if (!err) return false;
  return (
    err === reloadInterruptedMsg ||
    /reload|tải lại trang|re-select|chọn lại/i.test(err)
  );
}

function formatBatchItemError(
  rawError: string | null | undefined,
  lang: 'vi' | 'en',
): string {
  const clean = String(rawError ?? '').trim();
  if (/processing\s+timeout/i.test(clean)) {
    return lang === 'vi'
      ? 'Quá thời gian xử lý. Vui lòng thử kiểm tra lại.'
      : 'Verification took too long and timed out. Please try again.';
  }
  if (/unable\s+to\s+fetch\s+processing\s+status|failed\s+to\s+retrieve\s+status/i.test(clean)) {
    return lang === 'vi'
      ? 'Không thể cập nhật tiến trình do gián đoạn kết nối. Vui lòng thử lại.'
      : 'Lost connection while checking progress. Please try again.';
  }
  if (/retry\s+failed|upload\s+failed/i.test(clean)) {
    return lang === 'vi'
      ? 'Không thể tải tệp lên. Vui lòng kiểm tra kết nối và thử lại.'
      : 'Could not upload this file. Please check your connection and try again.';
  }
  return formatUserError(clean, lang);
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(2)} MB`;
}

function getStatusIcon(status: BatchFileStatus, isReloadDetached: boolean) {
  if (isReloadDetached) {
    return <Clock className="h-4 w-4 text-amber-600 dark:text-amber-400" />;
  }
  switch (status) {
    case 'pending':
      return <Clock className="h-4 w-4 text-slate-400" />;
    case 'queued':
      return <Clock className="h-4 w-4 text-amber-500 animate-pulse" />;
    case 'uploading':
    case 'processing':
      return <MatrixDotLoader variant="scan" className="text-slate-700 dark:text-slate-300" />;
    case 'completed':
      return <SuccessCheck size={16} className="text-emerald-700 dark:text-emerald-400" />;
    case 'failed':
      return <AlertCircle className="h-4 w-4 text-rose-600 dark:text-rose-400" />;
  }
}

function getStatusVariant(
  status: BatchFileStatus,
  isReloadDetached: boolean,
): 'muted' | 'secondary' | 'default' | 'verified' | 'destructive' {
  if (isReloadDetached) return 'secondary';
  switch (status) {
    case 'pending':
      return 'muted';
    case 'queued':
      return 'secondary';
    case 'uploading':
    case 'processing':
      return 'default';
    case 'completed':
      return 'verified';
    case 'failed':
      return 'destructive';
  }
}

function getStatusText(
  status: BatchFileStatus,
  progress: number,
  t: TFunction,
  lang: 'en' | 'vi',
  queuePosition?: number | null,
  isReloadDetached?: boolean,
): string {
  if (isReloadDetached) {
    return lang === 'vi' ? 'Cần chọn lại tệp' : 'Needs re-selection';
  }
  switch (status) {
    case 'pending':
      return t('batchUpload.pending');
    case 'queued':
      return queuePosition != null
        ? lang === 'vi'
          ? `Đang xếp hàng (#${queuePosition})`
          : `Queued (#${queuePosition})`
        : lang === 'vi'
          ? 'Đang xếp hàng'
          : 'Queued';
    case 'uploading':
      return t('batchUpload.uploading');
    case 'processing':
      return progress > 0
        ? `${t('batchUpload.processing')} ${progress}%`
        : `${t('batchUpload.processing')}...`;
    case 'completed':
      return t('batchUpload.complete');
    case 'failed':
      return t('batchUpload.failed');
  }
}

export function BatchUploadPage() {
  const { t, i18n } = useTranslation();
  const toast = useToast();
  const { isTeacher, isAdmin, planTier, quota, canBatchUpload } = useRole();
  const {
    batchFiles: files,
    batchQueueState: queueState,
    batchStats: stats,
    isBatchActive,
    batchTargetClassId: targetClassId,
    setBatchTargetClassId: setTargetClassId,
    addBatchFiles,
    removeBatchFile,
    clearBatchFiles,
    retryBatchFile,
    retryFailedBatchFiles,
    startBatchQueue,
    registerBatchPageMount,
  } = useVerificationProgress();

  const [quotaProblems, setQuotaProblems] = useState<string[]>([]);
  const [duplicateNames, setDuplicateNames] = useState<string[]>([]);
  const [upgradeOpen, setUpgradeOpen] = useState(false);
  const [classes, setClasses] = useState<Class[]>([]);
  const [dragActive, setDragActive] = useState(false);

  const fileInputRef = useRef<HTMLInputElement>(null);
  const dragDepthRef = useRef(0);

  const lang = resolveAcademicLang(i18n.resolvedLanguage || i18n.language);
  const reloadInterruptedMsg = t('batchUpload.reloadInterrupted');
  const quotaView = getQuotaView(quota, lang, { isAdmin });
  const isBatchLimitUnlimited =
    isAdmin || isUnlimitedValue(quota.max_batch_files);
  const isSizeUnlimited = isAdmin || isUnlimitedValue(quota.max_file_size_mb);
  const batchLimitText = isBatchLimitUnlimited
    ? lang === 'vi'
      ? 'Không giới hạn số tệp mỗi lần'
      : 'Unlimited files per batch'
    : lang === 'vi'
      ? `Tối đa ${quota.max_batch_files} tệp mỗi lần`
      : `Up to ${quota.max_batch_files} ${quota.max_batch_files === 1 ? 'file' : 'files'} per batch`;
  const fileSizeQuotaLabel = isSizeUnlimited
    ? lang === 'vi'
      ? 'Không giới hạn dung lượng tệp'
      : 'Unlimited file size'
    : lang === 'vi'
      ? `Tối đa ${quotaView.fileSize}/tệp`
      : `Up to ${quotaView.fileSize}/file`;

  useEffect(() => registerBatchPageMount(), [registerBatchPageMount]);

  useEffect(() => {
    if (canBatchUpload && (isTeacher || isAdmin)) {
      api
        .listMyClasses()
        .then(setClasses)
        .catch(() => setClasses([]));
    }
  }, [canBatchUpload, isTeacher, isAdmin]);

  // Separate reload-detached unuploaded pending items from real failures ([BATCH-05])
  const reloadDetachedFiles = useMemo(
    () => files.filter((f) => isReloadDetachedItem(f, reloadInterruptedMsg)),
    [files, reloadInterruptedMsg],
  );
  const realFailedFiles = useMemo(
    () =>
      files.filter(
        (f) => f.status === 'failed' && !isReloadDetachedItem(f, reloadInterruptedMsg),
      ),
    [files, reloadInterruptedMsg],
  );
  const effectiveFailedCount = realFailedFiles.length;
  const retryableFailedCount = useMemo(
    () =>
      realFailedFiles.filter((f) => Boolean(f.file || f.essayId != null)).length,
    [realFailedFiles],
  );

  /**
   * Client-side plan pre-check (mirrors backend quota) so users get an
   * UpgradeModal instead of a batch of 403/413 failures.
   */
  const checkBatchAgainstQuota = (pending: BatchFileItem[]): string[] => {
    if (isAdmin) {
      return [];
    }
    const plan = planTier.toUpperCase();
    const problems: string[] = [];
    if (!canBatchUpload) {
      problems.push(t('batchUpload.noBatchAccess', { plan }));
      return problems;
    }
    if (
      !isUnlimitedValue(quota.max_batch_files) &&
      pending.length > quota.max_batch_files
    ) {
      problems.push(
        t('batchUpload.tooManyFiles', {
          plan,
          max: quota.max_batch_files,
          count: pending.length,
        }),
      );
    }
    if (
      !isUnlimitedValue(quota.monthly_uploads_limit) &&
      pending.length > quota.monthly_uploads_remaining
    ) {
      problems.push(
        t('batchUpload.notEnoughUploads', {
          plan,
          remaining: Math.max(0, quota.monthly_uploads_remaining),
          count: pending.length,
        }),
      );
    }
    if (!isUnlimitedValue(quota.max_file_size_mb)) {
      const maxBytes = quota.max_file_size_mb * 1024 * 1024;
      for (const item of pending) {
        if (item.fileSize > maxBytes) {
          problems.push(
            t('batchUpload.fileTooLarge', {
              name: item.fileName,
              size: formatBytes(item.fileSize),
              plan,
              max: quota.max_file_size_mb,
            }),
          );
        }
      }
    }
    return problems;
  };

  // Drag-depth counter eliminates child-element dragleave flicker
  const handleDrag = useCallback((e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    if (e.type === 'dragenter') {
      dragDepthRef.current += 1;
      setDragActive(true);
    } else if (e.type === 'dragover') {
      setDragActive(true);
    } else if (e.type === 'dragleave') {
      dragDepthRef.current = Math.max(0, dragDepthRef.current - 1);
      if (dragDepthRef.current === 0) {
        setDragActive(false);
      }
    }
  }, []);

  // [BATCH-04]: Detect & warn on duplicate filenames in queue; clear stale quota problems ([BATCH-03])
  const addFiles = useCallback(
    (newFiles: File[]) => {
      if (newFiles.length === 0) return;
      setQuotaProblems([]);

      const existingKeys = new Set(
        files
          .filter((f) => !isReloadDetachedItem(f, reloadInterruptedMsg))
          .map((f) => normalizeVietnameseSearch(f.fileName)),
      );
      const batchSeenKeys = new Set<string>();
      const uniqueFiles: File[] = [];
      const dupes: string[] = [];

      // If a user re-selects a reload-detached file by the same name, replace that detached entry cleanly
      const detachedByKey = new Map<string, string>();
      for (const f of reloadDetachedFiles) {
        detachedByKey.set(normalizeVietnameseSearch(f.fileName), f.id);
      }

      for (const file of newFiles) {
        const key = normalizeVietnameseSearch(file.name);
        if (existingKeys.has(key) || batchSeenKeys.has(key)) {
          dupes.push(file.name);
          continue;
        }
        const detachedId = detachedByKey.get(key);
        if (detachedId) {
          removeBatchFile(detachedId);
          detachedByKey.delete(key);
        }
        batchSeenKeys.add(key);
        uniqueFiles.push(file);
      }

      if (dupes.length > 0) {
        setDuplicateNames(dupes);
        toast.warning(
          lang === 'vi'
            ? `Bỏ qua tệp trùng tên đã có trong hàng đợi: ${dupes.join(', ')}`
            : `Skipped duplicate file(s) already in queue: ${dupes.join(', ')}`,
        );
      } else {
        setDuplicateNames([]);
      }

      if (uniqueFiles.length > 0) {
        addBatchFiles(uniqueFiles);
      }
    },
    [
      addBatchFiles,
      files,
      lang,
      reloadDetachedFiles,
      reloadInterruptedMsg,
      removeBatchFile,
      toast,
    ],
  );

  const handleDrop = useCallback(
    (e: React.DragEvent) => {
      e.preventDefault();
      e.stopPropagation();
      dragDepthRef.current = 0;
      setDragActive(false);

      const rawFiles = Array.from(e.dataTransfer.files);
      const droppedFiles = rawFiles.filter((file) => {
        if (file.size <= 0) return false;
        const dotIdx = file.name.lastIndexOf('.');
        const ext =
          dotIdx >= 0 ? file.name.substring(dotIdx).toLowerCase() : '';
        return ACCEPTED_EXTENSIONS.includes(ext);
      });
      if (droppedFiles.length < rawFiles.length) {
        toast.error(t('upload.onlyPdfSupported'));
      }

      addFiles(droppedFiles);
    },
    [addFiles, t, toast],
  );

  const handleFileInput = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files) {
      const rawFiles = Array.from(e.target.files);
      const selectedFiles = rawFiles.filter((file) => {
        if (file.size <= 0) return false;
        const dotIdx = file.name.lastIndexOf('.');
        const ext =
          dotIdx >= 0 ? file.name.substring(dotIdx).toLowerCase() : '';
        return ACCEPTED_EXTENSIONS.includes(ext);
      });
      if (selectedFiles.length < rawFiles.length) {
        toast.error(t('upload.onlyPdfSupported'));
      }
      addFiles(selectedFiles);
      e.target.value = '';
    }
  };

  const handleDropzoneKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      fileInputRef.current?.click();
    }
  };

  const removeFile = (id: string) => {
    setQuotaProblems([]);
    removeBatchFile(id);
  };

  // [BATCH-03]: Always clear stale quota & duplicate warnings on Clear All
  const clearAll = () => {
    setQuotaProblems([]);
    setDuplicateNames([]);
    clearBatchFiles();
  };

  const dismissReloadDetached = () => {
    for (const item of reloadDetachedFiles) {
      removeBatchFile(item.id);
    }
  };

  const retryFile = (id: string) => {
    setQuotaProblems([]);
    retryBatchFile(id);
  };

  const handleRetryAllFailed = () => {
    setQuotaProblems([]);
    retryFailedBatchFiles();
  };

  const handleStartVerification = () => {
    if (files.length === 0 || queueState.isProcessing) return;
    const problems = checkBatchAgainstQuota(
      files.filter((f) => f.status === 'pending'),
    );
    setQuotaProblems(problems);
    if (problems.length > 0) {
      setUpgradeOpen(true);
      return;
    }
    void startBatchQueue();
  };

  // [BATCH-01]: Basic users see an encouraging PRO Feature Preview + Upgrade CTA instead of redirect
  if (!canBatchUpload) {
    return (
      <div className="citra-cq-page-wide w-full max-w-5xl mx-auto space-y-6 pb-10 transition-[max-width] duration-300">
        {/* Page Header Banner */}
        <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 p-5 sm:p-6 shadow-sm flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div className="space-y-1.5 min-w-0">
            <div className="flex items-center gap-2 flex-wrap">
              <h1 className="font-solva-serif text-2xl sm:text-3xl font-light tracking-tight text-slate-900 dark:text-white">
                {t('batchUpload.title')}
              </h1>
              <Badge className="bg-primary text-primary-foreground font-mono text-[10px] uppercase">
                PRO
              </Badge>
            </div>
            <p className="text-sm text-slate-600 dark:text-slate-400">
              {lang === 'vi'
                ? 'Kiểm chứng đồng thời nhiều luận văn, bài báo và tệp danh mục tham khảo trong một hàng đợi duy nhất.'
                : 'Verify multiple manuscripts, papers, and bibliography files together in one persistent queue.'}
            </p>
          </div>

          <Button
            asChild
            variant="outline"
            size="sm"
            className="h-10 rounded-xl font-medium shrink-0 whitespace-nowrap"
          >
            <Link to="/upload">
              <Upload className="h-4 w-4 text-slate-700 dark:text-slate-300" />
              <span>{t('nav.newCheck')}</span>
            </Link>
          </Button>
        </div>

        {/* PRO Feature Preview Card */}
        <Card
          data-testid="batch-pro-preview-card"
          className="p-0 overflow-hidden rounded-2xl border border-slate-200/90 dark:border-slate-800 bg-white dark:bg-slate-900 shadow-sm"
        >
          <div className="p-6 sm:p-8 grid grid-cols-1 lg:grid-cols-12 gap-6 items-center">
            <div className="lg:col-span-7 space-y-4">
              <div className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-mono font-semibold bg-amber-50 dark:bg-amber-950/60 text-amber-800 dark:text-amber-300 border border-amber-200/80 dark:border-amber-800/70">
                <Sparkles className="h-3.5 w-3.5" />
                <span>
                  {lang === 'vi'
                    ? 'TÍNH NĂNG CITRA PRO & ULTRA'
                    : 'CITRA PRO & ULTRA FEATURE'}
                </span>
              </div>

              <h2 className="font-solva-serif text-2xl sm:text-3xl font-light text-slate-900 dark:text-white leading-snug">
                {lang === 'vi'
                  ? 'Kiểm tra tới 10–50 tài liệu cùng lúc với bảng điểm CIS trực tiếp'
                  : 'Verify 10–50 documents at once with live Citation Scores'}
              </h2>

              <p className="text-sm text-slate-600 dark:text-slate-400 leading-relaxed">
                {lang === 'vi'
                  ? 'Gói Basic hiện tại hỗ trợ kiểm tra từng tài liệu một. Nâng cấp lên CITRA Pro để tải lên đồng thời 10 tệp (hoặc 50 tệp trên Ultra), theo dõi tiến trình SSE chạy nền và mở từng báo cáo trong tab mới.'
                  : 'Your Basic plan includes single-document checks. Upgrade to CITRA Pro to upload up to 10 files at once (or 50 on Ultra), track live background progress, and inspect color-coded CIS scores side by side.'}
              </p>

              <ul className="space-y-2.5 text-sm text-slate-700 dark:text-slate-300 pt-1">
                {(lang === 'vi'
                  ? [
                      'Tải đồng thời 10 tệp (.pdf, .docx, .bib, .ris) trên Pro · 50 tệp trên Ultra',
                      'Theo dõi tiến trình trực tiếp từng bước & tự động hoàn lượt nếu gặp sự cố',
                      'Hiển thị điểm CIS và số trích dẫn cần rà soát ngay trên bảng kết quả',
                      'Mở từng báo cáo trong tab mới mà không mất vị trí hàng đợi',
                    ]
                  : [
                      'Upload 10 files simultaneously (.pdf, .docx, .bib, .ris) on Pro · 50 on Ultra',
                      'Live step-by-step progress in the background with automatic credit refund on errors',
                      'Color-coded Citation Score (CIS) and flagged citation counts directly in the results table',
                      'Open individual reports in a new tab without losing your batch queue',
                    ]
                ).map((item) => (
                  <li key={item} className="flex items-start gap-2.5">
                    <span className="mt-0.5 w-5 h-5 rounded-full bg-emerald-50 dark:bg-emerald-950/60 border border-emerald-200 dark:border-emerald-800 flex items-center justify-center shrink-0">
                      <Check className="h-3 w-3 text-emerald-700 dark:text-emerald-400" />
                    </span>
                    <span>{item}</span>
                  </li>
                ))}
              </ul>

              <div className="flex flex-wrap items-center gap-3 pt-2">
                <Button
                  type="button"
                  size="lg"
                  data-testid="batch-preview-upgrade-btn"
                  onClick={() => setUpgradeOpen(true)}
                  className="h-11 px-6 rounded-xl bg-primary hover:bg-primary-hover text-primary-foreground font-semibold shadow-sm"
                >
                  <Sparkles className="h-4 w-4" />
                  <span>
                    {lang === 'vi' ? 'Nâng cấp lên CITRA Pro' : 'Upgrade to CITRA Pro'}
                  </span>
                </Button>
                <Button
                  asChild
                  variant="outline"
                  size="lg"
                  className="h-11 px-5 rounded-xl font-medium"
                >
                  <Link to="/upload">
                    <Upload className="h-4 w-4" />
                    <span>
                      {lang === 'vi'
                        ? 'Kiểm tra từng tài liệu'
                        : 'Check Single Document'}
                    </span>
                  </Link>
                </Button>
              </div>
            </div>

            {/* Clean Illustrative Batch Queue Preview */}
            <div className="lg:col-span-5 rounded-2xl border border-slate-200/80 dark:border-slate-800 bg-slate-50/80 dark:bg-slate-950/60 p-4 space-y-3">
              <div className="flex items-center justify-between text-xs">
                <span className="font-sans font-semibold text-slate-700 dark:text-slate-200 inline-flex items-center gap-1.5">
                  <Layers className="h-3.5 w-3.5" />
                  {lang === 'vi' ? 'Xem trước bảng kết quả' : 'Batch Results Preview'}
                </span>
                <span className="font-mono text-[11px] text-slate-500 dark:text-slate-400">
                  3 / 3
                </span>
              </div>
              {[
                {
                  name: 'Literature_Review_Ch2.pdf',
                  cis: '94.2 / 100',
                  cisCls:
                    'bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-950/60 dark:text-emerald-300 dark:border-emerald-800',
                  flag: lang === 'vi' ? '0 lỗi' : '0 flagged',
                },
                {
                  name: 'Methodology_Draft_v3.docx',
                  cis: '78.5 / 100',
                  cisCls:
                    'bg-sky-50 text-sky-700 border-sky-200 dark:bg-sky-950/60 dark:text-sky-300 dark:border-sky-800',
                  flag: lang === 'vi' ? '3 cần rà soát' : '3 flagged',
                },
                {
                  name: 'Zotero_Export_2026.bib',
                  cis: '91.0 / 100',
                  cisCls:
                    'bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-950/60 dark:text-emerald-300 dark:border-emerald-800',
                  flag: lang === 'vi' ? '1 cần rà soát' : '1 flagged',
                },
              ].map((row) => (
                <div
                  key={row.name}
                  className="p-3 rounded-xl bg-white dark:bg-slate-900 border border-slate-200/80 dark:border-slate-800 flex items-center justify-between gap-2.5"
                >
                  <div className="min-w-0">
                    <p className="text-xs font-medium text-slate-900 dark:text-slate-100 truncate">
                      {row.name}
                    </p>
                    <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">
                      {row.flag}
                    </p>
                  </div>
                  <span
                    className={`px-2 py-0.5 rounded-md border text-[11px] font-mono font-semibold shrink-0 ${row.cisCls}`}
                  >
                    {row.cis}
                  </span>
                </div>
              ))}
            </div>
          </div>
        </Card>

        <UpgradeModal
          open={upgradeOpen}
          onOpenChange={setUpgradeOpen}
          featureName={t('batchUpload.upgradeFeature')}
          reasonTitle={
            lang === 'vi'
              ? 'Mở khóa Kiểm tra hàng loạt (CITRA Pro)'
              : 'Unlock Batch Verification (CITRA Pro)'
          }
          reasonDescription={
            lang === 'vi'
              ? 'Nâng cấp lên CITRA Pro để tải lên và kiểm chứng tối đa 10 tài liệu cùng lúc (50 tài liệu trên Ultra).'
              : 'Upgrade to CITRA Pro to upload and verify up to 10 documents simultaneously (50 on Ultra).'
          }
        />
      </div>
    );
  }

  const pendingCount = stats.pending;
  const isAllCompleted =
    !isBatchActive &&
    files.length > 0 &&
    stats.pending === 0 &&
    stats.processing === 0 &&
    stats.completed > 0 &&
    effectiveFailedCount === 0 &&
    reloadDetachedFiles.length === 0;
  const hasMixedOutcome =
    !isBatchActive &&
    stats.pending === 0 &&
    stats.processing === 0 &&
    stats.completed > 0 &&
    effectiveFailedCount > 0;
  const hasAllFailedOutcome =
    !isBatchActive &&
    files.length > 0 &&
    stats.pending === 0 &&
    stats.processing === 0 &&
    stats.completed === 0 &&
    effectiveFailedCount > 0;
  const showFooterRetryButton =
    !queueState.isProcessing &&
    retryableFailedCount > 0 &&
    !hasMixedOutcome &&
    !hasAllFailedOutcome;

  const queueMetrics = [
    {
      idx: '01',
      label: t('batchUpload.pending'),
      value: stats.pending,
      tone: 'text-slate-700 dark:text-slate-200',
    },
    {
      idx: '02',
      label: t('batchUpload.processing'),
      value: stats.processing,
      tone: 'text-sky-700 dark:text-sky-300',
    },
    {
      idx: '03',
      label: t('batchUpload.completed'),
      value: stats.completed,
      tone: 'text-emerald-700 dark:text-emerald-400',
    },
    {
      idx: '04',
      label: t('batchUpload.failed'),
      value: effectiveFailedCount,
      tone: 'text-rose-700 dark:text-rose-400',
    },
  ];

  const fileCountLabel =
    lang === 'vi'
      ? `${files.length} tệp`
      : `${files.length} ${files.length === 1 ? 'file' : 'files'}`;

  const batchPrivacyNoticeBody =
    lang === 'vi'
      ? `Khi tải nhiều bài của sinh viên hoặc đồng tác giả (${isBatchLimitUnlimited ? 'không giới hạn số tệp' : `tối đa ${quota.max_batch_files} tệp mỗi lần`}), vui lòng đảm bảo đã có sự cho phép của tác giả. CITRA chỉ gửi thông tin tài liệu tham khảo để đối chiếu qua các thư viện học thuật uy tín và bảo mật nội dung bài viết.`
      : `When uploading multiple student or co-author papers (${isBatchLimitUnlimited ? 'unlimited files per batch' : `up to ${quota.max_batch_files} ${quota.max_batch_files === 1 ? 'file' : 'files'} per batch`}), please confirm you have author permission. CITRA only checks reference details across trusted scholarly libraries and keeps manuscripts private.`;

  const isQueuePopulated = files.length > 0;

  const renderDropzone = (compact: boolean) => (
    <div
      role="button"
      tabIndex={0}
      data-testid="batch-dropzone"
      data-compact={compact ? 'true' : 'false'}
      aria-label={
        lang === 'vi'
          ? 'Chọn hoặc kéo thả nhiều tệp PDF, Word (.docx), BibTeX (.bib) hoặc RIS (.ris)'
          : 'Select or drop multiple PDF, Word (.docx), BibTeX (.bib), or RIS (.ris) files'
      }
      onDragEnter={handleDrag}
      onDragLeave={handleDrag}
      onDragOver={handleDrag}
      onDrop={handleDrop}
      onClick={() => fileInputRef.current?.click()}
      onKeyDown={handleDropzoneKeyDown}
      className={`
        relative border-2 border-dashed rounded-2xl transition-[background-color,border-color,transform] duration-200 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background
        ${compact ? 'px-4 py-3.5 flex flex-col sm:flex-row items-center justify-between gap-3 text-left' : 'p-6 sm:p-10 text-center'}
        ${
          dragActive
            ? 'border-primary bg-slate-100/80 dark:bg-slate-800/60 scale-[1.005]'
            : 'border-slate-300 dark:border-slate-700 bg-slate-50/60 dark:bg-slate-950/50 hover:border-slate-500 dark:hover:border-slate-500 hover:bg-slate-100/50 dark:hover:bg-slate-900'
        }
      `}
    >
      <input
        ref={fileInputRef}
        type="file"
        accept=".pdf,.docx,.bib,.ris"
        multiple
        aria-label={
          lang === 'vi'
            ? 'Chọn nhiều tệp tài liệu để kiểm chứng hàng loạt'
            : 'Choose multiple files for batch verification'
        }
        onChange={handleFileInput}
        className="hidden"
      />

      {compact ? (
        <>
          <div className="flex items-center gap-3 min-w-0">
            <div className="w-9 h-9 rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 flex items-center justify-center shrink-0 shadow-sm">
              <Plus className="h-4 w-4 text-slate-800 dark:text-slate-200" />
            </div>
            <div className="min-w-0">
              <p className="text-sm font-semibold text-slate-900 dark:text-white">
                {lang === 'vi' ? '+ Thêm tệp khác' : '+ Add more files'}
              </p>
              <p className="text-xs text-slate-500 dark:text-slate-400 truncate">
                {lang === 'vi'
                  ? `Kéo thả hoặc nhấn để thêm PDF, Word (.docx), BibTeX (.bib), RIS (.ris) · ${batchLimitText}`
                  : `Drop or browse PDF, Word (.docx), BibTeX (.bib), RIS (.ris) · ${batchLimitText}`}
              </p>
            </div>
          </div>
          <span className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 text-xs font-semibold text-slate-800 dark:text-slate-200 shrink-0 whitespace-nowrap">
            <Upload className="h-3.5 w-3.5" />
            <span>{lang === 'vi' ? 'Chọn tệp' : 'Browse'}</span>
          </span>
        </>
      ) : (
        <>
          <AvatarGroupHover className="flex items-center justify-center gap-2.5 mb-3.5">
            <FileFormatIcon format="pdf" size="md" />
            <FileFormatIcon format="docx" size="md" />
            <div className="w-14 h-14 rounded-2xl bg-slate-100 dark:bg-slate-800 border border-slate-200/80 dark:border-slate-700 flex items-center justify-center shadow-sm">
              <Upload className="h-7 w-7 text-slate-800 dark:text-slate-200" />
            </div>
            <FileFormatIcon format="bib" size="md" />
            <FileFormatIcon format="ris" size="md" />
          </AvatarGroupHover>
          <p className="font-sans text-lg font-semibold text-slate-900 dark:text-white mb-1">
            {lang === 'vi'
              ? 'Kéo và thả tệp PDF, Word (.docx), BibTeX (.bib) hoặc RIS (.ris) vào đây'
              : 'Drop PDF, Word (.docx), BibTeX (.bib), or RIS (.ris) files here'}
          </p>
          <p className="text-xs text-slate-500 dark:text-slate-400 mb-3">
            {t('batchUpload.orClickBrowse')} · {batchLimitText}
          </p>
        </>
      )}
    </div>
  );

  return (
    <div className="citra-cq-page-wide w-full max-w-5xl mx-auto space-y-6 pb-10 transition-[max-width] duration-300">
      {/* Page Header Banner */}
      <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 p-5 sm:p-6 shadow-sm flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="space-y-1.5 min-w-0">
          <h1 className="font-solva-serif text-2xl sm:text-3xl font-light tracking-tight text-slate-900 dark:text-white">
            {t('batchUpload.title')}
          </h1>
          <p className="text-sm text-slate-600 dark:text-slate-400">
            {lang === 'vi'
              ? 'Tải lên nhiều tệp PDF, Word (.docx), BibTeX (.bib) hoặc RIS (.ris) để kiểm chứng trích dẫn cùng lúc.'
              : 'Upload multiple PDF, Word (.docx), BibTeX (.bib), or RIS (.ris) files to verify citations in one batch.'}
          </p>
        </div>

        <Button
          asChild
          variant="outline"
          size="sm"
          className="h-10 rounded-xl font-medium shrink-0 whitespace-nowrap"
        >
          <Link to="/upload">
            <Upload className="h-4 w-4 text-slate-700 dark:text-slate-300" />
            <span>{t('nav.newCheck')}</span>
          </Link>
        </Button>
      </div>

      {/* Plan Batch Quota Strip (reads actual user quota.max_batch_files) */}
      <div
        data-testid="batch-quota-banner"
        className="rounded-2xl bg-gradient-to-r from-slate-50 via-white to-slate-50/70 dark:from-slate-900 dark:via-slate-900 dark:to-slate-900 border border-slate-200/90 dark:border-slate-800 px-4 py-3.5 shadow-sm flex flex-wrap items-center justify-between gap-2.5 text-xs"
      >
        <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1.5">
          <Badge
            className={`whitespace-nowrap shrink-0 ${
              planTier === 'ultra'
                ? 'bg-violet-600 text-white font-mono uppercase'
                : planTier === 'pro'
                  ? 'bg-primary text-primary-foreground font-mono uppercase'
                  : 'bg-slate-200 dark:bg-slate-800 text-slate-800 dark:text-slate-200 font-mono uppercase'
            }`}
          >
            {lang === 'vi'
              ? `GÓI ${planTier.toUpperCase()}`
              : `${planTier.toUpperCase()} PLAN`}
          </Badge>
          <span
            data-testid="batch-limit-label"
            className="font-mono font-semibold text-slate-800 dark:text-slate-200 whitespace-nowrap"
          >
            {batchLimitText}
          </span>
          <span
            className="hidden sm:inline text-slate-400"
            aria-hidden="true"
          >
            ·
          </span>
          <span className="text-slate-600 dark:text-slate-400 font-mono whitespace-nowrap">
            {lang === 'vi'
              ? `Lượt kiểm tra tháng: ${quotaView.usage} · ${fileSizeQuotaLabel}`
              : `Monthly checks: ${quotaView.usage} · ${fileSizeQuotaLabel}`}
          </span>
        </div>
      </div>

      {/* Live Background Persistence Banner when Batch is Actively Processing */}
      {isBatchActive && (
        <div
          data-testid="batch-background-active-banner"
          role="status"
          aria-live="polite"
          className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-slate-50/90 dark:bg-slate-900/70 px-4 py-3 space-y-2 text-xs text-slate-900 dark:text-slate-200 shadow-sm"
        >
          <div className="flex items-center justify-between gap-3">
            <div className="flex items-center gap-3 min-w-0">
              <Loader2 className="h-4 w-4 text-slate-700 dark:text-slate-300 animate-spin shrink-0" />
              <p className="font-medium break-words [overflow-wrap:anywhere]">
                {t('batchUpload.backgroundActiveBanner')}
              </p>
            </div>
            <span className="font-mono text-[11px] font-semibold shrink-0">
              {stats.completed}/{files.length}
              {stats.queued > 0
                ? lang === 'vi'
                  ? ` · ${stats.queued} xếp hàng`
                  : ` · ${stats.queued} queued`
                : ''}
            </span>
          </div>
          <div data-testid="batch-overall-progress">
            <Progress
              aria-label={
                lang === 'vi' ? 'Tiến độ kiểm tra hàng loạt' : 'Batch check progress'
              }
              value={
                files.length > 0
                  ? Math.round(
                      files.reduce(
                        (sum, f) =>
                          sum +
                          (f.status === 'completed' || f.status === 'failed'
                            ? 100
                            : f.status === 'processing' ||
                                f.status === 'uploading'
                              ? Math.max(5, f.progress || 0)
                              : 0),
                        0,
                      ) / files.length,
                    )
                  : 0
              }
            />
          </div>
        </div>
      )}

      {/* Persistent Completed Summary Card — stays visible on screen with direct links, NO forced redirect */}
      {isAllCompleted && (
        <div
          data-testid="batch-background-completed-notice"
          className="rounded-2xl border border-emerald-200 dark:border-emerald-800/80 bg-emerald-50/85 dark:bg-emerald-950/35 px-4 py-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs text-emerald-950 dark:text-emerald-200 shadow-sm"
        >
          <div className="flex items-start gap-2.5 min-w-0">
            <CheckCircle2 className="h-5 w-5 text-emerald-700 dark:text-emerald-400 shrink-0 mt-0.5" />
            <div className="space-y-0.5 min-w-0">
              <p className="font-bold text-sm break-words [overflow-wrap:anywhere]">
                {lang === 'vi'
                  ? `Đã hoàn tất kiểm chứng ${stats.completed}/${files.length} tài liệu!`
                  : `Completed verification for ${stats.completed}/${files.length} ${files.length === 1 ? 'file' : 'files'}!`}
              </p>
              <p className="text-xs text-emerald-800/90 dark:text-emerald-300/90">
                {lang === 'vi'
                  ? 'Bạn có thể mở từng báo cáo trực tiếp bên dưới hoặc chuyển sang xem toàn bộ lịch sử.'
                  : 'Open any individual report below, or browse all completed reports in History.'}
              </p>
            </div>
          </div>
          <Button
            asChild
            size="sm"
            className="h-9 rounded-xl bg-emerald-700 hover:bg-emerald-800 text-white text-xs font-semibold shrink-0 w-full sm:w-auto whitespace-nowrap"
          >
            <Link to="/history" data-testid="batch-view-history-link">
              <span>
                {lang === 'vi' ? 'Xem toàn bộ lịch sử' : 'View History'}
              </span>
              <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </Button>
        </div>
      )}

      {/* Mixed-Outcome Summary Banner when Batch Finishes with Both Completed & Failed Items */}
      {hasMixedOutcome && (
        <div
          data-testid="batch-mixed-outcome-banner"
          className="rounded-2xl border border-amber-300/90 dark:border-amber-800/80 bg-amber-50/85 dark:bg-amber-950/35 px-4 py-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs text-amber-950 dark:text-amber-200 shadow-sm"
        >
          <div className="flex items-center gap-2.5 min-w-0">
            <AlertCircle className="h-4 w-4 text-amber-700 dark:text-amber-400 shrink-0" />
            <span className="font-semibold break-words [overflow-wrap:anywhere]">
              {lang === 'vi'
                ? `${stats.completed} hoàn tất, ${effectiveFailedCount} thất bại (đã tự động hoàn lượt)`
                : `${stats.completed} completed, ${effectiveFailedCount} failed (credits automatically refunded)`}
            </span>
          </div>
          {retryableFailedCount > 0 && (
            <Button
              type="button"
              size="sm"
              data-testid="batch-retry-failed-btn"
              onClick={handleRetryAllFailed}
              className="h-8 rounded-xl bg-amber-700 hover:bg-amber-800 text-white text-xs font-semibold shrink-0 w-full sm:w-auto"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              <span>
                {lang === 'vi' ? 'Thử lại tất cả tệp lỗi' : 'Retry All Failed'}
              </span>
            </Button>
          )}
        </div>
      )}

      {/* [BATCH-02] P1: All-Failed Summary Banner ALWAYS surfaces Retry All Failed */}
      {hasAllFailedOutcome && (
        <div
          data-testid="batch-all-failed-banner"
          role="alert"
          className="rounded-2xl border border-rose-300/90 dark:border-rose-800/80 bg-rose-50/90 dark:bg-rose-950/40 px-4 py-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs text-rose-900 dark:text-rose-200 shadow-sm"
        >
          <div className="flex items-center gap-2.5 min-w-0">
            <AlertTriangle className="h-4 w-4 text-rose-700 dark:text-rose-400 shrink-0" />
            <span className="font-semibold break-words [overflow-wrap:anywhere]">
              {t('batchUpload.allFailedNotice')}
            </span>
          </div>
          {retryableFailedCount > 0 && (
            <Button
              type="button"
              size="sm"
              data-testid="batch-retry-failed-btn"
              onClick={handleRetryAllFailed}
              className="h-8 rounded-xl bg-rose-700 hover:bg-rose-800 text-white text-xs font-semibold shrink-0 w-full sm:w-auto"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              <span>
                {lang === 'vi' ? 'Thử lại tất cả tệp lỗi' : 'Retry All Failed'}
              </span>
            </Button>
          )}
        </div>
      )}

      {/* [BATCH-05]: Calm re-selection notice for unuploaded pending files after F5 reload */}
      {reloadDetachedFiles.length > 0 && (
        <div
          data-testid="batch-reload-reselect-banner"
          role="status"
          className="rounded-2xl border border-amber-200/90 dark:border-amber-800/70 bg-amber-50/75 dark:bg-amber-950/30 px-4 py-3 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs text-amber-950 dark:text-amber-200"
        >
          <div className="flex items-start gap-2.5 min-w-0">
            <Clock className="h-4 w-4 text-amber-700 dark:text-amber-400 shrink-0 mt-0.5" />
            <p className="leading-relaxed">
              {lang === 'vi'
                ? `${reloadDetachedFiles.length} tệp chờ tải lên đã bị ngắt kết nối tệp cục bộ sau khi tải lại trang. Chọn lại tệp để tiếp tục hoặc xóa khỏi danh sách.`
                : `${reloadDetachedFiles.length} pending ${reloadDetachedFiles.length === 1 ? 'file was' : 'files were'} detached by page reload (browsers clear local file handles). Re-select to upload or dismiss.`}
            </p>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            <Button
              type="button"
              size="sm"
              variant="outline"
              onClick={() => fileInputRef.current?.click()}
              className="h-8 rounded-xl text-xs bg-white dark:bg-slate-900"
            >
              <Upload className="h-3.5 w-3.5" />
              <span>{lang === 'vi' ? 'Chọn lại tệp' : 'Re-select'}</span>
            </Button>
            <Button
              type="button"
              size="sm"
              variant="ghost"
              onClick={dismissReloadDetached}
              className="h-8 rounded-xl text-xs"
            >
              <span>{lang === 'vi' ? 'Bỏ qua' : 'Dismiss'}</span>
            </Button>
          </div>
        </div>
      )}

      {/* 4 Queue Status Cards */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
        {queueMetrics.map((m) => (
          <Card
            key={m.idx}
            className="p-4 rounded-2xl bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 shadow-sm"
          >
            <div className="flex items-center justify-between mb-2">
              <span className="text-xs font-medium text-slate-500 dark:text-slate-400">
                {m.label}
              </span>
            </div>
            <p className={`text-2xl font-bold font-mono tabular-nums ${m.tone}`}>
              <NumberPopIn value={m.value} />
            </p>
          </Card>
        ))}
      </div>

      {/* Main Batch Upload Card */}
      <Card className="p-0 overflow-hidden rounded-2xl border border-slate-200/90 dark:border-slate-800 bg-white dark:bg-slate-900 shadow-sm">
        {/* Clean Card Header */}
        <div className="px-4 sm:px-6 py-3.5 bg-slate-50/80 dark:bg-slate-900/90 border-b border-slate-200/80 dark:border-slate-800 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5 flex-wrap">
            <h2 className="font-sans text-sm font-semibold text-slate-800 dark:text-slate-200">
              {lang === 'vi'
                ? 'Hàng đợi kiểm tra hàng loạt'
                : 'Batch Verification Queue'}
            </h2>
            <Badge
              variant="secondary"
              data-testid="batch-file-count-badge"
              className="font-mono text-[11px] bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300 border border-slate-200/80 dark:border-slate-700"
            >
              {fileCountLabel}
            </Badge>
          </div>

          <Badge
            variant="outline"
            className="font-mono text-[11px] whitespace-nowrap bg-white dark:bg-slate-950 text-slate-600 dark:text-slate-400"
          >
            PDF · DOCX · BIB · RIS
          </Badge>
        </div>

        <div className="p-4 sm:p-6 space-y-5">
          {/* Class selector (teacher/admin only; locked while batch runs [BATCH-06]) */}
          {(isTeacher || isAdmin) && classes.length > 0 && (
            <div className="p-4 rounded-2xl bg-slate-50/80 dark:bg-slate-950/60 border border-slate-200/80 dark:border-slate-800 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
              <div className="flex items-center gap-3">
                <div className="p-2.5 rounded-xl bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border border-slate-200/80 dark:border-slate-700">
                  <GraduationCap className="h-5 w-5" />
                </div>
                <div>
                  <div className="flex items-center gap-2 flex-wrap">
                    <Label
                      htmlFor="batch-class-select"
                      className="font-semibold text-sm text-slate-900 dark:text-white"
                    >
                      {t('batchUpload.assignToClass')}
                    </Label>
                    {(isBatchActive || queueState.isProcessing) && (
                      <span
                        data-testid="batch-class-locked-hint"
                        className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[10px] font-medium bg-slate-200/80 dark:bg-slate-800 text-slate-700 dark:text-slate-300"
                      >
                        <Lock className="h-2.5 w-2.5" />
                        <span>
                          {lang === 'vi'
                            ? 'Đã khóa khi đang chạy'
                            : 'Locked while running'}
                        </span>
                      </span>
                    )}
                  </div>
                  <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                    {t('batchUpload.assignToClassHint')}
                  </p>
                </div>
              </div>

              <div className="sm:w-64 shrink-0">
                <Select
                  id="batch-class-select"
                  value={targetClassId ?? ''}
                  disabled={isBatchActive || queueState.isProcessing}
                  onChange={(e) =>
                    setTargetClassId(
                      e.target.value ? Number(e.target.value) : null,
                    )
                  }
                  wrapperClassName="w-full"
                >
                  <option value="">
                    {lang === 'vi' ? '— Không chọn lớp —' : '— No class selected —'}
                  </option>
                  {classes.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
                </Select>
              </div>
            </div>
          )}

          {/* [BATCH-04]: Duplicate Filename Warning */}
          {duplicateNames.length > 0 && (
            <div
              role="status"
              data-testid="batch-duplicate-warning"
              className="rounded-xl border border-amber-300/90 dark:border-amber-800/70 bg-amber-50/85 dark:bg-amber-950/35 px-3.5 py-2.5 flex items-center justify-between gap-2.5 text-xs text-amber-950 dark:text-amber-200"
            >
              <div className="flex items-center gap-2 min-w-0">
                <AlertTriangle className="h-4 w-4 text-amber-700 dark:text-amber-400 shrink-0" />
                <span className="break-words [overflow-wrap:anywhere]">
                  {lang === 'vi'
                    ? `Phát hiện tệp trùng tên đã có trong hàng đợi (đã bỏ qua): ${duplicateNames.join(', ')}`
                    : `Duplicate file(s) already in queue (skipped): ${duplicateNames.join(', ')}`}
                </span>
              </div>
              <button
                type="button"
                onClick={() => setDuplicateNames([])}
                aria-label={t('common.close')}
                className="p-1 rounded-lg hover:bg-amber-200/50 dark:hover:bg-amber-900/40 shrink-0"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
          )}

          {/* [BATCH-08]: Empty state shows full dropzone first; once files exist, Queue + Results flips ABOVE compact "+ Add more files" dropzone */}
          {!isQueuePopulated && renderDropzone(false)}

          {/* File Queue & Live Results Table (ABOVE compact dropzone when files.length > 0) */}
          {isQueuePopulated && (
            <div data-testid="batch-file-queue-section" className="space-y-3">
              <div className="flex items-center justify-between gap-2">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-600 dark:text-slate-300">
                  {lang === 'vi'
                    ? `Danh sách tệp (${files.length})`
                    : `${files.length === 1 ? 'File' : 'Files'} (${files.length})`}
                </h3>
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={clearAll}
                  disabled={queueState.isProcessing}
                  className="h-8 text-xs text-rose-700 dark:text-rose-400 hover:text-rose-800 hover:bg-rose-50 dark:hover:bg-rose-950/40 rounded-xl"
                >
                  {t('batchUpload.clearAll')}
                </Button>
              </div>

              <div className="space-y-2.5 max-h-[420px] overflow-y-auto pr-1">
                {files.map((fileItem, idx) => {
                  const detached = isReloadDetachedItem(
                    fileItem,
                    reloadInterruptedMsg,
                  );
                  const hasCompletedZeroCitations =
                    fileItem.status === 'completed' &&
                    fileItem.totalCitations === 0;
                  const hasCompletedCis =
                    fileItem.status === 'completed' &&
                    !hasCompletedZeroCitations &&
                    typeof fileItem.cisScore === 'number' &&
                    Number.isFinite(fileItem.cisScore);
                  const cisBand = hasCompletedCis
                    ? getCisBand(fileItem.cisScore!, lang)
                    : null;

                  return (
                    <div
                      key={fileItem.id}
                      data-testid={`batch-row-${fileItem.id}`}
                      className="flex flex-wrap sm:flex-nowrap items-center gap-2.5 sm:gap-3.5 px-3.5 sm:px-4 py-3 rounded-xl bg-slate-50/70 dark:bg-slate-950/70 border border-slate-200/80 dark:border-slate-800 hover:border-slate-300 dark:hover:border-slate-700 transition-colors overflow-hidden"
                    >
                      <span className="font-mono text-xs font-bold px-2 py-0.5 rounded bg-slate-200/70 dark:bg-slate-800 text-slate-700 dark:text-slate-300 shrink-0">
                        #{idx + 1}
                      </span>

                      <FileFormatIcon filename={fileItem.fileName} size="sm" />

                      <div className="flex-1 min-w-0">
                        <p
                          className="font-sans text-sm font-medium text-slate-900 dark:text-white truncate"
                          title={fileItem.fileName}
                        >
                          {fileItem.fileName}
                        </p>
                        <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[11px] text-slate-500 dark:text-slate-400">
                          <span className="font-mono">
                            {formatBytes(fileItem.fileSize)}
                          </span>
                          {/* [BATCH-09]: Live SSE stepLabel during processing */}
                          {(fileItem.status === 'processing' ||
                            fileItem.status === 'queued' ||
                            fileItem.status === 'uploading') &&
                            fileItem.stepLabel && (
                              <span
                                data-testid={`batch-step-label-${fileItem.id}`}
                                className="text-sky-700 dark:text-sky-300 font-medium truncate"
                              >
                                · {fileItem.stepLabel}
                              </span>
                            )}
                        </div>
                      </div>

                      <div className="flex flex-wrap items-center gap-1.5 shrink-0 ml-auto sm:ml-0">
                        {getStatusIcon(fileItem.status, detached)}
                        <Badge
                          variant={getStatusVariant(fileItem.status, detached)}
                          data-testid={
                            detached
                              ? `batch-reselect-badge-${fileItem.id}`
                              : undefined
                          }
                          className={`font-mono text-[11px] whitespace-nowrap ${
                            fileItem.status === 'queued' || detached
                              ? 'bg-amber-100 text-amber-800 border-amber-300 dark:bg-amber-950/60 dark:text-amber-300 dark:border-amber-800'
                              : ''
                          }`}
                        >
                          {getStatusText(
                            fileItem.status,
                            fileItem.progress,
                            t,
                            lang,
                            fileItem.queuePosition,
                            detached,
                          )}
                        </Badge>

                        {/* [BATCH-09]: Color-coded CIS score pill on completed rows */}
                        {hasCompletedCis && cisBand && (
                          <span
                            data-testid={`batch-cis-${fileItem.id}`}
                            className={`inline-flex items-center px-2 py-0.5 rounded-md text-[11px] font-mono tabular-nums font-semibold whitespace-nowrap ${cisBand.badgeClass}`}
                          >
                            {formatCisScore(fileItem.cisScore)}
                          </span>
                        )}
                        {hasCompletedZeroCitations && (
                          <span
                            data-testid={`batch-cis-${fileItem.id}`}
                            className="inline-flex items-center px-2 py-0.5 rounded-md text-[11px] font-medium bg-slate-100 text-slate-600 border border-slate-200 dark:bg-slate-800 dark:text-slate-300 dark:border-slate-700 whitespace-nowrap"
                          >
                            {lang === 'vi' ? 'Chưa có trích dẫn' : 'No citations'}
                          </span>
                        )}

                        {/* [BATCH-09]: Flagged citation count pill on completed rows (suppressed for 0-citation PDFs) */}
                        {fileItem.status === 'completed' &&
                          !hasCompletedZeroCitations &&
                          typeof fileItem.flaggedCount === 'number' && (
                            <span
                              data-testid={`batch-flagged-${fileItem.id}`}
                              className={`inline-flex items-center px-2 py-0.5 rounded-md text-[11px] font-mono tabular-nums font-medium border whitespace-nowrap ${
                                fileItem.flaggedCount > 0
                                  ? 'bg-amber-50 text-amber-800 border-amber-200 dark:bg-amber-950/60 dark:text-amber-300 dark:border-amber-800'
                                  : 'bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-950/50 dark:text-emerald-300 dark:border-emerald-800'
                              }`}
                            >
                              {fileItem.flaggedCount > 0
                                ? lang === 'vi'
                                  ? `${fileItem.flaggedCount}${
                                      typeof fileItem.totalCitations === 'number' &&
                                      fileItem.totalCitations > 0
                                        ? `/${fileItem.totalCitations}`
                                        : ''
                                    } cần rà soát`
                                  : `${fileItem.flaggedCount}${
                                      typeof fileItem.totalCitations === 'number' &&
                                      fileItem.totalCitations > 0
                                        ? `/${fileItem.totalCitations}`
                                        : ''
                                    } flagged`
                                : lang === 'vi'
                                  ? '0 lỗi'
                                  : '0 flagged'}
                            </span>
                          )}

                        {fileItem.status === 'failed' &&
                          !detached &&
                          fileItem.quotaCharged === false && (
                            <span
                              data-testid={`batch-refund-badge-${fileItem.id}`}
                              className="inline-flex items-center px-2 py-0.5 rounded-md text-[10px] font-medium bg-emerald-50 text-emerald-700 border border-emerald-200 dark:bg-emerald-950/50 dark:text-emerald-300 dark:border-emerald-800/70 whitespace-nowrap"
                            >
                              {lang === 'vi' ? 'Đã hoàn lượt' : 'Credit Refunded'}
                            </span>
                          )}

                        {fileItem.status === 'completed' &&
                          (fileItem.documentDiagnostics?.ocr_pages_recovered
                            ?.length ?? 0) > 0 && (() => {
                            const ocrCount =
                              fileItem.documentDiagnostics!.ocr_pages_recovered!
                                .length;
                            return (
                              <span
                                data-testid={`batch-ocr-chip-${fileItem.id}`}
                                title={
                                  lang === 'vi'
                                    ? `Hệ thống đã tự động đọc chữ từ ${ocrCount} trang ảnh quét`
                                    : `Automatically read text from ${ocrCount} scanned ${ocrCount === 1 ? 'page' : 'pages'}`
                                }
                                className="inline-flex items-center px-2 py-0.5 rounded text-[10px] font-medium bg-sky-50 text-sky-700 border border-sky-200 dark:bg-sky-950/50 dark:text-sky-300 dark:border-sky-800/70 whitespace-nowrap"
                              >
                                {lang === 'vi'
                                  ? `Đọc trang ảnh quét: ${ocrCount} trang`
                                  : `Scanned text read: ${ocrCount} ${ocrCount === 1 ? 'page' : 'pages'}`}
                              </span>
                            );
                          })()}

                        {fileItem.status === 'completed' &&
                          fileItem.documentDiagnostics
                            ?.legacy_encoding_detected && (
                            <span
                              data-testid={`batch-encoding-chip-${fileItem.id}`}
                              title={
                                lang === 'vi'
                                  ? 'Đã tự động chuyển phông chữ tiếng Việt cũ sang chuẩn hiển thị Unicode'
                                  : 'Automatically converted older Vietnamese font encoding to standard text'
                              }
                              className="inline-flex items-center px-2 py-0.5 rounded text-[10px] font-medium bg-violet-50 text-violet-700 border border-violet-200 dark:bg-violet-950/50 dark:text-violet-300 dark:border-violet-800/70 whitespace-nowrap"
                            >
                              {lang === 'vi'
                                ? 'Đã chuẩn hóa phông chữ tiếng Việt'
                                : 'Vietnamese font normalized'}
                            </span>
                          )}
                      </div>

                      {(fileItem.status === 'processing' ||
                        fileItem.status === 'uploading' ||
                        fileItem.status === 'queued') && (
                        <div className="w-full sm:w-24 shrink-0">
                          <Progress
                            aria-label={`${fileItem.fileName} progress`}
                            value={fileItem.progress}
                          />
                        </div>
                      )}

                      <div className="flex items-center gap-1.5 shrink-0">
                        {fileItem.status === 'completed' && fileItem.essayId && (
                          <Link
                            to={`/verification/report/${fileItem.essayId}`}
                            target="_blank"
                            rel="noopener noreferrer"
                            data-testid={`batch-open-report-${fileItem.id}`}
                            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-xs font-semibold bg-slate-100 dark:bg-slate-800 text-slate-800 dark:text-slate-200 border border-slate-200/80 dark:border-slate-700 hover:bg-primary hover:text-primary-foreground hover:border-primary transition-colors whitespace-nowrap focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring"
                            title={t('dashboard.viewReport')}
                            aria-label={`${lang === 'vi' ? 'Mở báo cáo' : 'Open Report'} ${fileItem.fileName}`}
                          >
                            <span>
                              {lang === 'vi' ? 'Mở báo cáo' : 'Open Report'}
                            </span>
                            <ExternalLink className="h-3.5 w-3.5 shrink-0" />
                          </Link>
                        )}
                        {fileItem.status === 'failed' &&
                          !detached &&
                          Boolean(fileItem.file || fileItem.essayId != null) && (
                            <button
                              type="button"
                              onClick={() => retryFile(fileItem.id)}
                              disabled={queueState.isProcessing}
                              className="p-2 rounded-lg hover:bg-slate-200 dark:hover:bg-slate-800 transition-colors disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring"
                              title={t('common.retry')}
                              aria-label={`${t('common.retry')} ${fileItem.fileName}`}
                            >
                              <RefreshCw className="h-4 w-4 text-slate-500 dark:text-slate-400" />
                            </button>
                          )}
                        {!queueState.isProcessing && (
                          <button
                            type="button"
                            onClick={() => removeFile(fileItem.id)}
                            className="p-2 rounded-lg hover:bg-red-50 dark:hover:bg-red-900/20 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring"
                            title={t('common.delete')}
                            aria-label={`${t('common.delete')} ${fileItem.fileName}`}
                          >
                            <Trash2 className="h-4 w-4 text-slate-400 hover:text-red-500" />
                          </button>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>

              {realFailedFiles
                .filter((f) => f.error)
                .map((f) => (
                  <div
                    key={f.id}
                    className="text-xs text-rose-800 dark:text-rose-300 px-3 py-2 rounded-lg bg-rose-50 dark:bg-rose-950/40 border border-rose-200 dark:border-rose-900/60 break-words [overflow-wrap:anywhere]"
                  >
                    <span className="font-semibold">{f.fileName}:</span>{' '}
                    {formatBatchItemError(f.error, lang)}
                  </div>
                ))}
            </div>
          )}

          {quotaProblems.length > 0 && (
            <div
              role="alert"
              data-testid="batch-quota-errors"
              className="space-y-1 text-xs text-amber-800 dark:text-amber-200 px-3 py-2.5 rounded-lg bg-amber-50 dark:bg-amber-950/40 border border-amber-200 dark:border-amber-800/60"
            >
              <p className="font-semibold">{t('batchUpload.limitTitle')}</p>
              {quotaProblems.map((p) => (
                <p key={p}>{p}</p>
              ))}
            </div>
          )}

          {/* Action Footer right under queue when populated */}
          <div className="pt-4 border-t border-slate-200/80 dark:border-slate-800 flex flex-col sm:flex-row items-center justify-between gap-4">
            <div className="flex items-center gap-2 text-xs">
              {showFooterRetryButton && (
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  data-testid="batch-retry-failed-btn"
                  onClick={handleRetryAllFailed}
                  className="h-9 rounded-xl border-amber-300 dark:border-amber-700 text-amber-800 dark:text-amber-300 font-semibold"
                >
                  <RefreshCw className="h-3.5 w-3.5" />
                  <span>
                    {lang === 'vi'
                      ? 'Thử lại tất cả tệp lỗi'
                      : 'Retry All Failed'}
                  </span>
                </Button>
              )}
            </div>

            <div className="flex flex-col sm:flex-row items-center gap-3 w-full sm:w-auto">
              <Button
                size="lg"
                onClick={handleStartVerification}
                disabled={pendingCount === 0 || queueState.isProcessing}
                className="w-full sm:w-auto h-11 px-7 rounded-xl bg-primary hover:bg-primary-hover text-primary-foreground font-semibold shadow-md btn-shimmer"
              >
                {queueState.isProcessing ? (
                  <>
                    <Loader2 className="h-4 w-4 animate-spin" />
                    <span>{t('batchUpload.processing')}...</span>
                  </>
                ) : (
                  <>
                    <span>{t('batchUpload.startVerification')}</span>
                    <ArrowRight className="h-4 w-4" />
                  </>
                )}
              </Button>
            </div>
          </div>

          {/* [BATCH-08]: Compact "+ Add more files" dropzone BELOW the queue when populated */}
          {isQueuePopulated && renderDropzone(true)}

          {/* Calm privacy & author permission reassurance (DLCN-02) */}
          <div
            data-testid="batch-upload-privacy-notice"
            className="rounded-xl border border-slate-200/80 dark:border-slate-800 bg-slate-50/70 dark:bg-slate-950/50 px-3.5 py-2.5 flex items-start gap-2.5 text-xs leading-relaxed text-slate-600 dark:text-slate-400"
          >
            <ShieldCheck className="h-4 w-4 text-emerald-700 dark:text-emerald-400 shrink-0 mt-0.5" />
            <p className="min-w-0">
              {batchPrivacyNoticeBody}{' '}
              <Link
                to="/privacy#third-parties"
                className="inline-flex items-center gap-0.5 font-medium text-slate-800 dark:text-slate-200 underline underline-offset-4 hover:opacity-80 transition-opacity whitespace-nowrap"
              >
                <span>{lang === 'vi' ? 'Chính sách bảo mật' : 'Privacy Policy'}</span>
                <ArrowRight className="h-3 w-3" />
              </Link>
            </p>
          </div>

          <DecisionSupportBanner variant="compact" lang={lang} />
        </div>
      </Card>

      <UpgradeModal
        open={upgradeOpen}
        onOpenChange={setUpgradeOpen}
        featureName={t('batchUpload.upgradeFeature')}
        reasonTitle={t('batchUpload.limitTitle')}
        reasonDescription={quotaProblems.join(' ')}
      />
    </div>
  );
}
