import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Link,
  Navigate,
  useLocation,
  useNavigate,
  useSearchParams,
} from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import {
  Upload,
  X,
  Loader2,
  AlertCircle,
  Layers,
  CheckCircle2,
  ArrowRight,
  Sparkles,
  GraduationCap,
  KeyRound,
  ShieldCheck,
} from 'lucide-react';
import { api, type Class } from '../api/client';
import { useVerificationProgress } from '@/contexts/VerificationProgressContext';
import { useRole } from '@/hooks/useRole';
import { getQuotaView, isUnlimitedValue } from '@/lib/quotaDisplay';
import { formatUserError, resolveAcademicLang } from '@/lib/academicTaxonomy';
import { useToast } from '@/contexts/ToastContext';
import { UpgradeModal } from '@/components/UpgradeModal';
import { FileFormatIcon } from '@/components/FileFormatIcon';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Alert, AlertDescription } from '@/components/ui/alert';
import {
  CardResize,
  SuccessCheck,
  AvatarGroupHover,
  TextStatesSwap,
  useErrorShake,
} from '@/components/ui/transitions';

/* ============================================================
   CITRA — Upload Page Component
   Academic Source Verification Workspace
   ============================================================ */

const ACCEPTED_EXTENSIONS = ['.pdf', '.docx', '.bib', '.ris'];
const ACCEPTED_MIME = {
  'application/pdf': ['.pdf'],
  'application/vnd.openxmlformats-officedocument.wordprocessingml.document': [
    '.docx',
  ],
  'application/x-bibtex': ['.bib'],
  'application/x-research-info-systems': ['.ris'],
};

type FileValidationIssue = 'empty' | 'oversized' | null;

function formatUploadFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) {
    return `${(bytes / 1024).toFixed(1)} KB`;
  }
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function formatFriendlyDocumentType(
  filename: string,
  lang: 'vi' | 'en',
): string {
  const lower = filename.trim().toLowerCase();
  if (lower.endsWith('.docx')) {
    return lang === 'vi' ? 'Tài liệu Word (.docx)' : 'Word Document (.docx)';
  }
  if (lower.endsWith('.bib')) {
    return lang === 'vi' ? 'Tệp BibTeX (.bib)' : 'BibTeX File (.bib)';
  }
  if (lower.endsWith('.ris')) {
    return lang === 'vi' ? 'Tệp RIS (.ris)' : 'RIS Bibliography (.ris)';
  }
  return lang === 'vi' ? 'Tài liệu PDF (.pdf)' : 'PDF Document (.pdf)';
}

function persistEssayFilename(essayId: number, filename: string): void {
  if (typeof window === 'undefined' || !filename) return;
  try {
    sessionStorage.setItem(`citra_essay_filename_${essayId}`, filename);
  } catch {
    // Ignore storage errors
  }
}

export function UploadPage() {
  const { t, i18n } = useTranslation();
  const isMountedRef = useRef(true);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const dragDepthRef = useRef(0);
  const {
    activeSingleCheck,
    isSingleCheckInFlight,
    startSingleUpload,
    acknowledgeSingleCheck,
    registerUploadPageMount,
  } = useVerificationProgress();
  const toast = useToast();
  const { isUser, isAdmin, planTier, isBasic, isUltra, quota, canBatchUpload } =
    useRole();
  const [dragActive, setDragActive] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [enrolledClasses, setEnrolledClasses] = useState<Class[]>([]);
  const [selectedClassId, setSelectedClassId] = useState<number | null>(null);
  const [joinCodeInput, setJoinCodeInput] = useState('');
  const [joiningClass, setJoiningClass] = useState(false);
  const {
    isError: joinCodeError,
    isShaking: joinCodeShaking,
    triggerError: triggerJoinCodeError,
    clearError: clearJoinCodeError,
  } = useErrorShake();
  const [upgradeModalOpen, setUpgradeModalOpen] = useState(false);
  const [upgradeReason, setUpgradeReason] = useState<{
    title?: string;
    description?: string;
    feature?: string;
  }>({});
  const navigate = useNavigate();
  const location = useLocation();
  const [searchParams] = useSearchParams();
  const forceNewUpload = searchParams.get('new') === '1';

  const lang = resolveAcademicLang(i18n.resolvedLanguage || i18n.language);
  const quotaView = getQuotaView(quota, lang, { isAdmin });
  const sizeUnlimited = isAdmin || isUnlimitedValue(quota.max_file_size_mb);
  const pagesUnlimited = isAdmin || isUnlimitedValue(quota.max_pages_per_pdf);
  const maxBytes = quota.max_file_size_mb * 1024 * 1024;

  const fileAndPageLimitSummary =
    sizeUnlimited && pagesUnlimited
      ? lang === 'vi'
        ? 'Không giới hạn dung lượng & số trang'
        : 'Unlimited file size & pages'
      : sizeUnlimited
        ? lang === 'vi'
          ? `Không giới hạn dung lượng · Tối đa ${quotaView.pages} trang`
          : `Unlimited file size · Up to ${quotaView.pages} pages`
        : pagesUnlimited
          ? lang === 'vi'
            ? `Tối đa ${quotaView.fileSize} · Không giới hạn số trang`
            : `Up to ${quotaView.fileSize} · Unlimited pages`
          : lang === 'vi'
            ? `Tối đa ${quotaView.fileSize} · ${quotaView.pages} trang`
            : `Up to ${quotaView.fileSize} · ${quotaView.pages} pages`;

  const getEmptyFileError = useCallback(
    () =>
      lang === 'vi'
        ? 'Tệp tài liệu rỗng (0 byte). Vui lòng chọn một tệp hợp lệ.'
        : 'The selected document file is empty (0 bytes). Please choose a valid file.',
    [lang],
  );

  // Plan-accurate file size error copy ([UPLOAD-02]: NEVER suggest upgrading to Ultra for Ultra users!)
  const getOversizedFileError = useCallback(
    (bytes: number) => {
      const sizeStr = formatUploadFileSize(bytes);
      if (isUltra || planTier === 'ultra') {
        return lang === 'vi'
          ? `Tệp (${sizeStr}) vượt quá dung lượng tối đa (${quota.max_file_size_mb} MB trên gói Ultra). Vui lòng nén hoặc chia nhỏ tài liệu rồi thử lại.`
          : `File (${sizeStr}) exceeds maximum file size (${quota.max_file_size_mb} MB on Ultra). Please compress or split the document and try again.`;
      }
      if (planTier === 'pro') {
        return lang === 'vi'
          ? `Tệp (${sizeStr}) vượt quá giới hạn dung lượng gói PRO (${quota.max_file_size_mb} MB). Nâng cấp lên gói Ultra (100 MB) để tải tài liệu lớn hơn.`
          : `File (${sizeStr}) exceeds the PRO plan size limit (${quota.max_file_size_mb} MB). Upgrade to Ultra (100 MB) for larger documents.`;
      }
      return lang === 'vi'
        ? `Tệp (${sizeStr}) vượt quá giới hạn dung lượng gói ${planTier.toUpperCase()} (${quota.max_file_size_mb} MB). Vui lòng nâng cấp lên gói Pro (25 MB) hoặc Ultra (100 MB).`
        : `File (${sizeStr}) exceeds the ${planTier.toUpperCase()} plan size limit (${quota.max_file_size_mb} MB). Upgrade to Pro (25 MB) or Ultra (100 MB).`;
    },
    [isUltra, lang, planTier, quota.max_file_size_mb],
  );

  const fileValidationIssue: FileValidationIssue = useMemo(() => {
    if (!file) return null;
    if (file.size <= 0) return 'empty';
    if (!sizeUnlimited && file.size > maxBytes) return 'oversized';
    return null;
  }, [file, maxBytes, sizeUnlimited]);

  const selectValidatedFile = useCallback(
    (picked: File) => {
      const dotIdx = picked.name.lastIndexOf('.');
      const ext =
        dotIdx >= 0 ? picked.name.substring(dotIdx).toLowerCase() : '';
      if (!ACCEPTED_EXTENSIONS.includes(ext)) {
        setFile(null);
        setError(t('upload.onlyPdfSupported'));
        return;
      }
      setFile(picked);
      if (picked.size <= 0) {
        setError(getEmptyFileError());
        return;
      }
      if (!sizeUnlimited && picked.size > maxBytes) {
        setError(getOversizedFileError(picked.size));
        return;
      }
      setError(null);
    },
    [getEmptyFileError, getOversizedFileError, maxBytes, sizeUnlimited, t],
  );

  useEffect(() => {
    isMountedRef.current = true;
    const unregister = registerUploadPageMount();
    return () => {
      isMountedRef.current = false;
      unregister();
    };
  }, [registerUploadPageMount]);

  useEffect(() => {
    api
      .listEnrolledClasses()
      .then((list) => setEnrolledClasses(list))
      .catch(() => setEnrolledClasses([]));
  }, []);

  // Accept file handed off from Dashboard drag-over overlay / empty-state drop (#62)
  useEffect(() => {
    const state = location.state as { droppedFile?: unknown } | null;
    if (state?.droppedFile instanceof File) {
      selectValidatedFile(state.droppedFile);
      navigate(`${location.pathname}${location.search}`, {
        replace: true,
        state: null,
      });
    }
  }, [location.pathname, location.search, location.state, navigate, selectValidatedFile]);

  const handleJoinClass = async () => {
    const code = joinCodeInput.trim().toUpperCase();
    if (!code) return;
    setJoiningClass(true);
    try {
      const joined = await api.joinClassByCode(code);
      setEnrolledClasses((prev) =>
        prev.some((c) => c.id === joined.id) ? prev : [joined, ...prev],
      );
      setSelectedClassId(joined.id);
      setJoinCodeInput('');
      clearJoinCodeError();
      toast.success(
        lang === 'vi'
          ? `Đã tham gia lớp học "${joined.name}" thành công!`
          : `Successfully enrolled in "${joined.name}"!`,
      );
    } catch (e) {
      triggerJoinCodeError();
      toast.error(
        formatUserError(
          e,
          lang,
          lang === 'vi'
            ? 'Mã tham gia lớp không đúng. Vui lòng kiểm tra lại với giảng viên.'
            : 'Invalid class join code. Please check with your instructor.',
        ),
      );
    } finally {
      setJoiningClass(false);
    }
  };

  // Drag-depth tracking eliminates child-element dragleave flicker ([UPLOAD-06])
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

  const handleDrop = useCallback(
    (e: React.DragEvent) => {
      e.preventDefault();
      e.stopPropagation();
      dragDepthRef.current = 0;
      setDragActive(false);
      if (e.dataTransfer.files && e.dataTransfer.files[0]) {
        selectValidatedFile(e.dataTransfer.files[0]);
      }
    },
    [selectValidatedFile],
  );

  // [UPLOAD-01]: Reset native input value immediately on selection so re-selecting same file works
  const handleChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const picked = e.target.files?.[0];
    e.target.value = '';
    if (picked) {
      selectValidatedFile(picked);
    }
  };

  const handleClearSelectedFile = (e: React.MouseEvent<HTMLButtonElement>) => {
    e.stopPropagation();
    if (fileInputRef.current) {
      fileInputRef.current.value = '';
    }
    setFile(null);
    setError(null);
  };

  const handleUpload = async () => {
    if (!file) return;

    // Client-side empty-file pre-check
    if (file.size <= 0) {
      setError(getEmptyFileError());
      return;
    }

    // Client-side file size pre-check against current plan quota
    if (!sizeUnlimited && file.size > maxBytes) {
      const msg = getOversizedFileError(file.size);
      setError(msg);
      // [UPLOAD-02]: Only open UpgradeModal when a higher plan tier exists (never for Ultra!)
      if (!isUltra && planTier !== 'ultra') {
        setUpgradeReason({
          title:
            lang === 'vi'
              ? `Tài liệu vượt quá dung lượng gói ${planTier.toUpperCase()} (${quota.max_file_size_mb} MB)`
              : 'File Exceeds Plan Size Limit',
          description: msg,
          feature:
            lang === 'vi' ? 'Tải tệp lớn đến 100 MB' : 'Files Up to 100 MB',
        });
        setUpgradeModalOpen(true);
      }
      return;
    }

    // Client-side monthly upload quota pre-check
    if (!quotaView.uploadsUnlimited && quota.monthly_uploads_remaining <= 0) {
      const msg =
        isUltra || planTier === 'ultra'
          ? lang === 'vi'
            ? `Bạn đã sử dụng hết hạn mức ${quota.monthly_uploads_limit} lượt kiểm tra/tháng của gói Ultra trong chu kỳ này.`
            : `You have reached the monthly limit of ${quota.monthly_uploads_limit} checks on the Ultra plan for this billing cycle.`
          : lang === 'vi'
            ? `Bạn đã sử dụng hết hạn mức ${quota.monthly_uploads_limit} lượt kiểm tra/tháng của gói ${planTier.toUpperCase()}. Vui lòng nâng cấp lên gói Pro (50 bài/tháng) hoặc Ultra (1.000 bài/tháng).`
            : `You have reached the monthly limit of ${quota.monthly_uploads_limit} checks on the ${planTier.toUpperCase()} plan. Upgrade to Pro (50 checks/mo) or Ultra (1,000 checks/mo).`;
      setError(msg);
      if (!isUltra && planTier !== 'ultra') {
        setUpgradeReason({
          title:
            lang === 'vi'
              ? 'Đã hết lượt kiểm tra trong tháng'
              : 'Monthly Check Limit Reached',
          description: msg,
          feature:
            lang === 'vi'
              ? '50–1.000 lượt kiểm tra mỗi tháng'
              : '50–1,000 Monthly Checks',
        });
        setUpgradeModalOpen(true);
      }
      return;
    }

    setUploading(true);
    setError(null);
    try {
      const response = await startSingleUpload(file, selectedClassId);
      persistEssayFilename(response.essay_id, file.name);
      if (isMountedRef.current) {
        navigate(`/verification/processing/${response.essay_id}`);
      }
    } catch (e) {
      if (!isMountedRef.current) return;
      const rawErrMsg = e instanceof Error ? e.message : '';
      const friendlyErr = formatUserError(e, lang, t('upload.uploadFailed'));
      setError(friendlyErr);
      setUploading(false);
      if (
        !isUltra &&
        planTier !== 'ultra' &&
        (rawErrMsg.includes('402') ||
          rawErrMsg.includes('413') ||
          rawErrMsg.toLowerCase().includes('quota') ||
          rawErrMsg.toLowerCase().includes('limit') ||
          rawErrMsg.toLowerCase().includes('upgrade'))
      ) {
        setUpgradeReason({
          title:
            lang === 'vi'
              ? 'Đã chạm giới hạn gói cước hiện tại'
              : 'Plan Limit Reached',
          description: friendlyErr,
          feature:
            lang === 'vi'
              ? 'Nâng giới hạn tải bài & số trang'
              : 'Higher Upload & Page Limits',
        });
        setUpgradeModalOpen(true);
      }
    }
  };

  // Automatically restore the live 8-step ProcessingPage UI when user clicks
  // "Kiểm Tra Mới" (/upload) while an essay is actively queued/processing in background,
  // unless they explicitly clicked "Check Another File" (?new=1).
  if (
    !forceNewUpload &&
    isSingleCheckInFlight &&
    activeSingleCheck?.essayId != null &&
    location.pathname === '/upload'
  ) {
    return (
      <Navigate
        to={`/verification/processing/${activeSingleCheck.essayId}`}
        replace
      />
    );
  }

  const isUploadingInBackground =
    !forceNewUpload &&
    activeSingleCheck?.status === 'uploading' &&
    activeSingleCheck.essayId == null;
  const effectiveUploading = uploading || isUploadingInBackground;
  const isBlockedWithoutUpgrade =
    fileValidationIssue === 'empty' ||
    (fileValidationIssue === 'oversized' && (isUltra || planTier === 'ultra'));

  return (
    <div className="citra-cq-page-narrow w-full max-w-4xl mx-auto space-y-6 pb-8 transition-[max-width] duration-300">
      {/* Live banner when HTTP upload is still in-flight after switching tabs */}
      {isUploadingInBackground && activeSingleCheck && (
        <div
          data-testid="uploading-in-background-banner"
          className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-slate-50/90 dark:bg-slate-900/70 p-4 flex items-center gap-3 text-xs text-slate-900 dark:text-slate-200 shadow-sm"
        >
          <Loader2 className="h-5 w-5 text-slate-700 dark:text-slate-300 animate-spin shrink-0" />
          <div className="min-w-0 flex-1">
            <p className="font-semibold truncate">
              {t('upload.uploadingInBackground', {
                filename: activeSingleCheck.filename,
              })}
            </p>
          </div>
        </div>
      )}

      {/* Live banner when user clicked "Check Another File" (?new=1) while a check is still running */}
      {forceNewUpload &&
        isSingleCheckInFlight &&
        activeSingleCheck?.essayId != null && (
          <div
            data-testid="active-single-check-banner"
            className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-slate-50/90 dark:bg-slate-900/70 p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs text-slate-900 dark:text-slate-200 shadow-sm"
          >
            <div className="flex items-start gap-3 min-w-0">
              <Loader2 className="h-5 w-5 text-slate-700 dark:text-slate-300 animate-spin shrink-0 mt-0.5" />
              <div className="min-w-0">
                <div className="flex items-center gap-2 flex-wrap">
                  <p className="font-sans font-semibold text-sm">
                    {t('upload.activeBackgroundTitle')}
                  </p>
                  <Badge variant="secondary" className="font-mono text-[10px]">
                    {activeSingleCheck.progress}%
                  </Badge>
                  {activeSingleCheck.status === 'queued' && (
                    <Badge
                      data-testid="active-single-queue-badge"
                      variant="outline"
                      className="font-mono text-[10px] bg-amber-100/80 text-amber-800 border-amber-300 dark:bg-amber-950/60 dark:text-amber-300 dark:border-amber-800"
                    >
                      {activeSingleCheck.queuePosition != null
                        ? `#${activeSingleCheck.queuePosition}`
                        : lang === 'vi'
                          ? 'Đang xếp hàng'
                          : 'Queued'}
                    </Badge>
                  )}
                </div>
                <p className="mt-0.5 text-slate-600 dark:text-slate-300 break-words [overflow-wrap:anywhere]">
                  {t('upload.activeBackgroundDesc', {
                    filename: activeSingleCheck.filename,
                  })}
                </p>
              </div>
            </div>

            <Button
              asChild
              size="sm"
              className="h-9 rounded-xl bg-primary hover:bg-primary-hover text-primary-foreground font-semibold shrink-0 w-full sm:w-auto"
            >
              <Link
                to={`/verification/processing/${activeSingleCheck.essayId}`}
              >
                <span>{t('upload.viewLiveProgress')}</span>
                <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            </Button>
          </div>
        )}

      {/* Recent background check completed / failed notice so user knows their prior file finished */}
      {!isSingleCheckInFlight &&
        activeSingleCheck &&
        !activeSingleCheck.acknowledged &&
        (activeSingleCheck.status === 'completed' ||
          activeSingleCheck.status === 'failed') && (
          <div
            data-testid="recent-single-check-banner"
            className={`rounded-2xl border p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3 shadow-sm ${
              activeSingleCheck.status === 'completed'
                ? 'border-emerald-200 dark:border-emerald-800/80 bg-emerald-50/85 dark:bg-emerald-950/35 text-emerald-950 dark:text-emerald-200'
                : 'border-red-200 dark:border-red-900/70 bg-red-50/85 dark:bg-red-950/35 text-red-950 dark:text-red-200'
            }`}
          >
            <div className="flex items-start gap-3 min-w-0">
              {activeSingleCheck.status === 'completed' ? (
                <CheckCircle2 className="h-5 w-5 text-emerald-700 dark:text-emerald-400 shrink-0 mt-0.5" />
              ) : (
                <AlertCircle className="h-5 w-5 text-red-600 dark:text-red-400 shrink-0 mt-0.5" />
              )}
              <div className="min-w-0">
                <div className="flex items-center gap-2 flex-wrap">
                  <p className="font-sans font-semibold text-sm break-words [overflow-wrap:anywhere]">
                    {activeSingleCheck.status === 'completed'
                      ? t('upload.recentCompletedTitle', {
                          filename: activeSingleCheck.filename,
                        })
                      : t('upload.recentFailedTitle', {
                          filename: activeSingleCheck.filename,
                        })}
                  </p>
                  {activeSingleCheck.status === 'failed' &&
                    activeSingleCheck.quotaCharged === false && (
                      <span
                        data-testid="recent-single-refund-badge"
                        className="inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-medium bg-emerald-50 text-emerald-700 border border-emerald-200 dark:bg-emerald-950/60 dark:text-emerald-300 dark:border-emerald-800/70"
                      >
                        {lang === 'vi' ? 'Đã hoàn lượt' : 'Credit Refunded'}
                      </span>
                    )}
                </div>
                <p className="text-xs opacity-90 mt-0.5 break-words [overflow-wrap:anywhere]">
                  {activeSingleCheck.status === 'completed'
                    ? t('upload.recentCompletedDesc')
                    : formatUserError(
                        activeSingleCheck.error,
                        lang,
                        t('upload.uploadFailed'),
                      )}
                </p>
              </div>
            </div>

            <div className="flex items-center gap-2 shrink-0 w-full sm:w-auto">
              {activeSingleCheck.essayId != null && (
                <Button
                  asChild
                  size="sm"
                  className={`h-9 rounded-xl font-semibold flex-1 sm:flex-initial ${
                    activeSingleCheck.status === 'completed'
                      ? 'bg-emerald-700 hover:bg-emerald-800 text-white'
                      : 'bg-red-600 hover:bg-red-700 text-white'
                  }`}
                >
                  <Link
                    to={
                      activeSingleCheck.status === 'completed'
                        ? `/verification/report/${activeSingleCheck.essayId}`
                        : `/verification/processing/${activeSingleCheck.essayId}`
                    }
                    onClick={() =>
                      acknowledgeSingleCheck(
                        activeSingleCheck.essayId ?? undefined,
                      )
                    }
                  >
                    <span>
                      {activeSingleCheck.status === 'completed'
                        ? t('upload.openReport')
                        : lang === 'vi'
                          ? 'Xem chi tiết & Thử lại'
                          : 'View Error & Retry'}
                    </span>
                    <ArrowRight className="h-3.5 w-3.5" />
                  </Link>
                </Button>
              )}
              <button
                type="button"
                aria-label={t('upload.dismissNotice')}
                onClick={() => acknowledgeSingleCheck()}
                className="p-2 rounded-xl hover:bg-black/5 dark:hover:bg-white/10 transition-colors shrink-0 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
          </div>
        )}

      {/* Page Header Banner */}
      <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 p-5 sm:p-6 shadow-sm flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="space-y-1.5 min-w-0">
          <h1 className="font-solva-serif text-2xl sm:text-3xl font-light tracking-tight text-slate-900 dark:text-slate-100">
            {t('upload.title')}
          </h1>
          <p className="text-sm text-slate-600 dark:text-slate-400">
            {lang === 'vi'
              ? 'Tải lên bài viết PDF, Word (.docx) hoặc tệp danh mục (.bib, .ris) để kiểm tra trích dẫn.'
              : 'Upload your PDF, Word (.docx), or reference file (.bib, .ris) to check citations and references.'}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 shrink-0">
          <Button
            asChild
            variant="outline"
            size="sm"
            className="h-10 rounded-xl font-medium whitespace-nowrap"
          >
            <Link to="/sandbox" data-testid="upload-open-sandbox-link">
              <Sparkles className="h-4 w-4 text-slate-700 dark:text-slate-300" />
              <span>{t('nav.liveSandbox')}</span>
            </Link>
          </Button>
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
        </div>
      </div>

      {/* Subscription Plan Quota & Limits Strip (mobile-safe without dangling dot) */}
      <div
        className="rounded-2xl bg-gradient-to-r from-slate-50 via-white to-slate-50/70 dark:from-slate-900 dark:via-slate-900 dark:to-slate-900 border border-slate-200/90 dark:border-slate-800 px-4 py-3.5 shadow-sm flex flex-col sm:flex-row sm:items-center justify-between gap-3"
        data-testid="upload-quota-banner"
      >
        <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1.5 text-xs">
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
          <span className="font-mono font-semibold text-slate-800 dark:text-slate-200 whitespace-nowrap">
            {lang === 'vi'
              ? `Lượt kiểm tra tháng: ${quotaView.usage}`
              : `Monthly Checks: ${quotaView.usage}`}
          </span>
          <span
            className="hidden sm:inline text-slate-400"
            aria-hidden="true"
          >
            ·
          </span>
          <span className="text-slate-600 dark:text-slate-400 font-mono whitespace-nowrap">
            {fileAndPageLimitSummary}
          </span>
        </div>

        {isBasic && (
          <button
            type="button"
            data-testid="upload-open-upgrade-modal-btn"
            onClick={() => {
              setUpgradeReason({
                title:
                  lang === 'vi'
                    ? 'Nâng cấp lên CITRA Pro hoặc Ultra'
                    : 'Upgrade to CITRA Pro or Ultra',
              });
              setUpgradeModalOpen(true);
            }}
            className="inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-xl bg-primary hover:bg-primary-hover text-primary-foreground text-xs font-semibold transition-colors shrink-0 cursor-pointer whitespace-nowrap focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring"
          >
            <Sparkles className="h-3.5 w-3.5" />
            <span>
              {lang === 'vi'
                ? 'Mở khóa 50 bài/tháng & 100 trang'
                : 'Unlock 50 docs/mo & 100 pages'}
            </span>
          </button>
        )}
      </div>

      {/* Main Upload Dropzone Card */}
      <Card className="p-0 overflow-hidden rounded-2xl border border-slate-200/90 dark:border-slate-800 bg-white dark:bg-slate-900 shadow-sm">
        {/* Clean Card Header Bar */}
        <div className="px-4 sm:px-6 py-3.5 bg-slate-50/80 dark:bg-slate-900/90 border-b border-slate-200/80 dark:border-slate-800 flex flex-wrap items-center justify-between gap-2.5">
          <h2 className="font-sans text-sm font-semibold text-slate-800 dark:text-slate-200">
            {lang === 'vi'
              ? 'Tải lên tài liệu cần kiểm tra'
              : 'Upload Document to Check'}
          </h2>
          <div className="flex flex-wrap items-center gap-2">
            <Badge
              variant="outline"
              className="font-mono text-[10px] whitespace-nowrap shrink-0 bg-slate-100/80 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border-slate-200 dark:border-slate-700"
            >
              PDF · DOCX · BIB · RIS
            </Badge>
            <Badge
              variant="outline"
              className="font-mono text-[11px] whitespace-nowrap shrink-0 bg-white dark:bg-slate-950 text-slate-600 dark:text-slate-400"
            >
              {sizeUnlimited
                ? lang === 'vi'
                  ? 'Không giới hạn dung lượng'
                  : 'Unlimited size'
                : lang === 'vi'
                  ? `Tối đa ${quota.max_file_size_mb} MB`
                  : `Up to ${quota.max_file_size_mb} MB`}
            </Badge>
          </div>
        </div>

        <div className="p-4 sm:p-8">
          {/* Class Enrollment & Assignment Bar (hidden for teachers/admins without enrolled classes) */}
          {(enrolledClasses.length > 0 || isUser) && (
            <div className="mb-5 p-3.5 rounded-2xl bg-slate-50/90 dark:bg-slate-950/60 border border-slate-200/80 dark:border-slate-800 flex flex-col md:flex-row md:items-center justify-between gap-3">
              <div className="flex items-center gap-2.5 min-w-0">
                <div className="p-2 rounded-xl bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border border-slate-200/80 dark:border-slate-700 shrink-0">
                  <GraduationCap className="h-4 w-4" />
                </div>
                <div className="min-w-0">
                  <p className="text-xs font-semibold text-slate-900 dark:text-white">
                    {lang === 'vi'
                      ? 'Nộp bài vào lớp học (Tùy chọn)'
                      : 'Submit to a Class (Optional)'}
                  </p>
                  <p className="text-[11px] text-slate-500 dark:text-slate-400 leading-relaxed">
                    {lang === 'vi'
                      ? 'Chọn lớp đã tham gia hoặc nhập mã lớp từ giảng viên'
                      : 'Select an enrolled class or enter a join code from your instructor'}
                  </p>
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-2 w-full md:w-auto min-w-0">
                {enrolledClasses.length > 0 && (
                  <select
                    aria-label={
                      lang === 'vi' ? 'Chọn lớp học' : 'Select enrolled class'
                    }
                    data-testid="upload-class-select"
                    value={selectedClassId ?? ''}
                    onChange={(e) =>
                      setSelectedClassId(
                        e.target.value ? Number(e.target.value) : null,
                      )
                    }
                    className="h-9 px-3 rounded-xl text-xs font-mono w-full sm:w-auto max-w-full truncate bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 text-slate-800 dark:text-slate-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring"
                  >
                    <option value="">
                      {lang === 'vi'
                        ? '— Kiểm tra cá nhân —'
                        : '— Personal Check —'}
                    </option>
                    {enrolledClasses.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.name.length > 36
                          ? `${c.name.slice(0, 35)}…`
                          : c.name}{' '}
                        {c.join_code ? `(${c.join_code})` : ''}
                      </option>
                    ))}
                  </select>
                )}

                {isUser && (
                  <div className="flex items-center gap-1.5 w-full sm:w-auto">
                    <div className="relative flex-1 sm:flex-initial min-w-0">
                      <label htmlFor="join-class-code-input" className="sr-only">
                        {lang === 'vi' ? 'Mã tham gia lớp học' : 'Class join code'}
                      </label>
                      <KeyRound
                        data-testid="join-class-key-icon"
                        className="h-3.5 w-3.5 text-slate-400 absolute left-2.5 top-1/2 -translate-y-1/2 z-10 pointer-events-none"
                        aria-hidden="true"
                      />
                      <input
                        id="join-class-code-input"
                        type="text"
                        data-testid="join-class-code-input"
                        aria-label={
                          lang === 'vi' ? 'Mã tham gia lớp học' : 'Class join code'
                        }
                        value={joinCodeInput}
                        onChange={(e) => {
                          setJoinCodeInput(e.target.value.toUpperCase());
                          if (joinCodeError) clearJoinCodeError();
                        }}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter') {
                            e.preventDefault();
                            if (joinCodeInput.trim() && !joiningClass) {
                              void handleJoinClass();
                            }
                          }
                        }}
                        placeholder="CITRA-XXXX"
                        maxLength={16}
                        className={`relative z-0 h-9 w-full sm:w-32 pl-8 pr-2.5 rounded-xl text-xs font-mono uppercase bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 text-slate-800 dark:text-slate-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring ${
                          joinCodeError ? 'border-rose-500 is-error' : ''
                        } ${joinCodeShaking ? 'is-shaking' : ''}`}
                      />
                    </div>
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      data-testid="join-class-submit-btn"
                      disabled={!joinCodeInput.trim() || joiningClass}
                      onClick={handleJoinClass}
                      className="h-9 rounded-xl text-xs font-semibold whitespace-nowrap shrink-0"
                    >
                      {joiningClass ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      ) : lang === 'vi' ? (
                        'Tham gia lớp'
                      ) : (
                        'Join Class'
                      )}
                    </Button>
                  </div>
                )}
              </div>
            </div>
          )}

          {/* Interactive Dropzone */}
          <div
            data-testid="upload-dropzone"
            data-drag-active={dragActive ? 'true' : 'false'}
            onDragEnter={handleDrag}
            onDragLeave={handleDrag}
            onDragOver={handleDrag}
            onDrop={handleDrop}
            className={`
              relative border-2 border-dashed rounded-2xl p-6 sm:p-12 text-center transition-[background-color,border-color,transform] duration-200 cursor-pointer focus-within:ring-2 focus-within:ring-focus-ring
              ${
                dragActive
                  ? 'border-primary bg-slate-100/80 dark:bg-slate-800/60 scale-[1.01] shadow-inner'
                  : file && fileValidationIssue
                    ? 'border-rose-400/90 bg-rose-50/40 dark:bg-rose-950/20'
                    : file
                      ? 'border-emerald-500/80 bg-emerald-50/40 dark:bg-emerald-950/25'
                      : 'border-slate-300 dark:border-slate-700 hover:border-slate-500 dark:hover:border-slate-500 bg-slate-50/60 dark:bg-slate-950/60 hover:bg-slate-100/50 dark:hover:bg-slate-900'
              }
            `}
          >
            <label htmlFor="upload-file-input" className="sr-only">
              {lang === 'vi'
                ? 'Chọn tệp PDF, Word (.docx), BibTeX (.bib) hoặc RIS (.ris) để kiểm chứng'
                : 'Choose a PDF, Word (.docx), BibTeX (.bib), or RIS (.ris) file to verify'}
            </label>
            <input
              ref={fileInputRef}
              id="upload-file-input"
              type="file"
              accept={Object.values(ACCEPTED_MIME).flat().join(',')}
              aria-label={
                lang === 'vi'
                  ? 'Chọn tệp PDF, Word (.docx), BibTeX (.bib) hoặc RIS (.ris)'
                  : 'Choose a PDF, Word (.docx), BibTeX (.bib), or RIS (.ris) file'
              }
              onChange={handleChange}
              className="absolute inset-0 w-full h-full opacity-0 cursor-pointer"
            />

            <CardResize>
              {file ? (
                /* File selected state — shows immediate error badge when empty or oversized ([UPLOAD-06]) */
                <div
                  className={`flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3 sm:gap-4 max-w-xl w-full mx-auto bg-white dark:bg-slate-900 p-3.5 sm:p-4 rounded-2xl border shadow-sm overflow-hidden ${
                    fileValidationIssue
                      ? 'border-rose-300 dark:border-rose-800/80'
                      : 'border-emerald-200 dark:border-emerald-800/80'
                  }`}
                >
                  <div className="flex items-center gap-3 min-w-0 w-full sm:w-auto sm:flex-1">
                    <FileFormatIcon filename={file.name} size="lg" />
                    <div className="text-left min-w-0 flex-1">
                      <div className="flex items-center gap-2 min-w-0">
                        <p
                          className="font-sans font-semibold text-sm sm:text-base text-slate-900 dark:text-white truncate min-w-0 flex-1"
                          title={file.name}
                        >
                          {file.name}
                        </p>
                        {fileValidationIssue ? (
                          <span
                            data-testid="upload-file-invalid-badge"
                            className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold bg-rose-50 text-rose-700 dark:bg-rose-950 dark:text-rose-300 border border-rose-200 dark:border-rose-800 shrink-0 whitespace-nowrap"
                          >
                            <AlertCircle className="h-3 w-3" />
                            <span>
                              {fileValidationIssue === 'empty'
                                ? lang === 'vi'
                                  ? 'Tệp rỗng'
                                  : 'Empty file'
                                : lang === 'vi'
                                  ? 'Vượt dung lượng'
                                  : 'File too large'}
                            </span>
                          </span>
                        ) : (
                          <span
                            data-testid="upload-file-ready-badge"
                            className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold bg-emerald-50 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-800 shrink-0 whitespace-nowrap"
                          >
                            <SuccessCheck size={12} strokeWidth={2.5} />
                            <span>{lang === 'vi' ? 'Sẵn sàng' : 'Ready'}</span>
                          </span>
                        )}
                      </div>
                      <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5 truncate">
                        {formatUploadFileSize(file.size)} ·{' '}
                        {formatFriendlyDocumentType(file.name, lang)}
                      </p>
                    </div>
                  </div>
                  <button
                    type="button"
                    data-testid="upload-remove-file-btn"
                    onClick={handleClearSelectedFile}
                    aria-label={
                      lang === 'vi' ? 'Bỏ chọn tệp' : 'Remove selected file'
                    }
                    className="relative z-10 shrink-0 p-2 rounded-xl text-slate-400 hover:text-red-600 hover:bg-red-50 dark:hover:bg-red-950/50 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring"
                  >
                    <X className="h-5 w-5" />
                  </button>
                </div>
              ) : (
                /* Dropzone default state */
                <div className="max-w-lg mx-auto">
                  <AvatarGroupHover className="flex items-center justify-center gap-2.5 mb-4">
                    <FileFormatIcon format="pdf" size="md" />
                    <FileFormatIcon format="docx" size="md" />
                    <div className="w-14 h-14 rounded-2xl bg-slate-100 dark:bg-slate-800 border border-slate-200/80 dark:border-slate-700 flex items-center justify-center shadow-sm">
                      <Upload className="h-6 w-6 text-slate-800 dark:text-slate-200" />
                    </div>
                    <FileFormatIcon format="bib" size="md" />
                    <FileFormatIcon format="ris" size="md" />
                  </AvatarGroupHover>
                  <p className="font-sans text-lg sm:text-xl font-semibold text-slate-900 dark:text-white mb-1.5">
                    {lang === 'vi'
                      ? 'Kéo thả tệp PDF hoặc Word (.docx) vào đây'
                      : 'Drop your PDF or Word (.docx) file here'}
                  </p>
                  <p className="text-xs text-slate-500 dark:text-slate-400 mb-4">
                    {lang === 'vi'
                      ? 'Hỗ trợ .pdf, .docx, danh mục .bib/.ris và các chuẩn trích dẫn APA, IEEE, MLA, Harvard…'
                      : 'Supports .pdf, .docx, .bib/.ris reference files and APA, IEEE, MLA, Harvard styles'}
                  </p>
                  <span className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 text-xs font-semibold text-slate-800 dark:text-slate-200 shadow-sm">
                    {t('upload.orBrowse')}
                  </span>
                </div>
              )}
            </CardResize>
          </div>

          {/* Error message */}
          {error && (
            <Alert
              variant="destructive"
              data-testid="upload-error-alert"
              className="mt-4 rounded-xl"
            >
              <AlertCircle className="h-4 w-4" />
              <AlertDescription>{error}</AlertDescription>
            </Alert>
          )}

          {/* Concise calm privacy reassurance (DLCN-02) */}
          <div
            data-testid="upload-privacy-notice"
            className="mt-4 rounded-xl border border-slate-200/80 dark:border-slate-800 bg-slate-50/70 dark:bg-slate-950/50 px-3.5 py-2.5 flex items-center gap-2.5 text-xs text-slate-600 dark:text-slate-400 leading-relaxed"
          >
            <ShieldCheck className="h-4 w-4 text-emerald-700 dark:text-emerald-400 shrink-0" />
            <p className="min-w-0">
              {lang === 'vi'
                ? 'CITRA chỉ đối chiếu thông tin tài liệu tham khảo qua các thư viện học thuật uy tín (như Crossref, OpenAlex) và bảo mật nội dung bài viết của bạn. '
                : 'CITRA only checks reference details across trusted scholarly libraries (such as Crossref and OpenAlex) and keeps your document private. '}
              <Link
                to="/privacy#third-parties"
                className="inline-flex items-center gap-0.5 font-medium text-slate-800 dark:text-slate-200 underline underline-offset-4 hover:opacity-80 transition-opacity whitespace-nowrap"
              >
                <span>{lang === 'vi' ? 'Chính sách bảo mật' : 'Privacy Policy'}</span>
                <ArrowRight className="h-3 w-3" />
              </Link>
            </p>
          </div>

          {/* Action Bar */}
          <div className="mt-6 pt-5 border-t border-slate-200/80 dark:border-slate-800 flex flex-col sm:flex-row items-center sm:justify-end gap-4">
            <Button
              size="lg"
              onClick={handleUpload}
              disabled={!file || effectiveUploading || isBlockedWithoutUpgrade}
              className="w-full sm:w-auto shrink-0 whitespace-nowrap h-11 px-7 rounded-xl bg-primary hover:bg-primary-hover text-primary-foreground font-semibold shadow-md disabled:opacity-50 btn-shimmer"
            >
              {effectiveUploading ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  <TextStatesSwap text={t('upload.uploading')} />
                </>
              ) : (
                <>
                  <TextStatesSwap text={t('upload.startVerification')} />
                  <ArrowRight className="h-4 w-4" />
                </>
              )}
            </Button>
          </div>
        </div>
      </Card>

      <UpgradeModal
        open={upgradeModalOpen}
        onOpenChange={setUpgradeModalOpen}
        reasonTitle={upgradeReason.title}
        reasonDescription={upgradeReason.description}
        featureName={upgradeReason.feature}
      />
    </div>
  );
}
