import { useCallback, useState, useRef, useEffect } from 'react';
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
import { formatUserError, resolveAcademicLang } from '@/lib/academicTaxonomy';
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

function getStatusIcon(status: BatchFileStatus) {
  switch (status) {
    case 'pending':
      return <Clock className="h-4 w-4 text-slate-400" />;
    case 'queued':
      return <Clock className="h-4 w-4 text-amber-500 animate-pulse" />;
    case 'uploading':
    case 'processing':
      return <MatrixDotLoader variant="scan" className="text-indigo-500" />;
    case 'completed':
      return <SuccessCheck size={16} className="text-emerald-500" />;
    case 'failed':
      return <AlertCircle className="h-4 w-4 text-red-500" />;
  }
}

function getStatusVariant(
  status: BatchFileStatus,
): 'muted' | 'secondary' | 'default' | 'verified' | 'destructive' {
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
): string {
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
  const [upgradeOpen, setUpgradeOpen] = useState(false);
  const [classes, setClasses] = useState<Class[]>([]);
  const [dragActive, setDragActive] = useState(false);

  const fileInputRef = useRef<HTMLInputElement>(null);

  const lang = resolveAcademicLang(i18n.resolvedLanguage || i18n.language);
  const quotaView = getQuotaView(quota, lang, { isAdmin });
  const isBatchLimitUnlimited =
    isAdmin || isUnlimitedValue(quota.max_batch_files);
  const isSizeUnlimited = isUnlimitedValue(quota.max_file_size_mb);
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
    if (isTeacher || isAdmin) {
      api
        .listMyClasses()
        .then(setClasses)
        .catch(() => setClasses([]));
    }
  }, [isTeacher, isAdmin]);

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

  const handleDrag = useCallback((e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    if (e.type === 'dragenter' || e.type === 'dragover') setDragActive(true);
    else if (e.type === 'dragleave') setDragActive(false);
  }, []);

  const addFiles = useCallback(
    (newFiles: File[]) => {
      if (newFiles.length === 0) return;
      addBatchFiles(newFiles);
    },
    [addBatchFiles],
  );

  const handleDrop = useCallback(
    (e: React.DragEvent) => {
      e.preventDefault();
      e.stopPropagation();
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
    removeBatchFile(id);
  };

  const clearAll = () => {
    clearBatchFiles();
  };

  const retryFile = (id: string) => {
    retryBatchFile(id);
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

  const pendingCount = stats.pending;
  const isAllCompleted =
    !isBatchActive &&
    files.length > 0 &&
    stats.pending === 0 &&
    stats.processing === 0 &&
    stats.completed > 0 &&
    stats.failed === 0;

  const queueMetrics = [
    {
      idx: '01',
      label: t('batchUpload.pending'),
      value: stats.pending,
      tone: 'text-slate-700 dark:text-slate-200',
      badge: 'bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300',
    },
    {
      idx: '02',
      label: t('batchUpload.processing'),
      value: stats.processing,
      tone: 'text-indigo-600 dark:text-indigo-400',
      badge: 'bg-indigo-50 text-indigo-700 dark:bg-indigo-950 dark:text-indigo-300',
    },
    {
      idx: '03',
      label: t('batchUpload.completed'),
      value: stats.completed,
      tone: 'text-emerald-600 dark:text-emerald-400',
      badge:
        'bg-emerald-50 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300',
    },
    {
      idx: '04',
      label: t('batchUpload.failed'),
      value: stats.failed,
      tone: 'text-red-600 dark:text-red-400',
      badge: 'bg-red-50 text-red-700 dark:bg-red-950 dark:text-red-300',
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

  return (
    <div className="citra-cq-page-wide w-full max-w-5xl mx-auto space-y-6 pb-10 transition-[max-width] duration-300">
      {/* Page Header Banner */}
      <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 p-5 sm:p-6 shadow-sm flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="space-y-1.5 min-w-0">
          <h1 className="font-display text-2xl sm:text-3xl font-bold tracking-tight text-slate-900 dark:text-white">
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
            <Upload className="h-4 w-4 text-indigo-600 dark:text-indigo-400" />
            <span>{t('nav.newCheck')}</span>
          </Link>
        </Button>
      </div>

      {/* Plan Batch Quota Strip (reads actual user quota.max_batch_files) */}
      <div
        data-testid="batch-quota-banner"
        className="rounded-2xl bg-gradient-to-r from-slate-50 via-white to-indigo-50/40 dark:from-slate-900 dark:via-slate-900 dark:to-indigo-950/30 border border-slate-200/90 dark:border-slate-800 px-4 py-3.5 shadow-sm flex flex-wrap items-center justify-between gap-2.5 text-xs"
      >
        <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1.5">
          <Badge
            className={`whitespace-nowrap shrink-0 ${
              planTier === 'ultra'
                ? 'bg-violet-600 text-white font-mono uppercase'
                : planTier === 'pro'
                  ? 'bg-indigo-600 text-white font-mono uppercase'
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
          className="rounded-2xl border border-indigo-200 dark:border-indigo-800/80 bg-indigo-50/85 dark:bg-indigo-950/45 px-4 py-3 space-y-2 text-xs text-indigo-900 dark:text-indigo-200 shadow-sm"
        >
          <div className="flex items-center justify-between gap-3">
            <div className="flex items-center gap-3 min-w-0">
              <Loader2 className="h-4 w-4 text-indigo-600 dark:text-indigo-400 animate-spin shrink-0" />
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
            <CheckCircle2 className="h-5 w-5 text-emerald-600 dark:text-emerald-400 shrink-0 mt-0.5" />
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
            className="h-9 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold shrink-0 w-full sm:w-auto whitespace-nowrap"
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
      {!isBatchActive &&
        stats.pending === 0 &&
        stats.processing === 0 &&
        stats.completed > 0 &&
        stats.failed > 0 && (
          <div
            data-testid="batch-mixed-outcome-banner"
            className="rounded-2xl border border-amber-300/90 dark:border-amber-800/80 bg-amber-50/85 dark:bg-amber-950/35 px-4 py-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs text-amber-950 dark:text-amber-200 shadow-sm"
          >
            <div className="flex items-center gap-2.5 min-w-0">
              <AlertCircle className="h-4 w-4 text-amber-600 dark:text-amber-400 shrink-0" />
              <span className="font-semibold break-words [overflow-wrap:anywhere]">
                {lang === 'vi'
                  ? `${stats.completed} hoàn tất, ${stats.failed} thất bại (đã tự động hoàn lượt)`
                  : `${stats.completed} completed, ${stats.failed} failed (credits automatically refunded)`}
              </span>
            </div>
            {files.some(
              (f) => f.status === 'failed' && Boolean(f.file || f.essayId != null),
            ) && (
              <Button
                type="button"
                size="sm"
                data-testid="batch-retry-failed-btn"
                onClick={() => retryFailedBatchFiles()}
                className="h-8 rounded-xl bg-amber-600 hover:bg-amber-700 text-white text-xs font-semibold shrink-0 w-full sm:w-auto"
              >
                <RefreshCw className="h-3.5 w-3.5" />
                <span>
                  {lang === 'vi' ? 'Thử lại tệp lỗi' : 'Retry Failed'}
                </span>
              </Button>
            )}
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
            <h2 className="font-display text-sm font-bold text-slate-800 dark:text-slate-200">
              {lang === 'vi'
                ? 'Hàng đợi kiểm tra hàng loạt'
                : 'Batch Verification Queue'}
            </h2>
            <Badge
              variant="secondary"
              data-testid="batch-file-count-badge"
              className="font-mono text-[11px] bg-indigo-50 text-indigo-700 dark:bg-indigo-950 dark:text-indigo-300 border border-indigo-200/60 dark:border-indigo-800/60"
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

        <div className="p-4 sm:p-8 space-y-6">
          {/* Class selector (teacher/admin only) */}
          {(isTeacher || isAdmin) && classes.length > 0 && (
            <div className="p-4 rounded-2xl bg-slate-50/80 dark:bg-slate-950/60 border border-slate-200/80 dark:border-slate-800 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
              <div className="flex items-center gap-3">
                <div className="p-2.5 rounded-xl bg-indigo-500/10 text-indigo-600 dark:text-indigo-400 border border-indigo-500/20">
                  <GraduationCap className="h-5 w-5" />
                </div>
                <div>
                  <Label
                    htmlFor="batch-class-select"
                    className="font-semibold text-sm text-slate-900 dark:text-white"
                  >
                    {t('batchUpload.assignToClass')}
                  </Label>
                  <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                    {t('batchUpload.assignToClassHint')}
                  </p>
                </div>
              </div>

              <div className="sm:w-64 shrink-0">
                <Select
                  id="batch-class-select"
                  value={targetClassId ?? ''}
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

          {/* Keyboard-Accessible Dropzone */}
          <div
            role="button"
            tabIndex={0}
            data-testid="batch-dropzone"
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
              relative border-2 border-dashed rounded-2xl p-6 sm:p-10 text-center transition-all duration-200 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 focus-visible:ring-offset-2
              ${
                dragActive
                  ? 'border-indigo-500 bg-indigo-50/70 dark:bg-indigo-950/50 scale-[1.01]'
                  : 'border-slate-300 dark:border-slate-700 bg-slate-50/60 dark:bg-slate-950/50 hover:border-indigo-400 dark:hover:border-indigo-500 hover:bg-indigo-50/30 dark:hover:bg-slate-900'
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

            <AvatarGroupHover className="flex items-center justify-center gap-2.5 mb-3.5">
              <FileFormatIcon format="pdf" size="md" />
              <FileFormatIcon format="docx" size="md" />
              <div className="w-14 h-14 rounded-2xl bg-indigo-50 dark:bg-indigo-950 border border-indigo-200/70 dark:border-indigo-800/70 flex items-center justify-center shadow-sm">
                <Upload className="h-7 w-7 text-indigo-600 dark:text-indigo-400" />
              </div>
              <FileFormatIcon format="bib" size="md" />
              <FileFormatIcon format="ris" size="md" />
            </AvatarGroupHover>
            <p className="font-display text-lg font-bold text-slate-900 dark:text-white mb-1">
              {lang === 'vi'
                ? 'Kéo và thả tệp PDF, Word (.docx), BibTeX (.bib) hoặc RIS (.ris) vào đây'
                : 'Drop PDF, Word (.docx), BibTeX (.bib), or RIS (.ris) files here'}
            </p>
            <p className="text-xs text-slate-500 dark:text-slate-400 mb-3">
              {t('batchUpload.orClickBrowse')} · {batchLimitText}
            </p>
          </div>

          {/* Calm privacy & author permission reassurance (DLCN-02) */}
          <div
            data-testid="batch-upload-privacy-notice"
            className="rounded-xl border border-slate-200/80 dark:border-slate-800 bg-slate-50/70 dark:bg-slate-950/50 px-3.5 py-2.5 flex items-start gap-2.5 text-xs leading-relaxed text-slate-600 dark:text-slate-400"
          >
            <ShieldCheck className="h-4 w-4 text-emerald-600 dark:text-emerald-400 shrink-0 mt-0.5" />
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

          {/* File List */}
          {files.length > 0 && (
            <div className="space-y-3 pt-2">
              <div className="flex items-center justify-between">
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
                  className="h-8 text-xs text-red-600 dark:text-red-400 hover:text-red-700 hover:bg-red-50 dark:hover:bg-red-950/40 rounded-xl"
                >
                  {t('batchUpload.clearAll')}
                </Button>
              </div>

              <div className="space-y-2.5 max-h-[380px] overflow-y-auto pr-1">
                {files.map((fileItem, idx) => (
                  <div
                    key={fileItem.id}
                    className="flex flex-wrap sm:flex-nowrap items-center gap-2.5 sm:gap-3.5 px-3.5 sm:px-4 py-3 rounded-xl bg-slate-50/70 dark:bg-slate-950/70 border border-slate-200/80 dark:border-slate-800 hover:border-slate-300 dark:hover:border-slate-700 transition-colors overflow-hidden"
                  >
                    <span className="font-mono text-xs font-bold px-2 py-0.5 rounded bg-slate-200/70 dark:bg-slate-800 text-slate-700 dark:text-slate-300 shrink-0">
                      #{idx + 1}
                    </span>

                    <FileFormatIcon filename={fileItem.fileName} size="sm" />

                    <div className="flex-1 min-w-0">
                      <p
                        className="text-sm font-semibold text-slate-900 dark:text-white truncate"
                        title={fileItem.fileName}
                      >
                        {fileItem.fileName}
                      </p>
                      <p className="text-[11px] font-mono text-slate-500 dark:text-slate-400">
                        {formatBytes(fileItem.fileSize)}
                      </p>
                    </div>

                    <div className="flex flex-wrap items-center gap-1.5 shrink-0 ml-auto sm:ml-0">
                      {getStatusIcon(fileItem.status)}
                      <Badge
                        variant={getStatusVariant(fileItem.status)}
                        className={`font-mono text-[11px] whitespace-nowrap ${
                          fileItem.status === 'queued'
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
                        )}
                      </Badge>

                      {fileItem.status === 'failed' &&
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
                              className="inline-flex items-center px-2 py-0.5 rounded text-[10px] font-medium bg-indigo-50 text-indigo-700 border border-indigo-200 dark:bg-indigo-950/50 dark:text-indigo-300 dark:border-indigo-800/70 whitespace-nowrap"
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
                        <Progress value={fileItem.progress} />
                      </div>
                    )}

                    <div className="flex items-center gap-1.5 shrink-0">
                      {fileItem.status === 'completed' && fileItem.essayId && (
                        <Link
                          to={`/verification/report/${fileItem.essayId}`}
                          data-testid={`batch-open-report-${fileItem.id}`}
                          className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-xs font-semibold bg-indigo-50 dark:bg-indigo-950/80 text-indigo-700 dark:text-indigo-300 border border-indigo-200/80 dark:border-indigo-800/80 hover:bg-indigo-600 hover:text-white dark:hover:bg-indigo-600 dark:hover:text-white transition-colors whitespace-nowrap"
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
                        Boolean(fileItem.file || fileItem.essayId != null) && (
                          <button
                            type="button"
                            onClick={() => retryFile(fileItem.id)}
                            disabled={queueState.isProcessing}
                            className="p-2 rounded-lg hover:bg-slate-200 dark:hover:bg-slate-800 transition-colors disabled:opacity-50"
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
                          className="p-2 rounded-lg hover:bg-red-50 dark:hover:bg-red-900/20 transition-colors"
                          title={t('common.delete')}
                          aria-label={`${t('common.delete')} ${fileItem.fileName}`}
                        >
                          <Trash2 className="h-4 w-4 text-slate-400 hover:text-red-500" />
                        </button>
                      )}
                    </div>
                  </div>
                ))}
              </div>

              {files
                .filter((f) => f.error)
                .map((f) => (
                  <div
                    key={f.id}
                    className="text-xs text-red-700 dark:text-red-300 px-3 py-2 rounded-lg bg-red-50 dark:bg-red-950/40 border border-red-200 dark:border-red-900/60 break-words [overflow-wrap:anywhere]"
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

          <DecisionSupportBanner variant="compact" lang={lang} />

          {/* Action Footer */}
          <div className="pt-4 border-t border-slate-200/80 dark:border-slate-800 flex flex-col sm:flex-row items-center justify-between gap-4">
            <div className="flex items-center gap-2 text-xs">
              {!queueState.isProcessing &&
                files.length > 0 &&
                stats.pending === 0 &&
                stats.processing === 0 &&
                stats.completed === 0 &&
                stats.failed > 0 && (
                  <span className="text-red-600 dark:text-red-400 font-medium">
                    {t('batchUpload.allFailedNotice')}
                  </span>
                )}
            </div>

            <div className="flex flex-col sm:flex-row items-center gap-3 w-full sm:w-auto">
              <Button
                size="lg"
                onClick={handleStartVerification}
                disabled={pendingCount === 0 || queueState.isProcessing}
                className="w-full sm:w-auto h-11 px-7 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white font-semibold shadow-md shadow-indigo-600/20 btn-shimmer"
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
