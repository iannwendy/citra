import { useEffect, useRef, useState } from 'react';
import { AlertTriangle, Clock, Check, Copy, ListFilter, ArrowUp } from 'lucide-react';
import type { SandboxInstantVerifyResponse } from '@/api/client';
import { DecisionSupportBanner } from '@/components/DecisionSupportBanner';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { IconSwap, TextMorph } from '@/components/ui/transitions';
import { useToast } from '@/contexts/ToastContext';
import { getVerdictDisplay, normalizeMappingStatusKey } from '@/lib/academicTaxonomy';
import { isLegalStatuteVerdict } from '@/lib/verdictExplanation';
import { CitationResult } from './CitationResult';
import { copyTextSafely } from './verdict';

interface Props {
  instantResult: SandboxInstantVerifyResponse;
  lang: 'vi' | 'en';
  isResultStale: boolean;
  onEdit: () => void;
}
export function SandboxResults({ instantResult, lang, isResultStale, onEdit }: Props) {
  const isVi = lang === 'vi';
  const toast = useToast();
  const heading = useRef<HTMLHeadingElement>(null);
  const [onlyIssues, setOnlyIssues] = useState(false);
  const [copiedBibtex, setCopiedBibtex] = useState(false);
  useEffect(() => {
    heading.current?.focus({ preventScroll: true });
    heading.current?.scrollIntoView?.({ block: 'start' });
  }, []);
  async function copy(text: string) {
    const ok = await copyTextSafely(text);
    if (!ok)
      toast.error(
        isVi ? 'Trình duyệt đã chặn quyền sao chép.' : 'The browser blocked clipboard access.',
      );
    return ok;
  }
  async function handleCopyCombinedBibtex() {
    const text = instantResult.remediation?.combined_bibtex;
    if (text && (await copy(text))) {
      setCopiedBibtex(true);
      window.setTimeout(() => setCopiedBibtex(false), 2000);
    }
  }
  const resultsList = instantResult.results ?? [];
  const summaryMap = (instantResult.summary ?? {}) as Record<string, number | undefined>;
  const invalidInputCount = resultsList.filter((item) => Boolean(item.is_invalid_input)).length;
  const allInvalidInput = resultsList.length > 0 && invalidInputCount === resultsList.length;
  const verifiedCount = summaryMap.verified ?? 0;
  const hallucCount = summaryMap.suspected_hallucination ?? 0;
  const rawUnresolved =
    summaryMap.unresolved ?? resultsList.filter((item) => item.label === 'unresolved').length;
  const unresolvedCount = Math.max(0, rawUnresolved - invalidInputCount);
  const resItems = resultsList.filter((item) => item.label === 'resource');
  const resourceTotal = summaryMap.resource ?? resItems.length;
  const legalCount = resItems.filter((item) => isLegalStatuteVerdict(item)).length;
  const webCount = Math.max(0, resourceTotal - legalCount);
  const incompleteFromResults = resultsList.filter(
    (item) =>
      item.label === 'metadata_error' && (item.triggered_rules ?? []).includes('R-INCOMPLETE-METADATA'),
  ).length;
  const incompleteCount = summaryMap.incomplete_metadata ?? incompleteFromResults;
  const rawMetaErr = summaryMap.metadata_error ?? 0;
  const totalExpected = instantResult.total ?? resultsList.length;
  const sumIfSeparate =
    verifiedCount + rawMetaErr + incompleteCount + hallucCount + rawUnresolved + resourceTotal;
  const metadataErrorCount =
    incompleteCount > 0 &&
    (summaryMap.incomplete_metadata === undefined ||
      (totalExpected > 0 && sumIfSeparate > totalExpected))
      ? Math.max(0, rawMetaErr - incompleteCount)
      : rawMetaErr;

  const hasApplicableLayer1 = resultsList.some(
    (item) => normalizeMappingStatusKey(item.mapping_status) !== 'not_applicable',
  );

  const elapsedDisplay =
    typeof instantResult.elapsed_seconds === 'number' && instantResult.elapsed_seconds < 0.1
      ? '< 0.1s'
      : `${Number(instantResult.elapsed_seconds ?? 0).toFixed(1)}s`;

  const verifiedDisplay = getVerdictDisplay('verified', lang);
  const mismatchDisplay = getVerdictDisplay('metadata_error', lang);
  const notFoundDisplay = getVerdictDisplay('suspected_hallucination', lang);
  const unresolvedDisplay = getVerdictDisplay('unresolved', lang);

  const rows = resultsList.map((item, idx) => ({
    item,
    idx,
    needsReview:
      item.is_invalid_input ||
      item.is_retracted ||
      item.features?.is_retracted ||
      item.triggered_rules?.includes('R-RETRACTED-PAPER') ||
      (item.label !== 'verified' && item.label !== 'resource') ||
      !['matched', 'not_applicable'].includes(normalizeMappingStatusKey(item.mapping_status)),
  }));
  const issues = rows.filter((row) => row.needsReview);
  const visible = onlyIssues ? issues : rows;
  return (
    <Card
      data-testid="sandbox-instant-results"
      data-stale={isResultStale}
      className="p-4 sm:p-6 space-y-4"
    >
      <div className="flex flex-wrap justify-between gap-2 items-center">
        <div className="flex gap-3 items-center flex-wrap">
          <h2
            ref={heading}
            tabIndex={-1}
            className="text-2xl font-normal scroll-mt-24 lg:scroll-mt-14 focus:outline-none"
          >
            {isVi ? 'Kết quả đối chiếu' : 'Verification results'} ({resultsList.length})
          </h2>
          <Badge
            data-testid="sandbox-elapsed-badge"
            className="inline-flex items-center gap-1 bg-primary text-primary-foreground"
          >
            <Clock className="h-3 w-3 shrink-0" aria-hidden="true" />
            <span>{elapsedDisplay}</span>
          </Badge>
        </div>
        <Button type="button" variant="ghost" size="sm" className="min-h-10" onClick={onEdit}>
          <ArrowUp className="size-4" aria-hidden />
          {isVi ? 'Chỉnh sửa' : 'Edit input'}
        </Button>
      </div>
      {isResultStale && (
        <div
          role="status"
          data-testid="sandbox-stale-banner"
          className="flex items-center justify-between gap-2 px-3 py-2 rounded-xl border border-amber-200 dark:border-amber-800 bg-amber-50/90 dark:bg-amber-950/60 text-sm text-amber-900 dark:text-amber-200"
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

      <div className="flex flex-wrap gap-2 text-[13px] tabular-nums">
        {!allInvalidInput && resultsList.length > 0 && (
          <>
            {verifiedCount > 0 && (
              <span className="px-2.5 py-1 rounded-lg border bg-emerald-50 border-emerald-200 dark:bg-emerald-950 dark:border-emerald-800 text-emerald-700 dark:text-emerald-300 font-semibold">
                {verifiedDisplay.label}: {verifiedCount}
              </span>
            )}
            {metadataErrorCount > 0 && (
              <span className="px-2.5 py-1 rounded-lg border bg-amber-50 border-amber-200 dark:bg-amber-950 dark:border-amber-800 text-amber-800 dark:text-amber-300 font-semibold">
                {mismatchDisplay.label}: {metadataErrorCount}
              </span>
            )}
            {incompleteCount > 0 && (
              <span
                data-testid="sandbox-summary-incomplete"
                className="px-2.5 py-1 rounded-lg border bg-amber-100/80 border-amber-200 dark:bg-amber-950/80 dark:border-amber-800 text-amber-800 dark:text-amber-200 font-semibold"
              >
                {isVi ? 'Thiếu quy cách' : 'Incomplete Ref'}: {incompleteCount}
              </span>
            )}
            {hallucCount > 0 && (
              <span className="px-2.5 py-1 rounded-lg border bg-red-50 border-red-200 dark:bg-red-950 dark:border-red-800 text-red-700 dark:text-red-300 font-semibold">
                {notFoundDisplay.label}: {hallucCount}
              </span>
            )}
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
            {isVi ? 'Đầu vào chưa hợp lệ' : 'Invalid Input'}: {invalidInputCount}
          </span>
        )}

        {hasApplicableLayer1 && (
          <span
            data-testid="sandbox-summary-layer1"
            className="px-2.5 py-1 rounded-lg border bg-violet-50 border-violet-200 dark:bg-violet-950 dark:border-violet-800 text-violet-700 dark:text-violet-300 font-semibold"
          >
            {isVi ? 'Lỗi liên kết trong bài ↔ danh mục' : 'In-text ↔ Ref Linking Issues'}:{' '}
            {instantResult.summary.layer1_linking_issues}
          </span>
        )}
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2">
        {issues.length > 0 && issues.length < rows.length && (
          <Button
            type="button"
            variant={onlyIssues ? 'secondary' : 'outline'}
            size="sm"
            className="min-h-10 h-auto whitespace-normal"
            aria-pressed={onlyIssues}
            onClick={() => setOnlyIssues((prev) => !prev)}
          >
            <ListFilter className="size-4" aria-hidden />
            {isVi ? 'Chỉ mục cần xem lại' : 'Needs review only'} ({issues.length})
          </Button>
        )}
        {!isResultStale && !allInvalidInput && instantResult.remediation?.combined_bibtex && (
          <button
            type="button"
            data-testid="sandbox-copy-bibtex-btn"
            onClick={() => void handleCopyCombinedBibtex()}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs ml-auto min-h-10 font-semibold border border-slate-200 dark:border-slate-700 bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-[#FBFAF6] hover:bg-indigo-50 dark:hover:bg-slate-700 transition-colors cursor-pointer"
          >
            <IconSwap
              active={copiedBibtex}
              iconA={<Copy className="h-3.5 w-3.5 text-indigo-600 dark:text-[#FBFAF6]" />}
              iconB={<Check className="h-3.5 w-3.5 text-emerald-600 dark:text-emerald-300" />}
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

      {rows.length === 0 && (
        <p role="status" className="text-sm">
          {isVi
            ? 'Không nhận diện được trích dẫn. Hãy thử mỗi tài liệu một đoạn.'
            : 'No citations detected. Try one reference per paragraph.'}
        </p>
      )}
      {visible.length > 5 && (
        <p data-testid="sandbox-results-scroll-hint" className="text-xs text-muted-foreground">
          {isVi
            ? 'Cuộn để xem đủ ' + visible.length + ' kết quả'
            : 'Scroll to see all ' + visible.length + ' results'}
        </p>
      )}
      <div className="space-y-3">
        {visible.map(({ item, idx }) => (
          <CitationResult
            key={idx + '-' + item.index}
            rIdx={idx}
            lang={lang}
            instantResult={instantResult}
            stale={isResultStale}
            onCopy={copy}
          />
        ))}
      </div>
      <DecisionSupportBanner variant="compact" lang={lang} className="text-xs rounded-lg border p-3" />
    </Card>
  );
}
