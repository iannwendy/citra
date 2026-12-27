import { useRef } from 'react';
import type { SandboxAclPaperItem as Paper } from '@/api/client';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Select } from '@/components/ui/select';
import {
  ArrowDown,
  ChevronDown,
  Download,
  FileText,
  Loader2,
  RotateCcw,
  Shuffle,
  Wand2,
  Zap,
} from 'lucide-react';
import { cn } from '@/lib/utils';

const presets = [
  ['clean', 'clean', 'Original Record', 'Thư viện học thuật'],
  ['wrong_year', 'wrong-year', 'Wrong Year', 'Sai năm'],
  ['wrong_author', 'wrong-author', 'Wrong Author', 'Sai tác giả'],
  ['hallucinated', 'hallucinated', 'Unfound Source', 'Nguồn hư cấu'],
  ['year_mismatch_intext', 'intext-mismatch', 'Wrong In-Text Year', 'Lệch năm trong bài'],
  ['uncited_ref', 'uncited', 'Uncited Ref', 'Chưa trích dẫn'],
  ['orphan_intext', 'orphan', 'Missing Ref', 'Thiếu ở danh mục'],
] as const;

export type Preset = (typeof presets)[number][0];

interface Props {
  isVi: boolean;
  count: number;
  onCount: (count: number) => void;
  style: 'apa' | 'ieee';
  onStyle: (style: 'apa' | 'ieee') => void;
  title: string;
  onTitle: (title: string) => void;
  items: Paper[];
  onUpdate: <K extends keyof Paper>(idx: number, field: K, value: Paper[K]) => void;
  onPreset: (idx: number, preset: Preset) => void;
  onSample: () => void;
  onMistakes: () => void;
  onVerify: () => void;
  onDownload: () => void;
  onGenerate: () => void;
  sampling: boolean;
  downloading: boolean;
  generating: boolean;
  verifying: boolean;
  retryIn: number;
}

function PaperEditor({
  item,
  idx,
  isVi,
  onUpdate,
  onPreset,
}: Pick<Props, 'isVi' | 'onUpdate' | 'onPreset'> & { item: Paper; idx: number }) {
  const current = presets.find(([key]) => key === (item.mutation_preset || 'clean'));
  const status =
    current?.[0] === 'hallucinated'
      ? isVi
        ? 'Không tìm thấy nguồn'
        : 'Source Not Found'
      : current?.[0] === 'year_mismatch_intext'
        ? isVi
          ? 'Lệch năm trong bài'
          : 'In-text Year Mismatch'
        : current
          ? current[isVi ? 3 : 2]
          : isVi
            ? 'Đã chỉnh sửa'
            : 'Edited';
  const fields = [
    ['title', 'title', isVi ? 'Tiêu đề bài báo' : 'Paper title', 'sm:col-span-2'],
    [
      'authors_text',
      'authors',
      isVi ? 'Tác giả (phân cách bằng dấu chấm phẩy)' : 'Authors (separate with semicolons)',
      '',
    ],
    ['venue', 'venue', isVi ? 'Nơi công bố' : 'Publication venue', ''],
    ['doi', 'doi', 'DOI', ''],
    ['year', 'year', isVi ? 'Năm xuất bản' : 'Publication year', ''],
  ] as const;
  return (
    <details data-testid={'sandbox-paper-card-' + idx} className="group min-w-0" open={idx === 0}>
      <summary className="cursor-pointer list-none [&::-webkit-details-marker]:hidden flex gap-3 items-center px-3 sm:px-5 py-3 hover:bg-muted/70 focus-visible:outline-offset-[-3px]">
        <span
          data-testid={'sandbox-paper-index-' + idx}
          className="bg-primary text-primary-foreground text-xs tabular-nums font-semibold rounded-lg w-8 h-8 inline-flex items-center justify-center shrink-0"
        >
          {idx + 1}
        </span>
        <span className="min-w-0 flex-1 flex flex-wrap gap-x-3 gap-y-1 items-center justify-between">
          <span className="min-w-0 basis-64 grow font-medium text-sm [overflow-wrap:anywhere]">
            {item.title || (isVi ? 'Chưa có tiêu đề' : 'Untitled paper')}
          </span>
          <Badge variant={current?.[0] === 'clean' ? 'secondary' : 'warning'} className="font-medium">
            {status}
          </Badge>
        </span>
        <ChevronDown
          aria-hidden
          className="size-4 shrink-0 transition-transform group-open:rotate-180"
        />
      </summary>
      <div className="p-3 sm:p-5 space-y-4 bg-slate-50 dark:bg-slate-950/60 border-t border-border">
        <div
          className="flex flex-wrap gap-1.5"
          role="group"
          aria-label={isVi ? 'Tình huống trích dẫn' : 'Citation scenarios'}
        >
          {presets.map(([key, id, en, vi]) => (
            <Button
              key={key}
              type="button"
              size="sm"
              variant={current?.[0] === key ? 'default' : 'outline'}
              className="h-auto min-h-9 whitespace-normal"
              aria-pressed={current?.[0] === key}
              data-testid={'sandbox-preset-' + id + '-' + idx}
              onClick={() => onPreset(idx, key)}
            >
              {key === 'clean' && <RotateCcw aria-hidden className="size-3.5" />}
              {isVi ? vi : en}
            </Button>
          ))}
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          {fields.map(([key, id, label, span]) => (
            <label key={key} className={cn('space-y-1 min-w-0 block text-[13px] font-medium', span)}>
              <span>{label}</span>
              <Input
                data-testid={'sandbox-item-' + id + '-' + idx}
                value={item[key] ?? ''}
                className="text-base sm:text-sm"
                onChange={(e) => onUpdate(idx, key, e.target.value)}
              />
            </label>
          ))}
        </div>
        <div className="flex flex-wrap gap-x-5 gap-y-1 items-center text-[13px]">
          {(
            [
              [
                'cite_in_text',
                'cite-intext',
                isVi ? 'Có trích dẫn trong bài viết' : 'Cited in Body Text',
              ],
              [
                'include_in_references',
                'inc-ref',
                isVi ? 'Có trong Danh mục tham khảo' : 'Included in Bibliography',
              ],
            ] as const
          ).map(([key, id, label]) => (
            <label key={key} className="flex items-center gap-2 min-h-10 cursor-pointer">
              <input
                type="checkbox"
                className="size-4 accent-primary"
                data-testid={'sandbox-item-' + id + '-' + idx}
                checked={item[key]}
                onChange={(e) => onUpdate(idx, key, e.target.checked)}
              />
              {label}
            </label>
          ))}
          <label className="flex gap-2 items-center">
            {isVi ? 'Năm trong bài' : 'In-text year'}
            <Input
              data-testid={'sandbox-item-intext-year-' + idx}
              className="w-24 text-base sm:text-sm"
              value={item.in_text_year_override || ''}
              placeholder={item.year}
              onChange={(e) => onUpdate(idx, 'in_text_year_override', e.target.value)}
            />
          </label>
        </div>
      </div>
    </details>
  );
}

export function SamplePaperBuilder({
  isVi,
  count,
  onCount,
  style,
  onStyle,
  title,
  onTitle,
  items,
  onUpdate,
  onPreset,
  onSample,
  onMistakes,
  onVerify,
  onDownload,
  onGenerate,
  sampling,
  downloading,
  generating,
  verifying,
  retryIn,
}: Props) {
  const busy = sampling || downloading || generating || verifying;
  const hasItems = items.length > 0;
  const actions = useRef<HTMLDivElement>(null);
  const working = <Loader2 aria-hidden className="size-4 animate-spin shrink-0" />;
  return (
    <Card className="p-0">
      <fieldset disabled={busy} className="min-w-0 p-4 sm:p-6 space-y-5">
        <label className="block space-y-2 font-semibold text-sm">
          <span>{isVi ? 'Tiêu đề bản thảo' : 'Manuscript title'}</span>
          <Input
            data-testid="sandbox-manuscript-title-input"
            value={title}
            onChange={(e) => onTitle(e.target.value)}
            className="text-base sm:text-sm font-normal h-11"
          />
        </label>
        <div className="flex flex-wrap items-end gap-3">
          <label className="flex-1 min-w-[min(13rem,100%)] space-y-2 text-sm font-semibold">
            <span>{isVi ? 'Số bài báo' : 'Sample size'}</span>
            <Select
              data-testid="sandbox-acl-count-select"
              value={count}
              onChange={(e) => onCount(Number(e.target.value))}
              className="w-full pr-8 h-11 text-base sm:text-sm font-normal"
            >
              {[10, 12, 15, 20].map((n) => (
                <option key={n} value={n}>
                  {n} {isVi ? 'bài báo học thuật' : 'Scholarly Papers'}
                </option>
              ))}
            </Select>
          </label>
          <label className="flex-1 min-w-[min(13rem,100%)] space-y-2 text-sm font-semibold">
            <span>{isVi ? 'Chuẩn trích dẫn' : 'Citation style'}</span>
            <Select
              data-testid="sandbox-acl-style-select"
              value={style}
              onChange={(e) => onStyle(e.target.value === 'ieee' ? 'ieee' : 'apa')}
              className="w-full pr-8 h-11 text-base sm:text-sm font-normal"
            >
              <option value="apa">{isVi ? 'APA 7 (Tác giả, năm)' : 'APA 7 (Author, year)'}</option>
              <option value="ieee">{isVi ? 'IEEE (Đánh số)' : 'IEEE (Numbered)'}</option>
            </Select>
          </label>
          <Button
            type="button"
            data-testid="sandbox-random-acl-btn"
            onClick={onSample}
            variant={hasItems ? 'outline' : 'default'}
            className="h-auto min-h-11 whitespace-normal w-full sm:w-auto"
          >
            {sampling ? working : <Shuffle className="size-4 shrink-0" aria-hidden />}
            {isVi ? 'Lấy ngẫu nhiên ' + count + ' bài báo' : 'Sample ' + count + ' Random Papers'}
          </Button>
        </div>
        {!hasItems ? (
          <div className="rounded-xl bg-muted/70 p-4 sm:p-6 flex items-center gap-5">
            <div
              aria-hidden
              className="hidden sm:flex flex-col shrink-0 w-24 h-28 rotate-[-5deg] bg-white dark:bg-slate-900 border border-border shadow-sm rounded-md p-3 gap-1.5"
            >
              <span className="font-serif text-xs">{style === 'apa' ? 'APA 7' : 'IEEE'}</span>
              {[80, 100, 95, 60, 100, 90, 80].map((width, i) => (
                <span
                  key={i}
                  className={cn('rounded-full h-0.5 bg-muted-foreground/25', i === 4 && 'mt-2')}
                  style={{ width: width + '%' }}
                />
              ))}
            </div>
            <div className="space-y-1.5 max-w-prose">
              <h2 className="text-xl font-normal">
                {isVi ? 'Thử nghiệm với trích dẫn thật' : 'Practice with real references'}
              </h2>
              <p className="text-sm text-muted-foreground leading-relaxed">
                {isVi
                  ? 'Lấy mẫu bài báo, sửa thông tin hoặc tạo lỗi trích dẫn thường gặp. Bạn có thể tải PDF hoặc chạy kiểm tra toàn văn.'
                  : 'Sample papers to edit their details or introduce common citation errors. Then download the PDF or run a full check.'}
              </p>
            </div>
          </div>
        ) : (
          <>
            <div className="space-y-3">
              <div className="flex flex-wrap gap-2 items-center justify-between">
                <h2 className="text-xl font-normal">
                  {isVi ? 'Danh mục mẫu' : 'Sample references'} ({items.length})
                </h2>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  data-testid="sandbox-auto-inject-suite-btn"
                  className="h-auto min-h-10 whitespace-normal"
                  onClick={onMistakes}
                >
                  <Wand2 className="size-4 text-amber-700 dark:text-amber-300 shrink-0" aria-hidden />
                  {isVi ? 'Tạo nhanh bài mẫu có lỗi phổ biến' : 'Add Common Citation Mistakes'}
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  className="sm:hidden min-h-10"
                  onClick={() => {
                    actions.current?.focus({ preventScroll: true });
                    actions.current?.scrollIntoView?.({ block: 'center' });
                  }}
                >
                  <ArrowDown aria-hidden className="size-4" />
                  {isVi ? 'Đến phần tải và kiểm tra' : 'Skip to download & check'}
                </Button>
              </div>
              <div
                data-testid="sandbox-acl-items-list"
                className="rounded-xl border border-border divide-y divide-border sm:max-h-[min(62dvh,38rem)] sm:overflow-y-auto"
              >
                {items.map((item, idx) => (
                  <PaperEditor
                    key={String(item.paper_id) + '-' + idx}
                    item={item}
                    idx={idx}
                    isVi={isVi}
                    onUpdate={onUpdate}
                    onPreset={onPreset}
                  />
                ))}
              </div>
            </div>
            <p className="text-sm text-muted-foreground tabular-nums" aria-live="polite">
              {items.filter((i) => i.cite_in_text).length}{' '}
              {isVi ? 'trích dẫn trong bài' : 'in-text citations'} ·{' '}
              {items.filter((i) => i.include_in_references).length}{' '}
              {isVi ? 'mục tham khảo' : 'bibliography entries'}
            </p>
          </>
        )}
      </fieldset>
      {hasItems && (
        <div
          ref={actions}
          tabIndex={-1}
          role="group"
          aria-label={isVi ? 'Tải và kiểm tra' : 'Download and check'}
          className="flex flex-wrap gap-2 p-4 sm:px-6 bg-slate-50 dark:bg-slate-950/25 border-t border-border rounded-b-2xl"
        >
          <Button
            type="button"
            data-testid="sandbox-download-pdf-btn"
            variant="outline"
            className="w-full sm:w-auto min-h-11 h-auto whitespace-normal"
            disabled={busy || retryIn > 0}
            onClick={onDownload}
          >
            {downloading ? working : <Download className="size-4 shrink-0" aria-hidden />}
            {isVi ? 'Tải PDF mẫu' : 'Download sample PDF'}
          </Button>
          <Button
            type="button"
            data-testid="sandbox-verify-submit-btn"
            variant="outline"
            className="w-full sm:w-auto min-h-11 h-auto whitespace-normal sm:ml-auto"
            disabled={busy || retryIn > 0}
            onClick={onVerify}
          >
            {verifying ? working : <Zap className="size-4 shrink-0" aria-hidden />}
            {isVi ? 'Kiểm tra nhanh' : 'Quick Check'}
          </Button>
          <Button
            type="button"
            data-testid="sandbox-generate-verify-pdf-btn"
            className="w-full sm:w-auto min-h-11 h-auto whitespace-normal"
            disabled={busy || retryIn > 0}
            onClick={onGenerate}
          >
            {generating ? working : <FileText className="size-4 shrink-0" aria-hidden />}
            {isVi ? 'Tạo PDF và kiểm tra toàn văn' : 'Generate PDF & run full check'}
          </Button>
        </div>
      )}
    </Card>
  );
}
