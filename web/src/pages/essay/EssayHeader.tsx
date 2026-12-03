import { useState, useEffect, useLayoutEffect, useRef } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import {
  ArrowLeft,
  Download,
  ShieldCheck,
  Lock,
  Sparkles,
  Loader2,
  Share2,
  ExternalLink,
  Check,
  ChevronDown,
  Copy,
  Trash2,
  X,
  Clock,
} from 'lucide-react';
import {
  api,
  type EssayShareLinkResponse,
  type EssayShareStatusResponse,
} from '@/api/client';
import { IconSwap, TextMorph } from '@/components/ui/transitions';
import { useExitPresence } from '@/hooks/useExitPresence';
import { useRole } from '@/hooks/useRole';
import { UpgradeModal } from '@/components/UpgradeModal';
import { BibliographyRemediationModal } from '@/components/BibliographyRemediationModal';
import { FileFormatIcon } from '@/components/FileFormatIcon';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { useToast } from '@/contexts/ToastContext';
import { copyTextToClipboard } from '@/lib/clipboard';
import { isDocxFilename, type ExportFormat } from '@/lib/fileKind';
import { formatLocalizedDateTime, formatUserError } from '@/lib/academicTaxonomy';

/* ============================================================
   EssayHeader — Compact Editorial Document Topbar
   Single-purpose Zone 1: Contextual Back + Document Identity
   + Primary Fix CTA + Share Management + Accessible Export Menu
   ============================================================ */

export interface EssayHeaderProps {
  essayId: number;
  filename: string;
  numPages: number;
  numCitations: number;
  numReferences?: number;
  styleName?: string;
  onOpenRemediation?: () => void;
  disableRemediation?: boolean;
  remediationDisabledReason?: string;
}

interface ReportReturnLocationState {
  returnTo?: string;
  returnLabel?: string;
}

function resolveSafeReturnTarget(state: unknown, isVi: boolean): {
  to: string;
  label: string;
} {
  const navState =
    state && typeof state === 'object' ? (state as ReportReturnLocationState) : null;
  const rawTo = typeof navState?.returnTo === 'string' ? navState.returnTo.trim() : '';
  const isSafeInternal =
    rawTo.startsWith('/') &&
    !rawTo.startsWith('//') &&
    !/^\/verification\/processing\b/i.test(rawTo);
  const rawLabel =
    typeof navState?.returnLabel === 'string' ? navState.returnLabel.trim() : '';
  return {
    to: isSafeInternal ? rawTo : '/history',
    label: rawLabel || (isVi ? 'Quay lại' : 'Back'),
  };
}

export function EssayHeader({
  essayId,
  filename,
  numPages,
  numCitations,
  numReferences,
  styleName,
  onOpenRemediation,
  disableRemediation = false,
  remediationDisabledReason,
}: EssayHeaderProps) {
  const { t, i18n } = useTranslation();
  const location = useLocation();
  const { has, quota } = useRole();
  const toast = useToast();
  const [upgradeOpen, setUpgradeOpen] = useState(false);
  const [lockedFormat, setLockedFormat] = useState<string>('PDF');
  const [remediationOpen, setRemediationOpen] = useState(false);
  const [exportMenuOpen, setExportMenuOpen] = useState(false);
  const [sharePopoverOpen, setSharePopoverOpen] = useState(false);
  const [shareStatus, setShareStatus] = useState<EssayShareStatusResponse | null>(null);
  const [shareStatusLoading, setShareStatusLoading] = useState(false);
  const [shareStatusFailed, setShareStatusFailed] = useState(false);
  const [copiedShareLink, setCopiedShareLink] = useState(false);
  const [busy, setBusy] = useState<ExportFormat | 'healed' | 'share' | 'revoke' | null>(null);
  const [shareInfo, setShareInfo] = useState<EssayShareLinkResponse | null>(null);
  const exportMenuRef = useRef<HTMLDivElement | null>(null);
  const exportTriggerRef = useRef<HTMLButtonElement | null>(null);
  const exportMenuPanelRef = useRef<HTMLDivElement | null>(null);
  const sharePopoverContainerRef = useRef<HTMLDivElement | null>(null);
  const shareTriggerRef = useRef<HTMLButtonElement | null>(null);
  const lang = i18n.language?.startsWith('vi') ? 'vi' : 'en';
  const isVi = lang === 'vi';

  const { mounted: sharePopoverMounted, phase: sharePopoverPhase } = useExitPresence(
    sharePopoverOpen,
    140,
  );

  const returnTarget = resolveSafeReturnTarget(location.state, isVi);

  const allowedFormats = new Set<string>(
    (quota?.allowed_export_formats ?? []).map((f) => f.toLowerCase()),
  );
  const canExport = (fmt: ExportFormat) => allowedFormats.has(fmt);
  const canExportHealed = canExport('docx');
  const canUseRemediation = has('view_logic_trace');
  const isDocxSource = isDocxFilename(filename);
  const isRemediationDisabled =
    Boolean(disableRemediation) ||
    (numCitations === 0 && (numReferences === undefined || numReferences === 0));
  const disabledRemediationHint =
    remediationDisabledReason ||
    (isVi
      ? 'Không có trích dẫn nào để sửa hoặc chuẩn hóa'
      : 'No citations extracted to fix or format');

  const exportMenuId = `essay-export-menu-${essayId}`;
  const sharePopoverId = `essay-share-popover-${essayId}`;

  // Apply native `inert` when Export dropdown is closed so Tab / Cmd+F / clicks never leak ([MOTION-06])
  useLayoutEffect(() => {
    const panel = exportMenuPanelRef.current;
    if (!panel) return;
    if (!exportMenuOpen) {
      panel.setAttribute('inert', '');
    } else {
      panel.removeAttribute('inert');
    }
  }, [exportMenuOpen]);

  useEffect(() => {
    if (!exportMenuOpen) return;
    const handlePointerDown = (e: MouseEvent) => {
      if (exportMenuRef.current && !exportMenuRef.current.contains(e.target as Node)) {
        setExportMenuOpen(false);
      }
    };
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        setExportMenuOpen(false);
        exportTriggerRef.current?.focus();
        return;
      }
      if (!exportMenuPanelRef.current) return;
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp' || e.key === 'Home' || e.key === 'End') {
        const items = Array.from(
          exportMenuPanelRef.current.querySelectorAll<HTMLButtonElement>(
            '[role="menuitem"]:not(:disabled)',
          ),
        );
        if (items.length === 0) return;
        e.preventDefault();
        const activeIdx = items.findIndex((el) => el === document.activeElement);
        let nextIdx = 0;
        if (e.key === 'ArrowDown') {
          nextIdx = activeIdx >= 0 ? (activeIdx + 1) % items.length : 0;
        } else if (e.key === 'ArrowUp') {
          nextIdx = activeIdx >= 0 ? (activeIdx - 1 + items.length) % items.length : items.length - 1;
        } else if (e.key === 'End') {
          nextIdx = items.length - 1;
        }
        items[nextIdx]?.focus();
      }
    };
    document.addEventListener('mousedown', handlePointerDown);
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('mousedown', handlePointerDown);
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [exportMenuOpen]);

  // Share popover dismiss + lazy status fetch ([SHARE-02], [SEAM-03])
  useEffect(() => {
    if (!sharePopoverOpen) return;
    let active = true;
    setShareStatusLoading(true);
    setShareStatusFailed(false);
    if (typeof api.getShareStatus === 'function') {
      api
        .getShareStatus(essayId)
        .then((res) => {
          if (active) setShareStatus(res);
        })
        .catch(() => {
          if (active) setShareStatusFailed(true);
        })
        .finally(() => {
          if (active) setShareStatusLoading(false);
        });
    } else {
      setShareStatusLoading(false);
    }

    const handlePointerDown = (e: MouseEvent) => {
      if (
        sharePopoverContainerRef.current &&
        !sharePopoverContainerRef.current.contains(e.target as Node)
      ) {
        setSharePopoverOpen(false);
      }
    };
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        setSharePopoverOpen(false);
        shareTriggerRef.current?.focus();
      }
    };
    document.addEventListener('mousedown', handlePointerDown);
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      active = false;
      document.removeEventListener('mousedown', handlePointerDown);
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [sharePopoverOpen, essayId]);

  const openUpgrade = (label: string) => {
    setExportMenuOpen(false);
    setLockedFormat(label);
    setUpgradeOpen(true);
  };

  const handleRemediationClick = () => {
    if (isRemediationDisabled) return;
    if (!canUseRemediation) {
      openUpgrade(
        isVi
          ? 'Sửa & Chuẩn hóa Danh mục Tài liệu Tham khảo'
          : 'Fix & Format Citations',
      );
      return;
    }
    if (onOpenRemediation) {
      onOpenRemediation();
    } else {
      setRemediationOpen(true);
    }
  };

  const runDownload = async (
    key: ExportFormat | 'healed',
    label: string,
    fn: () => Promise<void>,
  ) => {
    if (busy) return;
    setBusy(key);
    try {
      await fn();
      setExportMenuOpen(false);
      toast.success(
        isVi ? `Đã tải báo cáo (${label})` : `Downloaded ${label} report`,
        filename,
      );
    } catch (err) {
      const friendly = formatUserError(
        err,
        lang,
        t('essay.export.failedMessage', { format: label }),
      );
      toast.error(t('essay.export.failedTitle'), friendly);
    } finally {
      setBusy(null);
    }
  };

  const handleDownload = (fmt: ExportFormat) => {
    const label = fmt.toUpperCase();
    if (!canExport(fmt)) {
      openUpgrade(label);
      return;
    }
    void runDownload(fmt, label, () => api.downloadReportFile(essayId, fmt, filename));
  };

  const handleDownloadHealedDocx = () => {
    const healedLabel = isDocxSource
      ? isVi
        ? 'Bản Word gợi ý sửa (.docx)'
        : 'Word with Suggestions (.docx)'
      : isVi
        ? 'Danh mục Word đã chuẩn hóa (.docx)'
        : 'Updated Bibliography (.docx)';
    if (!canExportHealed) {
      openUpgrade(healedLabel);
      return;
    }
    const healedStyle = /ieee/i.test(styleName ?? '')
      ? 'ieee'
      : /tdtu/i.test(styleName ?? '')
        ? 'tdtu'
        : 'apa';
    void runDownload('healed', healedLabel, () =>
      api.downloadAutoHealedDocx(essayId, healedStyle, filename),
    );
  };

  const buildShareFullUrl = (token: string): string => {
    const origin =
      typeof window !== 'undefined' && window.location?.origin
        ? window.location.origin
        : 'https://citra.io.vn';
    return `${origin}/verify/share/${token}`;
  };

  const copyShareUrlSafely = async (fullUrl: string): Promise<boolean> => {
    try {
      const ok = await copyTextToClipboard(fullUrl);
      if (ok !== false) {
        setCopiedShareLink(true);
        setTimeout(() => setCopiedShareLink(false), 2200);
        return true;
      }
      return false;
    } catch {
      return false;
    }
  };

  const handleShareReceipt = async () => {
    if (busy) return;
    setBusy('share');
    try {
      const res = await api.createEssayShareLink(essayId);
      setShareInfo(res);
      setShareStatus((prev) => ({
        essay_id: essayId,
        has_active_share: true,
        active_count: Math.max(1, (prev?.active_count ?? 0) + (prev?.has_active_share ? 0 : 1)),
        latest_expires_at: res.expires_at ?? prev?.latest_expires_at ?? null,
      }));
      setExportMenuOpen(false);
      const fullUrl = buildShareFullUrl(res.share_token);
      const didCopy = await copyShareUrlSafely(fullUrl);
      toast.success(
        t('essay.share.toastTitle'),
        didCopy
          ? `${res.receipt_id} — ${t('essay.share.toastCopied')}`
          : `${res.receipt_id} — ${isVi ? 'Đã tạo liên kết chia sẻ' : 'Share link created'}`,
      );
    } catch (err) {
      const friendly = formatUserError(err, lang, t('essay.share.failedMessage'));
      toast.error(t('essay.share.failedTitle'), friendly);
    } finally {
      setBusy(null);
    }
  };

  const handleRevokeShareLinks = async () => {
    if (busy) return;
    setBusy('revoke');
    try {
      await api.revokeShareLink(essayId);
      setShareInfo(null);
      setShareStatus({
        essay_id: essayId,
        has_active_share: false,
        active_count: 0,
        latest_expires_at: null,
      });
      setShareStatusFailed(false);
      toast.success(
        isVi ? 'Đã thu hồi liên kết công khai' : 'Public share link revoked',
        isVi
          ? 'Mọi liên kết chia sẻ trước đó của báo cáo này đã ngừng hoạt động.'
          : 'All previously shared links for this report are now inactive.',
      );
    } catch (err) {
      const friendly = formatUserError(
        err,
        lang,
        isVi
          ? 'Không thể thu hồi liên kết chia sẻ. Vui lòng thử lại.'
          : 'Could not revoke the public share link. Please try again.',
      );
      toast.error(
        isVi ? 'Thu hồi liên kết thất bại' : 'Failed to revoke share link',
        friendly,
      );
    } finally {
      setBusy(null);
    }
  };

  const renderMenuFormatItem = (
    fmt: ExportFormat,
    titleVi: string,
    titleEn: string,
    subVi?: string,
    subEn?: string,
  ) => {
    const label = fmt.toUpperCase();
    const locked = !canExport(fmt);
    const loading = busy === fmt;
    return (
      <button
        key={fmt}
        type="button"
        role="menuitem"
        tabIndex={exportMenuOpen ? 0 : -1}
        onClick={() => handleDownload(fmt)}
        disabled={loading}
        data-testid={`export-${fmt}-btn`}
        data-locked={locked ? 'true' : 'false'}
        aria-busy={loading}
        aria-label={
          locked
            ? t('essay.export.lockedHint', { format: label })
            : t('essay.export.download', { filename, format: label })
        }
        title={locked ? t('essay.export.lockedHint', { format: label }) : undefined}
        className="w-full flex items-center justify-between gap-2.5 px-3 py-2 rounded-xl text-left text-xs sm:text-[13px] text-slate-800 dark:text-slate-100 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors disabled:opacity-50 cursor-pointer"
      >
        <div className="flex items-start gap-2.5 min-w-0">
          <span className="mt-0.5 shrink-0">
            {loading ? (
              <Loader2 className="h-4 w-4 animate-spin text-primary" />
            ) : locked ? (
              <Lock className="h-4 w-4 text-amber-500" />
            ) : fmt === 'pdf' || fmt === 'docx' ? (
              <FileFormatIcon format={fmt} size="xs" />
            ) : (
              <Download className="h-4 w-4 text-slate-500" />
            )}
          </span>
          <div className="min-w-0">
            <span className="font-semibold block truncate">
              {isVi ? titleVi : titleEn}
            </span>
            {(subVi || subEn) && (
              <span className="text-[11px] text-slate-500 dark:text-slate-400 block">
                {isVi ? subVi : subEn}
              </span>
            )}
          </div>
        </div>
        {locked && (
          <span className="shrink-0 px-1.5 py-0.5 rounded-full bg-amber-500/15 text-amber-800 dark:text-amber-300 text-[10px] font-bold">
            PRO
          </span>
        )}
      </button>
    );
  };

  const hasDistinctReferences =
    typeof numReferences === 'number' &&
    numReferences > 0 &&
    numReferences !== numCitations;

  const hasActivePublicLink = Boolean(shareStatus?.has_active_share || shareInfo);
  const activeShareCount = shareStatus?.active_count ?? (shareInfo ? 1 : 0);
  const latestExpiryIso = shareInfo?.expires_at ?? shareStatus?.latest_expires_at ?? null;

  return (
    <div className="relative rounded-2xl bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 px-3.5 py-2.5 sm:px-4 sm:py-3 shadow-sm">
      <div className="flex flex-col xl:flex-row xl:items-center justify-between gap-3 w-full min-w-0">
        {/* Document Identity Cluster */}
        <div className="flex flex-col items-start gap-2 sm:flex-row sm:items-center sm:gap-3 min-w-0 flex-1">
          <Link
            to={returnTarget.to}
            data-testid="header-back-btn"
            className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white px-2.5 py-1.5 rounded-lg bg-slate-100 dark:bg-slate-800 border border-slate-200/80 dark:border-slate-700 transition-colors shrink-0"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            <span>{returnTarget.label}</span>
          </Link>

          <div className="flex items-start sm:items-center gap-2.5 min-w-0 w-full sm:flex-1">
            <span className="shrink-0 mt-0.5 sm:mt-0">
              <FileFormatIcon filename={filename} size="md" />
            </span>

            <div className="min-w-0 flex-1">
              <h1
                className="font-sans text-base sm:text-lg font-semibold text-slate-900 dark:text-slate-100 truncate tracking-tight"
                title={filename}
              >
                {filename}
              </h1>

              <div className="text-xs sm:text-[13px] text-slate-600 dark:text-slate-400 mt-0.5 leading-snug">
                <span>
                  {numPages}{' '}
                  {!isVi && numPages === 1 ? 'page' : t('history.pages')}
                </span>
                <span className="mx-1.5 text-slate-300 dark:text-slate-600" aria-hidden="true">
                  •
                </span>
                <span data-testid="header-citation-summary" className="mr-2">
                  {hasDistinctReferences ? (
                    isVi ? (
                      <>
                        <strong className="font-semibold text-slate-900 dark:text-slate-100">
                          {numReferences}
                        </strong>{' '}
                        tài liệu tham khảo{' '}
                        <span className="text-slate-500 dark:text-slate-400">
                          ({numCitations} lượt trích trong bài)
                        </span>
                      </>
                    ) : (
                      <>
                        <strong className="font-semibold text-slate-900 dark:text-slate-100">
                          {numReferences}
                        </strong>{' '}
                        {numReferences === 1 ? 'reference' : 'references'}{' '}
                        <span className="text-slate-500 dark:text-slate-400">
                          ({numCitations} in-text{' '}
                          {numCitations === 1 ? 'mention' : 'mentions'})
                        </span>
                      </>
                    )
                  ) : (
                    <>
                      {numCitations}{' '}
                      {!isVi && numCitations === 1
                        ? 'citation'
                        : t('essay.citationsTab').toLowerCase()}
                    </>
                  )}
                </span>

                {styleName && styleName.trim().toUpperCase() !== 'UNKNOWN' && (
                  <Badge
                    variant="secondary"
                    className="align-middle text-[11px] font-medium px-2 py-0"
                  >
                    {isVi ? `Chuẩn: ${styleName}` : `Style: ${styleName}`}
                  </Badge>
                )}
              </div>
            </div>
          </div>
        </div>

        {/* Clean Action Cluster (Primary Fix CTA + Share Management + Accessible Export Menu) */}
        <div className="relative flex items-center gap-2 shrink-0 flex-wrap sm:flex-nowrap w-full sm:w-auto">
          <Button
            type="button"
            size="sm"
            data-testid="header-remediation-btn"
            disabled={isRemediationDisabled}
            aria-disabled={isRemediationDisabled}
            title={isRemediationDisabled ? disabledRemediationHint : undefined}
            onClick={handleRemediationClick}
            className="h-9 rounded-xl bg-primary hover:bg-primary/90 text-primary-foreground text-xs sm:text-[13px] font-semibold shadow-sm px-3.5 cursor-pointer disabled:opacity-45 disabled:cursor-not-allowed"
          >
            <Sparkles className="h-3.5 w-3.5 text-amber-300 dark:text-amber-700 shrink-0" />
            <span>
              {isVi ? 'Sửa & Chuẩn hóa trích dẫn' : 'Fix & Format Citations'}
            </span>
          </Button>

          {/* Share Management Popover Trigger ([SHARE-02], [SEAM-03]) */}
          <div ref={sharePopoverContainerRef} className="sm:relative">
            <Button
              ref={shareTriggerRef}
              type="button"
              variant="outline"
              size="sm"
              data-testid="header-share-manage-btn"
              aria-expanded={sharePopoverOpen}
              aria-haspopup="dialog"
              aria-controls={sharePopoverId}
              onClick={() => {
                setExportMenuOpen(false);
                setSharePopoverOpen((v) => !v);
              }}
              className="h-9 rounded-xl text-xs sm:text-[13px] font-semibold px-3 border-slate-300 dark:border-slate-700 cursor-pointer"
            >
              <Share2 className="h-3.5 w-3.5 text-slate-600 dark:text-slate-300 shrink-0" />
              <span>{isVi ? 'Chia sẻ' : 'Share'}</span>
              {hasActivePublicLink && (
                <span
                  data-testid="share-active-dot"
                  className="h-2 w-2 rounded-full bg-emerald-600 dark:bg-emerald-400 shrink-0"
                  aria-hidden="true"
                />
              )}
            </Button>

            {sharePopoverMounted && (
              <div
                id={sharePopoverId}
                role="dialog"
                aria-label={isVi ? 'Quản lý liên kết chia sẻ' : 'Manage public share link'}
                data-testid="share-management-popover"
                data-phase={sharePopoverPhase}
                className={`t-modal ${
                  sharePopoverPhase === 'closing' ? 'is-closing' : 'is-open'
                } absolute left-0 sm:left-auto sm:right-0 top-[calc(100%+6px)] z-50 w-full max-w-[20rem] sm:w-80 rounded-2xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-4 shadow-xl space-y-3`}
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <h3 className="text-xs sm:text-[13px] font-bold text-slate-900 dark:text-white flex items-center gap-1.5">
                      <ShieldCheck className="h-4 w-4 text-emerald-700 dark:text-emerald-400 shrink-0" />
                      <span>
                        {isVi ? 'Chia sẻ báo cáo xác thực' : 'Public Verification Link'}
                      </span>
                    </h3>
                    <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5 leading-relaxed">
                      {isVi
                        ? 'Chỉ chia sẻ kết quả đối chiếu trích dẫn (tuyệt đối không lộ câu văn bản thảo).'
                        : 'Shares citation verification results only (manuscript prose is never exposed).'}
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => {
                      setSharePopoverOpen(false);
                      shareTriggerRef.current?.focus();
                    }}
                    aria-label={isVi ? 'Đóng cửa sổ chia sẻ' : 'Close share dialog'}
                    className="p-1 rounded-lg text-slate-400 hover:text-slate-700 dark:hover:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer shrink-0"
                  >
                    <X className="h-4 w-4" />
                  </button>
                </div>

                <div
                  data-testid="share-status-summary"
                  className="rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200/80 dark:border-slate-700/80 p-2.5 text-xs space-y-1.5"
                >
                  {shareStatusLoading ? (
                    <div className="flex items-center gap-2 text-slate-500 dark:text-slate-400">
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      <span>
                        {isVi ? 'Đang kiểm tra trạng thái liên kết...' : 'Checking link status...'}
                      </span>
                    </div>
                  ) : hasActivePublicLink ? (
                    <>
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold text-emerald-700 dark:text-emerald-400">
                          {isVi
                            ? `${activeShareCount} liên kết công khai đang bật`
                            : `${activeShareCount} active public ${activeShareCount === 1 ? 'link' : 'links'}`}
                        </span>
                        {shareInfo?.receipt_id && (
                          <span className="font-mono text-[10px] font-bold text-slate-600 dark:text-slate-300">
                            {shareInfo.receipt_id}
                          </span>
                        )}
                      </div>
                      {latestExpiryIso && (
                        <div
                          data-testid="share-expiry-date"
                          className="flex items-center gap-1.5 text-[11px] text-slate-600 dark:text-slate-300"
                        >
                          <Clock className="h-3 w-3 text-slate-400 shrink-0" />
                          <span>
                            {isVi ? 'Hết hạn:' : 'Expires:'}{' '}
                            <strong className="font-mono">
                              {formatLocalizedDateTime(latestExpiryIso, lang)}
                            </strong>
                          </span>
                        </div>
                      )}
                      {shareInfo && (
                        <div className="pt-1 flex items-center gap-2">
                          <Link
                            to={`/verify/share/${shareInfo.share_token}`}
                            className="inline-flex items-center gap-1 text-[11px] font-semibold text-slate-800 dark:text-slate-200 underline hover:text-primary"
                          >
                            {t('essay.share.openPublicReceipt')}
                            <ExternalLink className="h-3 w-3" />
                          </Link>
                        </div>
                      )}
                    </>
                  ) : (
                    <p className="text-slate-600 dark:text-slate-300">
                      {isVi
                        ? 'Chưa có liên kết công khai nào đang hoạt động cho báo cáo này.'
                        : 'No active public link exists for this report yet.'}
                    </p>
                  )}
                </div>

                <div className="flex flex-col gap-2">
                  <button
                    type="button"
                    data-testid="share-create-copy-btn"
                    disabled={busy === 'share' || busy === 'revoke'}
                    onClick={() => void handleShareReceipt()}
                    className="w-full inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-xl text-xs font-semibold bg-primary hover:bg-primary/90 text-primary-foreground transition-colors disabled:opacity-50 cursor-pointer"
                  >
                    {busy === 'share' ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    ) : copiedShareLink ? (
                      <Check className="h-3.5 w-3.5" />
                    ) : (
                      <Copy className="h-3.5 w-3.5" />
                    )}
                    <span>
                      {copiedShareLink
                        ? isVi
                          ? 'Đã sao chép liên kết!'
                          : 'Link Copied!'
                        : hasActivePublicLink
                          ? isVi
                            ? 'Tạo & sao chép liên kết mới'
                            : 'Copy / Refresh Public Link'
                          : isVi
                            ? 'Tạo & sao chép liên kết chia sẻ'
                            : 'Create & Copy Public Link'}
                    </span>
                  </button>

                  {(hasActivePublicLink || shareStatusFailed) && (
                    <button
                      type="button"
                      data-testid="share-revoke-btn"
                      disabled={busy === 'revoke' || busy === 'share'}
                      onClick={() => void handleRevokeShareLinks()}
                      className="w-full inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-xl text-xs font-semibold border border-red-200 dark:border-red-800/80 bg-red-50/70 dark:bg-red-950/40 text-red-700 dark:text-red-300 hover:bg-red-100 dark:hover:bg-red-950/70 transition-colors disabled:opacity-50 cursor-pointer"
                    >
                      {busy === 'revoke' ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      ) : (
                        <Trash2 className="h-3.5 w-3.5" />
                      )}
                      <span>
                        {isVi ? 'Thu hồi liên kết công khai' : 'Revoke Public Link'}
                      </span>
                    </button>
                  )}
                </div>
              </div>
            )}
          </div>

          <div ref={exportMenuRef} className="sm:relative">
            <Button
              ref={exportTriggerRef}
              type="button"
              variant="outline"
              size="sm"
              data-testid="export-menu-trigger"
              aria-expanded={exportMenuOpen}
              aria-haspopup="menu"
              aria-controls={exportMenuId}
              onClick={() => {
                setSharePopoverOpen(false);
                setExportMenuOpen((v) => !v);
              }}
              className="h-9 rounded-xl text-xs sm:text-[13px] font-semibold px-3.5 border-slate-300 dark:border-slate-700 cursor-pointer"
            >
              <Download className="h-3.5 w-3.5 text-slate-500 shrink-0" />
              <span>{isVi ? 'Xuất báo cáo' : 'Export Report'}</span>
              <ChevronDown
                className={`h-3.5 w-3.5 text-slate-500 transition-transform duration-150 ${
                  exportMenuOpen ? 'rotate-180' : ''
                }`}
              />
            </Button>

            <div
              ref={exportMenuPanelRef}
              id={exportMenuId}
              role="menu"
              aria-hidden={!exportMenuOpen}
              data-testid="export-dropdown-menu"
              data-open={exportMenuOpen ? 'true' : 'false'}
              className={`absolute left-0 sm:left-auto sm:right-0 top-[calc(100%+6px)] z-50 w-full max-w-[18rem] sm:w-72 rounded-2xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-1.5 shadow-xl origin-top-left sm:origin-top-right transition-all ${
                exportMenuOpen
                  ? 'duration-150 opacity-100 scale-100 pointer-events-auto visible'
                  : 'duration-100 opacity-0 scale-95 pointer-events-none invisible'
              }`}
            >
              <div className="px-3 py-1 text-[11px] font-semibold uppercase tracking-wider text-slate-400 dark:text-slate-500">
                {isVi ? 'Tài liệu báo cáo' : 'Report Documents'}
              </div>

              {renderMenuFormatItem(
                'pdf',
                'Báo cáo kiểm tra (.PDF)',
                'Verification Report (.PDF)',
                'Bản trình bày chuẩn để nộp hoặc lưu trữ',
                'Formatted report for submission or archiving',
              )}

              {renderMenuFormatItem(
                'docx',
                'Báo cáo chi tiết (.DOCX)',
                'Detailed Report (.DOCX)',
                'Dễ dàng ghi chú và chỉnh sửa trên Word',
                'Editable Word report with full notes',
              )}

              <button
                type="button"
                role="menuitem"
                tabIndex={exportMenuOpen ? 0 : -1}
                onClick={handleDownloadHealedDocx}
                disabled={busy === 'healed'}
                aria-busy={busy === 'healed'}
                data-testid="export-healed-docx-btn"
                data-locked={!canExportHealed ? 'true' : 'false'}
                className="w-full flex items-center justify-between gap-2.5 px-3 py-2 rounded-xl text-left text-xs sm:text-[13px] text-slate-800 dark:text-slate-100 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer"
              >
                <div className="flex items-start gap-2.5 min-w-0">
                  <span className="mt-0.5 shrink-0">
                    {busy === 'healed' ? (
                      <Loader2 className="h-4 w-4 animate-spin text-emerald-700 dark:text-emerald-400" />
                    ) : !canExportHealed ? (
                      <Lock className="h-4 w-4 text-amber-500" />
                    ) : (
                      <Sparkles className="h-4 w-4 text-emerald-700 dark:text-emerald-400" />
                    )}
                  </span>
                  <div className="min-w-0">
                    <span className="font-semibold block truncate">
                      {isDocxSource
                        ? isVi
                          ? 'Tải bản Word gợi ý sửa (.docx)'
                          : 'Download Word with Suggestions'
                        : isVi
                          ? 'Tải danh mục Word đã chuẩn hóa (.docx)'
                          : 'Download Updated Bibliography (.docx)'}
                    </span>
                    <span className="text-[11px] text-slate-500 dark:text-slate-400 block">
                      {isDocxSource
                        ? isVi
                          ? 'Thêm gợi ý sửa trích dẫn ngay trên tệp Word gốc'
                          : 'Adds verified citation suggestions to your .docx'
                        : isVi
                          ? 'Xuất danh mục tài liệu tham khảo đã chuẩn hóa sang Word'
                          : 'Exports corrected & formatted bibliography as Word (.docx)'}
                    </span>
                  </div>
                </div>
                {!canExportHealed && (
                  <span className="shrink-0 px-1.5 py-0.5 rounded-full bg-amber-500/15 text-amber-800 dark:text-amber-300 text-[10px] font-bold">
                    PRO
                  </span>
                )}
              </button>

              <div className="my-1 h-px bg-slate-200/80 dark:bg-slate-800" />

              <button
                type="button"
                role="menuitem"
                tabIndex={exportMenuOpen ? 0 : -1}
                onClick={() => void handleShareReceipt()}
                disabled={busy === 'share'}
                aria-busy={busy === 'share'}
                data-testid="share-receipt-btn"
                className="w-full flex items-center justify-between gap-2.5 px-3 py-2 rounded-xl text-left text-xs sm:text-[13px] text-slate-800 dark:text-slate-100 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors disabled:opacity-50 cursor-pointer"
              >
                <div className="flex items-start gap-2.5 min-w-0">
                  <span className="mt-0.5 shrink-0 text-slate-700 dark:text-slate-300">
                    {busy === 'share' ? (
                      <Loader2 className="h-4 w-4 animate-spin" />
                    ) : (
                      <IconSwap
                        active={Boolean(shareInfo)}
                        iconA={<Share2 className="h-4 w-4" />}
                        iconB={
                          <Check className="h-4 w-4 text-emerald-700 dark:text-emerald-400" />
                        }
                      />
                    )}
                  </span>
                  <div className="min-w-0">
                    <span className="font-semibold block truncate">
                      <TextMorph text={t('essay.share.buttonLabel')} />
                    </span>
                    <span className="text-[11px] text-slate-500 dark:text-slate-400 block">
                      {isVi
                        ? 'Sao chép liên kết chia sẻ báo cáo gửi giảng viên'
                        : 'Copy a shareable link to this report'}
                    </span>
                  </div>
                </div>
              </button>

              <div className="my-1 h-px bg-slate-200/80 dark:bg-slate-800" />

              <div className="px-3 py-1 text-[11px] font-semibold uppercase tracking-wider text-slate-400 dark:text-slate-500">
                {isVi ? 'Dữ liệu bảng tính & kỹ thuật' : 'Data Exports'}
              </div>

              {renderMenuFormatItem('csv', 'Bảng tính (.CSV)', 'Spreadsheet (.CSV)')}
              {renderMenuFormatItem('json', 'Dữ liệu JSON (.JSON)', 'JSON Data (.JSON)')}
            </div>
          </div>
        </div>
      </div>

      {shareInfo && (
        <div
          data-testid="shared-receipt-banner"
          className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-800 dark:text-slate-200 bg-emerald-50/70 dark:bg-emerald-950/35 border border-emerald-200/80 dark:border-emerald-800/70 rounded-xl px-3 py-1.5 mt-2.5"
        >
          <div className="flex flex-wrap items-center gap-2 min-w-0">
            <ShieldCheck className="h-3.5 w-3.5 text-emerald-700 dark:text-emerald-400 shrink-0" />
            <span className="font-mono font-bold">{shareInfo.receipt_id}</span>
            <Link
              to={`/verify/share/${shareInfo.share_token}`}
              data-testid="shared-receipt-link"
              className="inline-flex items-center gap-1 font-medium underline hover:text-slate-950 dark:hover:text-white"
            >
              {t('essay.share.openPublicReceipt')}
              <ExternalLink className="h-3 w-3" />
            </Link>
          </div>
          <button
            type="button"
            data-testid="shared-receipt-banner-revoke-btn"
            disabled={busy === 'revoke'}
            onClick={() => void handleRevokeShareLinks()}
            className="inline-flex items-center gap-1 text-[11px] font-semibold text-red-700 dark:text-red-300 hover:underline cursor-pointer disabled:opacity-50"
          >
            <Trash2 className="h-3 w-3" />
            <span>{isVi ? 'Thu hồi' : 'Revoke'}</span>
          </button>
        </div>
      )}

      {!onOpenRemediation && (
        <BibliographyRemediationModal
          open={remediationOpen}
          essayId={essayId}
          filename={filename}
          lang={lang}
          onClose={() => setRemediationOpen(false)}
        />
      )}

      <UpgradeModal
        open={upgradeOpen}
        onOpenChange={setUpgradeOpen}
        featureName={t('essay.export.upgradeFeature', { format: lockedFormat })}
        reasonTitle={t('essay.export.upgradeTitle', { format: lockedFormat })}
        reasonDescription={t('essay.export.upgradeDescription', { format: lockedFormat })}
      />
    </div>
  );
}
