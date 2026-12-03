import { useState, useEffect } from 'react';
import { createPortal } from 'react-dom';
import {
  api,
  type RemediatedBibliographyResponse,
} from '@/api/client';
import {
  Sparkles,
  Copy,
  Check,
  Download,
  X,
  Loader2,
  BookOpen,
  ArrowRight,
  FileCode2,
  CheckCircle2,
  AlertTriangle,
  XCircle,
  Globe,
} from 'lucide-react';
import { copyTextToClipboard } from '@/lib/clipboard';
import { isDocxFilename } from '@/lib/fileKind';
import { useExitPresence } from '@/hooks/useExitPresence';
import { useModalA11y } from '@/hooks/useModalA11y';
import { useToast } from '@/contexts/ToastContext';
import {
  formatUserError,
  sanitizeReasoningForDisplay,
} from '@/lib/academicTaxonomy';
import {
  getFieldDisplayName,
  getSourceDisplayName,
} from '@/lib/verdictExplanation';
import {
  IconSwap,
  TextMorph,
  useSlidingPill,
} from '@/components/ui/transitions';

interface BibliographyRemediationModalProps {
  open: boolean;
  essayId: number;
  filename: string;
  lang: 'vi' | 'en';
  onClose: () => void;
}

type StyleOption = 'apa' | 'ieee' | 'tdtu' | 'bibtex' | 'ris';

const NON_BIBLIOGRAPHIC_DIFF_FIELDS = new Set([
  'content',
  'claim',
  'context',
  'stance',
  'cited_claim_content',
  'claim_content',
  'content_alignment',
]);

/**
 * Deduplicate adjacent repeated venue strings like "CVPR - CVPR" or
 * "NeurIPS – NeurIPS" produced when both conference acronym and proceedings
 * venue repeat verbatim (BUG-56).
 */
export function deduplicateRepeatedVenue(text: string): string {
  if (!text) return text;
  return text.replace(
    /\b([A-Za-zÀ-ỹ][A-Za-z0-9À-ỹ&.,'()/\s]{1,70}?)\s*(?:[-–—]|,)\s*\1(?=[\s.,;:)(\n]|$)/gi,
    '$1',
  );
}

const STYLE_LABELS: {
  id: StyleOption;
  labelVi: string;
  labelEn: string;
  displayTag: string;
  ext: string;
}[] = [
  { id: 'apa', labelVi: 'APA (Ấn bản 7)', labelEn: 'APA 7th Edition', displayTag: 'APA', ext: 'txt' },
  { id: 'ieee', labelVi: 'IEEE (Đánh số)', labelEn: 'IEEE Numeric', displayTag: 'IEEE', ext: 'txt' },
  {
    id: 'tdtu',
    labelVi: 'Harvard (Khóa luận)',
    labelEn: 'Harvard (Thesis)',
    displayTag: 'HARVARD',
    ext: 'txt',
  },
  { id: 'bibtex', labelVi: 'BibTeX (.bib)', labelEn: 'BibTeX (.bib)', displayTag: 'BibTeX', ext: 'bib' },
  { id: 'ris', labelVi: 'RIS (.ris)', labelEn: 'RIS (.ris)', displayTag: 'RIS', ext: 'ris' },
];

function getStyleDisplayTag(style: StyleOption): string {
  return STYLE_LABELS.find((s) => s.id === style)?.displayTag ?? 'APA';
}

function cleanRemediationReasoning(raw: string | null | undefined, lang: 'vi' | 'en'): string {
  const sanitized = sanitizeReasoningForDisplay(raw, lang);
  if (!sanitized) return '';
  return lang === 'vi'
    ? sanitized.replace(/thư viện bài báo kinh điển/gi, 'Thư viện học thuật CITRA')
    : sanitized;
}

export function BibliographyRemediationModal({
  open,
  essayId,
  filename,
  lang,
  onClose,
}: BibliographyRemediationModalProps) {
  const toast = useToast();
  const [selectedStyle, setSelectedStyle] = useState<StyleOption>('apa');
  const { containerRef: stylePillRef, pillStyle: stylePill } =
    useSlidingPill<HTMLDivElement>(selectedStyle);
  const [data, setData] = useState<RemediatedBibliographyResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copiedKey, setCopiedKey] = useState<string | null>(null);
  const [filterMode, setFilterMode] = useState<'all' | 'flagged_red' | 'modified'>('all');
  const [healedBusy, setHealedBusy] = useState(false);
  const [healedError, setHealedError] = useState<string | null>(null);
  const isDocxSource = isDocxFilename(filename);
  const { mounted, phase } = useExitPresence(open, 150);
  const { dialogProps, titleId } = useModalA11y<HTMLDivElement>(open, onClose);

  useEffect(() => {
    if (!open || !essayId) return;
    let active = true;
    setLoading(true);
    setError(null);
    api
      .getRemediatedBibliography(essayId, selectedStyle)
      .then((res) => {
        if (active) setData(res);
      })
      .catch((err) => {
        if (active) {
          setError(formatUserError(err, lang));
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [open, essayId, selectedStyle, lang]);

  if (!mounted) return null;

  const handleCopy = async (text: string, key: string) => {
    try {
      const ok = await copyTextToClipboard(deduplicateRepeatedVenue(text));
      if (ok === false) return;
      setCopiedKey(key);
      toast.success(
        lang === 'vi'
          ? key === 'all'
            ? 'Đã sao chép toàn bộ danh mục'
            : 'Đã sao chép trích dẫn'
          : key === 'all'
            ? 'Copied full bibliography'
            : 'Copied citation',
      );
      setTimeout(() => setCopiedKey(null), 2000);
    } catch {
      // ignore clipboard errors
    }
  };

  // Updated Bibliography .docx export works for BOTH Word (.docx) and PDF/BibTeX uploads ([EXPORT-05])
  const handleDownloadHealedDocx = async () => {
    if (healedBusy) return;
    const selectedDocxStyle =
      selectedStyle === 'ieee' ? 'ieee' : selectedStyle === 'tdtu' ? 'tdtu' : 'apa';
    setHealedBusy(true);
    setHealedError(null);
    try {
      await api.downloadAutoHealedDocx(essayId, selectedDocxStyle, filename);
      toast.success(
        isDocxSource
          ? lang === 'vi'
            ? 'Đã tải xuống bản Word gợi ý sửa (.docx)'
            : 'Downloaded suggested Word (.docx) file'
          : lang === 'vi'
            ? 'Đã tải xuống danh mục tài liệu Word (.docx)'
            : 'Downloaded updated bibliography (.docx)',
      );
    } catch (err) {
      const detail = formatUserError(err, lang);
      setHealedError(
        lang === 'vi'
          ? `Không thể xuất bản Word gợi ý sửa. ${detail}`
          : `Could not export the suggested Word file. ${detail}`,
      );
    } finally {
      setHealedBusy(false);
    }
  };

  const handleDownloadFile = (content: string, ext: string, suffix: string) => {
    const cleaned = deduplicateRepeatedVenue(content);
    const blob = new Blob([cleaned], { type: 'text/plain;charset=utf-8' });
    const url = window.URL.createObjectURL(blob);
    const a = document.createElement('a');
    const cleanBase = (filename || `essay_${essayId}`).replace(/\.[^/.]+$/, '');
    a.href = url;
    a.download = `${cleanBase}_${suffix}.${ext}`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    window.URL.revokeObjectURL(url);
    toast.success(
      lang === 'vi'
        ? `Đã tải xuống tệp .${ext.toUpperCase()}`
        : `Downloaded .${ext.toUpperCase()} file`,
    );
  };

  const flaggedRedCount = data
    ? data.entries.filter(
        (e) =>
          e.is_error ||
          e.is_hallucination ||
          e.remediation_status === 'hallucination' ||
          e.remediation_status === 'manual_review' ||
          e.label === 'suspected_hallucination' ||
          e.label === 'metadata_error'
      ).length
    : 0;

  const visibleEntries = data
    ? filterMode === 'flagged_red'
      ? data.entries.filter(
          (e) =>
            e.is_error ||
            e.is_hallucination ||
            e.remediation_status === 'hallucination' ||
            e.remediation_status === 'manual_review' ||
            e.label === 'suspected_hallucination' ||
            e.label === 'metadata_error'
        )
      : filterMode === 'modified'
        ? data.entries.filter((e) => e.was_modified)
        : data.entries
    : [];

  return createPortal(
    <div
      className={`fixed inset-0 z-[100] flex items-center justify-center bg-[#141310]/60 backdrop-blur-sm p-2 sm:p-4 transition-opacity duration-150 ${
        phase === 'closing' ? 'opacity-0' : 'opacity-100'
      }`}
      onClick={onClose}
      data-testid="bibliography-remediation-modal"
      data-phase={phase}
    >
      <div
        {...dialogProps}
        className={`t-modal ${
          phase === 'closing' ? 'is-closing' : 'is-open'
        } w-full max-w-5xl max-h-[92dvh] sm:max-h-[90dvh] flex flex-col rounded-2xl bg-[#FBFAF6] dark:bg-[#141310] border border-[#E7E3D9] dark:border-[#2E2A22] shadow-2xl overflow-hidden outline-none`}
        onClick={(e) => e.stopPropagation()}
      >
        {/* Warm Solva Editorial Header — X stays pinned top-right on 375px ([VISUAL-02], [RESP-03]) */}
        <div className="shrink-0 px-4 py-3 sm:px-6 sm:py-4 bg-[#FBFAF6] dark:bg-[#191713] text-[#1C1A15] dark:text-[#F4F2EC] flex items-start justify-between gap-2 border-b border-[#E7E3D9] dark:border-[#2E2A22]">
          <div className="flex items-start sm:items-center gap-2.5 sm:gap-3 flex-1 min-w-0">
            <div className="h-8 w-8 sm:h-10 sm:w-10 rounded-xl bg-[#ECE9E0] dark:bg-[#26231C] border border-[#D6D0C4] dark:border-[#3A352C] flex items-center justify-center shrink-0">
              <Sparkles className="h-4 w-4 sm:h-5 sm:w-5 text-[#1C1A15] dark:text-[#F4F2EC]" />
            </div>
            <div className="flex-1 min-w-0">
              <h2
                id={titleId}
                className="text-sm sm:text-lg font-sans font-semibold tracking-tight leading-snug text-[#1C1A15] dark:text-[#F4F2EC] truncate"
              >
                {lang === 'vi'
                  ? 'Gợi ý sửa & Định dạng Tài liệu tham khảo'
                  : 'Fix & Format Bibliography'}
              </h2>
              <p className="hidden sm:block text-xs text-[#56524A] dark:text-[#B6B0A4] mt-0.5 leading-relaxed">
                {lang === 'vi'
                  ? 'Tự động đối chiếu và gợi ý chỉnh sửa Năm xuất bản, Tiêu đề, Tác giả, Nơi công bố và DOI từ hơn 15 thư viện học thuật.'
                  : 'Automatically compares and suggests fixes for Year, Title, Authors, Venue & DOI from 15+ academic libraries.'}
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            data-testid="remediation-close-btn"
            className="shrink-0 p-2 rounded-lg text-[#56524A] dark:text-[#B6B0A4] hover:text-[#1C1A15] dark:hover:text-[#F4F2EC] hover:bg-[#ECE9E0] dark:hover:bg-[#26231C] transition-colors cursor-pointer"
            aria-label={lang === 'vi' ? 'Đóng cửa sổ chuẩn hóa' : 'Close bibliography modal'}
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* Compact Single-Row Scrollable Style Selector & Export Toolbar ([RESP-03], [SEAM-06]) */}
        <div className="shrink-0 px-4 py-2 sm:px-6 sm:py-3 bg-[#F4F2EC]/80 dark:bg-[#181612] border-b border-[#E7E3D9] dark:border-[#2E2A22] flex flex-col sm:flex-row sm:flex-wrap sm:items-center sm:justify-between gap-2 sm:gap-3">
          <div
            ref={stylePillRef}
            data-testid="remediate-style-bar"
            className="relative flex flex-nowrap overflow-x-auto scrollbar-none items-center gap-1.5 max-w-full py-0.5"
            role="group"
            aria-label={lang === 'vi' ? 'Chọn chuẩn trích dẫn' : 'Target citation style'}
          >
            {stylePill.ready && (
              <span
                aria-hidden="true"
                data-testid="remediate-style-sliding-pill"
                style={{
                  width: `${stylePill.width}px`,
                  height: `${stylePill.height}px`,
                  transform: `translate3d(${stylePill.left}px, ${stylePill.top}px, 0)`,
                  transition: stylePill.animate ? undefined : 'none',
                }}
                className="t-tabs-pill rounded-lg bg-primary shadow-sm"
              />
            )}
            {STYLE_LABELS.map((st) => {
              const isActive = selectedStyle === st.id;
              return (
                <button
                  key={st.id}
                  type="button"
                  data-testid={`remediate-style-${st.id}`}
                  data-pill-active={isActive ? 'true' : 'false'}
                  onClick={() => setSelectedStyle(st.id)}
                  className={`t-tab shrink-0 whitespace-nowrap px-2.5 sm:px-3 py-1.5 rounded-lg text-xs font-semibold transition-colors cursor-pointer ${
                    isActive
                      ? stylePill.ready
                        ? 'text-primary-foreground'
                        : 'bg-primary text-primary-foreground shadow-sm'
                      : 'bg-white dark:bg-[#221F19] text-[#3F3B33] dark:text-[#D5D0C6] border border-[#E7E3D9] dark:border-[#332F26] hover:border-[#B6B0A4] dark:hover:border-[#56524A]'
                  }`}
                >
                  {lang === 'vi' ? st.labelVi : st.labelEn}
                </button>
              );
            })}
          </div>

          <div className="flex flex-nowrap sm:flex-wrap overflow-x-auto scrollbar-none items-center gap-1.5 sm:gap-2 max-w-full">
            {data && (
              <>
                {flaggedRedCount > 0 && (
                  <button
                    type="button"
                    data-testid="filter-flagged-red-btn"
                    onClick={() =>
                      setFilterMode((m) => (m === 'flagged_red' ? 'all' : 'flagged_red'))
                    }
                    className={`shrink-0 whitespace-nowrap inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-semibold border transition-colors cursor-pointer ${
                      filterMode === 'flagged_red'
                        ? 'bg-red-700 text-white border-red-700 shadow-sm'
                        : 'bg-red-50 dark:bg-red-950/60 border-red-300 dark:border-red-800 text-red-700 dark:text-red-300 hover:bg-red-100'
                    }`}
                  >
                    <AlertTriangle className="h-3.5 w-3.5" />
                    <span>
                      {lang === 'vi'
                        ? `Cần kiểm tra (${flaggedRedCount})`
                        : `Needs Review (${flaggedRedCount})`}
                    </span>
                  </button>
                )}

                <button
                  type="button"
                  onClick={() =>
                    setFilterMode((m) => (m === 'modified' ? 'all' : 'modified'))
                  }
                  className={`shrink-0 whitespace-nowrap px-2.5 py-1.5 rounded-lg text-xs font-medium border transition-colors cursor-pointer ${
                    filterMode === 'modified'
                      ? 'bg-amber-50 dark:bg-amber-950/60 border-amber-300 dark:border-amber-700 text-amber-800 dark:text-amber-300'
                      : 'bg-white dark:bg-[#221F19] border-[#E7E3D9] dark:border-[#332F26] text-[#3F3B33] dark:text-[#D5D0C6]'
                  }`}
                >
                  {lang === 'vi'
                    ? `Gợi ý sửa (${data.remediated_count}/${data.total_entries})`
                    : `Fixes (${data.remediated_count}/${data.total_entries})`}
                </button>

                <button
                  type="button"
                  data-testid="copy-all-remediated-btn"
                  onClick={() => void handleCopy(data.combined_text, 'all')}
                  className="shrink-0 whitespace-nowrap inline-flex items-center gap-1.5 px-2.5 sm:px-3 py-1.5 rounded-lg text-xs font-semibold bg-white dark:bg-[#221F19] border border-[#D6D0C4] dark:border-[#3A352C] text-[#1C1A15] dark:text-[#F4F2EC] hover:bg-[#ECE9E0] dark:hover:bg-[#2B2720] transition-colors cursor-pointer"
                >
                  <IconSwap
                    active={copiedKey === 'all'}
                    iconA={<Copy className="h-3.5 w-3.5 text-[#56524A] dark:text-[#B6B0A4]" />}
                    iconB={<Check className="h-3.5 w-3.5 text-emerald-700 dark:text-emerald-400" />}
                  />
                  <TextMorph
                    text={
                      copiedKey === 'all'
                        ? lang === 'vi'
                          ? 'Đã sao chép!'
                          : 'Copied All!'
                        : lang === 'vi'
                          ? 'Sao chép tất cả'
                          : 'Copy All'
                    }
                  />
                </button>

                <button
                  type="button"
                  data-testid="download-bibtex-btn"
                  onClick={() => handleDownloadFile(data.combined_bibtex, 'bib', 'references')}
                  title={
                    lang === 'vi'
                      ? 'Tải tệp BibTeX (.bib) dùng cho LaTeX / Overleaf'
                      : 'Download BibTeX (.bib) for LaTeX / Overleaf'
                  }
                  className="shrink-0 whitespace-nowrap inline-flex items-center gap-1.5 px-2.5 sm:px-3 py-1.5 rounded-lg text-xs font-semibold bg-white dark:bg-[#221F19] border border-[#D6D0C4] dark:border-[#3A352C] text-[#1C1A15] dark:text-[#F4F2EC] hover:bg-[#ECE9E0] dark:hover:bg-[#2B2720] transition-colors cursor-pointer"
                >
                  <Download className="h-3.5 w-3.5" />
                  <span>
                    .BIB <span className="font-normal opacity-75">(LaTeX)</span>
                  </span>
                </button>

                <button
                  type="button"
                  data-testid="download-ris-btn"
                  onClick={() => handleDownloadFile(data.combined_ris, 'ris', 'references')}
                  title={
                    lang === 'vi'
                      ? 'Tải tệp RIS (.ris) dùng cho Zotero, EndNote, Mendeley'
                      : 'Download RIS (.ris) for Zotero, EndNote, or Mendeley'
                  }
                  className="shrink-0 whitespace-nowrap inline-flex items-center gap-1.5 px-2.5 sm:px-3 py-1.5 rounded-lg text-xs font-semibold bg-white dark:bg-[#221F19] border border-[#D6D0C4] dark:border-[#3A352C] text-[#1C1A15] dark:text-[#F4F2EC] hover:bg-[#ECE9E0] dark:hover:bg-[#2B2720] transition-colors cursor-pointer"
                >
                  <FileCode2 className="h-3.5 w-3.5" />
                  <span>
                    .RIS <span className="font-normal opacity-75">(Zotero)</span>
                  </span>
                </button>

                <button
                  type="button"
                  data-testid="download-auto-healed-docx-btn"
                  onClick={() => void handleDownloadHealedDocx()}
                  disabled={healedBusy}
                  aria-busy={healedBusy}
                  className="shrink-0 whitespace-nowrap inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold bg-primary hover:bg-primary/90 text-primary-foreground shadow-sm transition-colors disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer"
                >
                  {healedBusy ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <Sparkles className="h-3.5 w-3.5 text-amber-300 dark:text-amber-700" />
                  )}
                  <span>
                    {isDocxSource
                      ? lang === 'vi'
                        ? 'Tải bản Word gợi ý sửa (.docx)'
                        : 'Download Suggested Word (.docx)'
                      : lang === 'vi'
                        ? 'Tải danh mục Word (.docx)'
                        : 'Download Updated Bibliography (.docx)'}
                  </span>
                </button>
              </>
            )}
          </div>
        </div>

        {/* Scrollable Diff Body (gets >=65% viewport height on 375px mobile, [RESP-03]) */}
        <div className="flex-1 min-h-0 overflow-y-auto p-4 sm:p-6 space-y-3.5 bg-[#F4F2EC]/55 dark:bg-[#11100D]">
          {healedError && (
            <div
              role="alert"
              data-testid="auto-healed-docx-error"
              className="p-3 rounded-xl bg-red-50 dark:bg-red-950/40 border border-red-200 dark:border-red-800 text-xs text-red-700 dark:text-red-300"
            >
              {healedError}
            </div>
          )}
          {loading ? (
            <div className="flex flex-col items-center justify-center py-16 gap-3">
              <Loader2 className="h-8 w-8 animate-spin text-indigo-600 dark:text-indigo-400" />
              <p className="text-xs text-slate-500 dark:text-slate-400">
                {lang === 'vi'
                  ? 'Đang chuẩn bị gợi ý chỉnh sửa và định dạng danh mục tài liệu tham khảo...'
                  : 'Preparing suggested fixes and formatting your bibliography...'}
              </p>
            </div>
          ) : error ? (
            <div className="p-6 rounded-xl bg-red-50 dark:bg-red-950/40 border border-red-200 dark:border-red-800 text-sm text-red-700 dark:text-red-300">
              {error}
            </div>
          ) : visibleEntries.length === 0 ? (
            <div className="p-12 text-center text-sm text-slate-500 dark:text-slate-400">
              {lang === 'vi'
                ? 'Không có mục tài liệu tham khảo nào cần sửa đổi trong bộ lọc hiện tại.'
                : 'No bibliography entries match the current filter.'}
            </div>
          ) : (
            visibleEntries.map((entry) => {
              const rawIdx = String(
                entry.display_index || entry.composite_label || entry.index
              ).trim();
              const formattedIndex =
                rawIdx.startsWith('[') && rawIdx.endsWith(']')
                  ? rawIdx
                  : `[${rawIdx}]`;

              const isHallucination =
                entry.remediation_status === 'hallucination' ||
                Boolean(entry.is_hallucination) ||
                entry.label === 'suspected_hallucination';
              const isIncompleteMeta = Boolean(
                entry.triggered_rules?.includes('R-INCOMPLETE-METADATA')
              );
              const isManualReview =
                !isHallucination &&
                (entry.remediation_status === 'manual_review' ||
                  isIncompleteMeta ||
                  (entry.label === 'metadata_error' &&
                    !entry.was_modified &&
                    entry.remediation_status !== 'repaired'));
              const isResource =
                !isHallucination &&
                !isManualReview &&
                (entry.remediation_status === 'resource' || entry.label === 'resource');
              const isMetadataError =
                !isHallucination &&
                !isManualReview &&
                !isResource &&
                entry.label === 'metadata_error';
              const isFlaggedError =
                isHallucination ||
                isMetadataError ||
                (!isManualReview && !isResource && Boolean(entry.is_error));

              const styleDisplayTag = getStyleDisplayTag(selectedStyle);
              const isCodeStyle = selectedStyle === 'bibtex' || selectedStyle === 'ris';
              const formattedOutputText = deduplicateRepeatedVenue(entry.remediated_text);

              return (
                <div
                  key={entry.verdict_id}
                  data-testid={`remediation-entry-card-${entry.index}`}
                  data-verdict-label={entry.label}
                  data-remediation-status={entry.remediation_status || ''}
                  className="rounded-xl p-4 shadow-sm space-y-3 border transition-all bg-white dark:bg-slate-900 border-slate-200/90 dark:border-slate-800"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span
                        data-testid={`remediation-entry-index-${entry.index}`}
                        className={`px-2 py-0.5 rounded font-mono text-xs font-bold ${
                          isFlaggedError
                            ? 'text-red-600 dark:text-red-400 bg-slate-100 dark:bg-slate-800'
                            : isManualReview
                              ? 'text-amber-700 dark:text-amber-300 bg-amber-50 dark:bg-amber-950/70 border border-amber-200 dark:border-amber-800'
                              : isResource
                                ? 'text-violet-700 dark:text-violet-300 bg-violet-50 dark:bg-violet-950/70 border border-violet-200 dark:border-violet-800'
                                : 'bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300'
                        }`}
                      >
                        {formattedIndex}
                      </span>

                      {isHallucination ? (
                        <span className="inline-flex items-center gap-1.5 text-[11px] font-bold text-red-600 dark:text-red-400">
                          <XCircle className="h-3.5 w-3.5" />
                          {lang === 'vi'
                            ? 'Không tìm thấy nguồn — Cần kiểm tra lại bản gốc'
                            : 'Source Not Found — Manual Verification Required'}
                        </span>
                      ) : isManualReview ? (
                        <>
                          <span
                            data-testid={`remediation-status-manual-${entry.index}`}
                            className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-semibold bg-amber-50 dark:bg-amber-950/80 text-amber-700 dark:text-amber-300 border border-amber-200 dark:border-amber-800"
                          >
                            {isIncompleteMeta && <AlertTriangle className="h-3 w-3" />}
                            {isIncompleteMeta
                              ? lang === 'vi'
                                ? 'Cần bổ sung thủ công'
                                : 'Manual Completion Needed'
                              : lang === 'vi'
                                ? '⚠ Cần kiểm tra thủ công'
                                : '⚠ Manual Review Required'}
                          </span>
                          {isIncompleteMeta && (
                            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[10px] font-semibold bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 border border-slate-200 dark:border-slate-700">
                              {lang === 'vi'
                                ? 'Thiếu quy cách trích dẫn'
                                : 'Incomplete Reference'}
                            </span>
                          )}
                        </>
                      ) : isResource ? (
                        <span
                          data-testid={`remediation-status-resource-${entry.index}`}
                          className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-semibold bg-violet-50 dark:bg-violet-950/80 text-violet-700 dark:text-violet-300 border border-violet-200 dark:border-violet-800"
                        >
                          <Globe className="h-3 w-3" />
                          {lang === 'vi'
                            ? 'Trang web / Văn bản pháp luật'
                            : 'Web Page / Legal Document'}
                        </span>
                      ) : isMetadataError ? (
                        <>
                          <span className="inline-flex items-center gap-1 text-[11px] font-bold text-amber-700 dark:text-amber-300">
                            <AlertTriangle className="h-3 w-3 text-amber-600 dark:text-amber-400" />
                            {lang === 'vi'
                              ? 'Sai lệch thông tin cần chuẩn hóa'
                              : 'Details Mismatch'}
                          </span>
                          {entry.was_modified ? (
                            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-semibold bg-emerald-50 dark:bg-emerald-950/80 text-emerald-700 dark:text-emerald-300">
                              {lang === 'vi' ? '✓ Đã gợi ý chỉnh sửa' : '✓ Fix Suggested'}
                            </span>
                          ) : (
                            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-semibold bg-amber-50 dark:bg-amber-950/80 text-amber-700 dark:text-amber-300 border border-amber-200 dark:border-amber-800">
                              {lang === 'vi' ? '⚠ Cần bổ sung thủ công' : '⚠ Manual Completion Needed'}
                            </span>
                          )}
                        </>
                      ) : entry.was_modified || entry.remediation_status === 'repaired' ? (
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-semibold bg-amber-50 dark:bg-amber-950/80 text-amber-700 dark:text-amber-300">
                          <AlertTriangle className="h-3 w-3" />
                          {lang === 'vi' ? 'Đã bổ sung thông tin thiếu' : 'Details Completed'}
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-semibold bg-emerald-50 dark:bg-emerald-950/80 text-emerald-700 dark:text-emerald-300">
                          <CheckCircle2 className="h-3 w-3" />
                          {lang === 'vi' ? 'Đã xác minh & Định dạng chuẩn' : 'Verified & Formatted'}
                        </span>
                      )}

                      {(entry.diff_fields ?? [])
                        .filter(
                          (field) =>
                            !NON_BIBLIOGRAPHIC_DIFF_FIELDS.has(field.trim().toLowerCase()),
                        )
                        .map((field) => {
                          const fieldLabel = getFieldDisplayName(field, lang).replace(
                            /^the\s+/i,
                            '',
                          );
                          return (
                            <span
                              key={field}
                              className={`text-[11px] px-1.5 py-0.5 rounded ${
                                isFlaggedError
                                  ? 'text-red-600 dark:text-red-400 font-semibold'
                                  : 'text-[#3F3B33] dark:text-[#D5D0C6] bg-[#F4F2EC] dark:bg-[#26231C] font-medium'
                              }`}
                            >
                              {isFlaggedError
                                ? lang === 'vi'
                                  ? `Sửa: ${fieldLabel}`
                                  : `Fix: ${fieldLabel}`
                                : `+${fieldLabel}`}
                            </span>
                          );
                        })}
                      {entry.source_used && (
                        <span className="text-[11px] text-slate-500 dark:text-slate-400">
                          {lang === 'vi'
                            ? `Nguồn đối chiếu: ${getSourceDisplayName(entry.source_used, lang)}`
                            : `Matched via ${getSourceDisplayName(entry.source_used, lang)}`}
                        </span>
                      )}
                    </div>

                    <button
                      type="button"
                      onClick={() => handleCopy(entry.remediated_text, entry.verdict_id)}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md text-xs font-medium text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors"
                    >
                      <IconSwap
                        active={copiedKey === entry.verdict_id}
                        iconA={<Copy className="h-3.5 w-3.5" />}
                        iconB={<Check className="h-3.5 w-3.5 text-emerald-500" />}
                      />
                      <TextMorph
                        text={
                          copiedKey === entry.verdict_id
                            ? lang === 'vi'
                              ? 'Đã chép'
                              : 'Copied'
                            : lang === 'vi'
                              ? 'Sao chép'
                              : 'Copy'
                        }
                      />
                    </button>
                  </div>

                  {isHallucination && (
                    <div className="px-1 py-1 text-xs text-red-600 dark:text-red-400 flex items-start gap-2">
                      <XCircle className="h-4 w-4 text-red-600 dark:text-red-400 shrink-0 mt-0.5" />
                      <div>
                        <span className="font-bold">
                          {lang === 'vi'
                            ? 'Lưu ý — Chưa tìm thấy bản gốc: '
                            : 'Note — Source Not Found: '}
                        </span>
                        <span>
                          {cleanRemediationReasoning(entry.reasoning, lang) ||
                            (lang === 'vi'
                              ? 'Chưa tìm thấy bản ghi khớp trên các thư viện học thuật. Vui lòng kiểm tra lại bản gốc trước khi trích dẫn.'
                              : 'No matching record was found in academic libraries. Please manually verify the original publication before citing.')}
                        </span>
                      </div>
                    </div>
                  )}

                  <div className="grid grid-cols-1 lg:grid-cols-11 gap-3 items-stretch">
                    {/* Original Raw Text */}
                    <div className="lg:col-span-5 rounded-lg p-3 bg-slate-50 dark:bg-slate-950/70">
                      <div
                        className={`text-[10px] uppercase tracking-wider mb-1 font-semibold ${
                          isFlaggedError
                            ? 'text-red-600 dark:text-red-400'
                            : isManualReview
                              ? 'text-amber-700 dark:text-amber-400'
                              : isResource
                                ? 'text-violet-700 dark:text-violet-400'
                                : 'text-slate-400'
                        }`}
                      >
                        {isHallucination
                          ? lang === 'vi'
                            ? '✕ Trích dẫn chưa tìm thấy nguồn trong bài'
                            : '✕ Unmatched Reference in Document'
                          : isManualReview
                            ? lang === 'vi'
                              ? '⚠ Trích dẫn thiếu thông tin trong bài'
                              : '⚠ Incomplete Reference in Document'
                            : isResource
                              ? lang === 'vi'
                                ? 'Trang web / Văn bản trong bài'
                                : 'Web / Legal Source in Document'
                              : isMetadataError
                                ? lang === 'vi'
                                  ? '⚠ Trích dẫn sai lệch thông tin trong bài'
                                  : '⚠ Mismatched Entry in Document'
                                : lang === 'vi'
                                  ? 'Bản gốc trong bài viết'
                                  : 'Original in Document'}
                      </div>
                      <p
                        className={`text-xs sm:text-[13px] font-serif break-words leading-relaxed ${
                          isFlaggedError
                            ? 'text-red-600 dark:text-red-400 font-medium line-through decoration-red-500/60'
                            : 'text-slate-600 dark:text-slate-400'
                        }`}
                      >
                        {entry.original_raw}
                      </p>
                    </div>

                    <div
                      className={`hidden lg:flex lg:col-span-1 items-center justify-center ${
                        isHallucination
                          ? 'text-red-500'
                          : isManualReview
                            ? 'text-amber-500'
                            : isResource
                              ? 'text-violet-500'
                              : 'text-[#56524A] dark:text-[#B6B0A4]'
                      }`}
                    >
                      <ArrowRight className="h-4 w-4" />
                    </div>

                    {/* Suggested Formatted Output */}
                    <div className="lg:col-span-5 rounded-lg p-3 bg-slate-50 dark:bg-slate-950/70">
                      <div
                        className={`flex items-center justify-between text-[10px] uppercase tracking-wider mb-1 font-semibold ${
                          isHallucination
                            ? 'text-red-600 dark:text-red-400'
                            : isManualReview
                              ? 'text-amber-700 dark:text-amber-400'
                              : isResource
                                ? 'text-violet-700 dark:text-violet-400'
                                : isMetadataError
                                  ? entry.was_modified
                                    ? 'text-emerald-700 dark:text-emerald-400'
                                    : 'text-amber-700 dark:text-amber-400'
                                  : 'text-[#1C1A15] dark:text-[#F4F2EC]'
                        }`}
                      >
                        <span>
                          {isHallucination
                            ? lang === 'vi'
                              ? `✕ Không tìm thấy nguồn — Cần kiểm tra lại (${styleDisplayTag})`
                              : `✕ Source Not Found — Verify Manually (${styleDisplayTag})`
                            : isManualReview
                              ? lang === 'vi'
                                ? `⚠ Cần bổ sung thủ công (${styleDisplayTag})`
                                : `⚠ Manual Completion Needed (${styleDisplayTag})`
                              : isResource
                                ? lang === 'vi'
                                  ? `↗ Trang web / Văn bản (${styleDisplayTag})`
                                  : `↗ Web / Legal Source (${styleDisplayTag})`
                                : isMetadataError
                                  ? entry.was_modified
                                    ? lang === 'vi'
                                      ? `✓ Gợi ý sửa & Định dạng chuẩn (${styleDisplayTag})`
                                      : `✓ Suggested Fix & Format (${styleDisplayTag})`
                                    : lang === 'vi'
                                      ? `⚠ Cần bổ sung thủ công (${styleDisplayTag})`
                                      : `⚠ Manual Completion Needed (${styleDisplayTag})`
                                  : lang === 'vi'
                                    ? `Định dạng chuẩn gợi ý (${styleDisplayTag})`
                                    : `Suggested Format (${styleDisplayTag})`}
                        </span>
                        <BookOpen className="h-3 w-3" />
                      </div>
                      {isCodeStyle ? (
                        <pre
                          className={`text-xs font-mono whitespace-pre-wrap break-words leading-relaxed ${
                            isHallucination
                              ? 'text-red-600 dark:text-red-400 font-medium'
                              : 'text-slate-900 dark:text-slate-100'
                          }`}
                        >
                          {formattedOutputText}
                        </pre>
                      ) : (
                        <p
                          className={`text-xs sm:text-[13px] font-serif whitespace-pre-wrap break-words leading-relaxed ${
                            isHallucination
                              ? 'text-red-600 dark:text-red-400 font-medium'
                              : 'text-slate-900 dark:text-slate-100'
                          }`}
                        >
                          {formattedOutputText}
                        </p>
                      )}
                    </div>
                  </div>
                </div>
              );
            })
          )}
        </div>
      </div>
    </div>,
    document.body
  );
}
