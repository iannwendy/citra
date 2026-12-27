import { useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertTriangle,
  BookOpen,
  ChevronDown,
  Eraser,
  FileText,
  Loader2,
  Maximize2,
  MessageSquareQuote,
  Minimize2,
  Undo2,
  Zap,
} from 'lucide-react';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import { Textarea } from '@/components/ui/textarea';
import { cn } from '@/lib/utils';
import {
  CURATED_SANDBOX_EXAMPLES,
  DEFAULT_SAMPLE,
  GUEST_MAX_ENTRIES,
  MAX_ENTRIES,
  type referenceStats,
} from './references';

interface Props {
  authenticated: boolean;
  stats: ReturnType<typeof referenceStats>;
  isVi: boolean;
  text: string;
  onChange: (text: string) => void;
  claim: string;
  onClaimChange: (claim: string) => void;
  busy: boolean;
  retryIn: number;
  onVerify: () => void;
}

export function ReferenceEditor({
  authenticated,
  stats,
  isVi,
  text,
  onChange,
  claim,
  onClaimChange,
  busy,
  retryIn,
  onVerify,
}: Props) {
  const field = useRef<HTMLTextAreaElement>(null);
  // Keep the non-modal examples menu inside the page's main landmark.
  const [menuHost, setMenuHost] = useState<HTMLDivElement | null>(null);
  const [expanded, setExpanded] = useState(false);
  const [showClaim, setShowClaim] = useState(Boolean(claim));
  const [undoText, setUndoText] = useState<string | null>(null);
  const { chars, maxChars, count, overLength, overCount, invalid, claimTooLong, canSubmit } = stats;
  const canVerify = canSubmit && !busy && retryIn === 0;
  const locale = isVi ? 'vi-VN' : 'en-US';
  const sample = text === DEFAULT_SAMPLE || CURATED_SANDBOX_EXAMPLES.some((ex) => text === ex.text);
  const restore = (value: string) => {
    setUndoText(text && (!sample || !value) && text !== value ? text : null);
    onChange(value);
    if (field.current) {
      field.current.scrollTop = 0;
      if (!value) field.current.focus();
    }
  };

  return (
    <Card ref={setMenuHost} className="p-0">
      <form
        onSubmit={(event) => {
          event.preventDefault();
          if (canVerify) onVerify();
        }}
        onKeyDown={(event) => {
          if (
            event.key === 'Enter' &&
            (event.metaKey || event.ctrlKey) &&
            !event.nativeEvent.isComposing &&
            event.target instanceof HTMLTextAreaElement
          ) {
            event.preventDefault();
            if (canVerify) onVerify();
          }
        }}
      >
        <div className="p-3.5 sm:p-6 space-y-3 sm:space-y-4">
          <div className="flex flex-wrap gap-x-4 gap-y-2 items-center justify-between">
            <div className="flex items-center gap-2.5">
              <BookOpen className="size-5 text-muted-foreground" aria-hidden />
              <label htmlFor="sandbox-raw-textarea-input" className="text-base font-semibold">
                {isVi ? 'Tài liệu tham khảo' : 'References'}
              </label>
              {sample && (
                <Badge variant="secondary" className="font-medium">
                  {isVi ? 'Ví dụ' : 'Example'}
                </Badge>
              )}
            </div>
            <div className="flex items-center gap-1.5 flex-wrap">
              {undoText !== null && (
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  className="min-h-10 px-2"
                  disabled={busy}
                  onClick={() => {
                    restore(undoText);
                    setUndoText(null);
                  }}
                >
                  <Undo2 className="size-4" aria-hidden /> {isVi ? 'Hoàn tác' : 'Undo'}
                </Button>
              )}
              <DropdownMenu modal={false}>
                <DropdownMenuTrigger asChild>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    className="min-h-10 text-[13px]"
                    data-testid="sandbox-example-menu-btn"
                    disabled={busy}
                  >
                    {isVi ? 'Thử ví dụ' : 'Try example'}
                    <ChevronDown className="size-4" aria-hidden />
                  </Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent
                  portalContainer={menuHost}
                  tabIndex={0}
                  data-testid="sandbox-example-menu"
                  align="end"
                  collisionPadding={12}
                  className="w-80 max-w-[calc(100vw-24px)] max-h-[var(--radix-dropdown-menu-content-available-height)] overflow-y-auto"
                >
                  {CURATED_SANDBOX_EXAMPLES.map((ex) => (
                    <DropdownMenuItem
                      key={ex.id}
                      data-testid={'sandbox-example-option-' + ex.id}
                      onSelect={() => restore(ex.text)}
                      className="block py-2"
                    >
                      <span className="block font-semibold">{isVi ? ex.labelVi : ex.labelEn}</span>
                      <span className="block text-xs mt-1 text-muted-foreground">
                        {isVi ? ex.descVi : ex.descEn}
                      </span>
                    </DropdownMenuItem>
                  ))}
                </DropdownMenuContent>
              </DropdownMenu>
              <Button
                type="button"
                data-testid="sandbox-clear-btn"
                variant="ghost"
                size="sm"
                className="min-h-10 text-[13px] px-2.5"
                disabled={!text || busy}
                onClick={() => restore('')}
              >
                <Eraser className="size-4" aria-hidden />
                {isVi ? 'Xóa' : 'Clear'}
              </Button>
            </div>
          </div>

          <div
            className={cn(
              'border rounded-xl bg-slate-50/80 dark:bg-slate-950/70 focus-within:ring-2 focus-within:ring-focus-ring/75 transition-shadow',
              invalid ? 'border-red-500' : 'border-slate-300/90 dark:border-slate-700',
            )}
          >
            <textarea
              id="sandbox-raw-textarea-input"
              ref={field}
              data-testid="sandbox-raw-textarea"
              aria-describedby="reference-stats reference-formats"
              value={text}
              onChange={(e) => {
                onChange(e.target.value);
                setUndoText(null);
              }}
              aria-invalid={invalid}
              readOnly={busy}
              spellCheck={false}
              placeholder={
                isVi
                  ? 'Mỗi tài liệu một đoạn. Bạn cũng có thể dán DOI hoặc BibTeX.'
                  : 'Paste one reference per paragraph, a DOI or a BibTeX entry.'
              }
              className={cn(
                'block w-full rounded-t-xl resize-none bg-transparent px-3.5 sm:px-5 py-4 text-base sm:text-[15px] leading-6 text-foreground placeholder:text-muted-foreground focus:outline-none [overflow-wrap:anywhere]',
                expanded
                  ? 'h-[60dvh] min-h-72'
                  : authenticated
                    ? 'h-[clamp(10rem,25dvh,15rem)] sm:h-[14.5rem]'
                    : 'h-[clamp(9rem,24dvh,12rem)] sm:h-40',
              )}
            />
            <div
              id="reference-stats"
              className="flex gap-x-2 justify-between items-center px-3 sm:px-5 py-1.5 border-t border-border text-xs text-muted-foreground"
            >
              <div
                data-testid={authenticated ? 'sandbox-counts' : 'sandbox-guest-limits-bar'}
                className={cn(
                  'flex flex-wrap gap-x-3 sm:gap-x-4 gap-y-1 items-center tabular-nums',
                  invalid && 'font-semibold text-red-700 dark:text-red-300',
                )}
              >
                {count !== null && (
                  <span title={isVi ? 'Số trích dẫn ước tính' : 'Estimated number of citations'}>
                    {count} / {authenticated ? MAX_ENTRIES : GUEST_MAX_ENTRIES}{' '}
                    {isVi ? 'trích dẫn' : 'citations'}
                  </span>
                )}
                <span>
                  {chars.toLocaleString(locale)} / {maxChars.toLocaleString(locale)}{' '}
                  {isVi ? 'ký tự' : 'chars'}
                </span>
              </div>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                className="ml-auto shrink-0 size-10 sm:w-auto sm:h-9 p-0 sm:px-1.5 -mr-1.5 scroll-mb-4"
                aria-expanded={expanded}
                aria-controls="sandbox-raw-textarea-input"
                onClick={(event) => {
                  const toggle = event.currentTarget;
                  setExpanded((prev) => !prev);
                  requestAnimationFrame(() => toggle.scrollIntoView?.({ block: 'nearest' }));
                }}
              >
                {expanded ? (
                  <Minimize2 className="size-3.5" aria-hidden />
                ) : (
                  <Maximize2 className="size-3.5" aria-hidden />
                )}
                <span className="sr-only sm:not-sr-only">
                  {expanded ? (isVi ? 'Thu gọn' : 'Collapse') : isVi ? 'Mở rộng' : 'Expand'}
                </span>
              </Button>
            </div>
          </div>
          {!chars && (
            <p data-testid="sandbox-raw-empty-hint" className="text-sm text-muted-foreground">
              {isVi
                ? 'Nhập ít nhất một trích dẫn hoặc chọn một ví dụ để bắt đầu.'
                : 'Enter a citation or choose an example to start.'}
            </p>
          )}
          {(overLength || overCount) && (
            <div
              role="alert"
              data-testid={!authenticated ? 'sandbox-guest-limit-warning' : 'sandbox-limit-warning'}
              className="flex items-start gap-2 rounded-xl bg-amber-50 dark:bg-amber-950/50 text-amber-900 dark:text-amber-200 p-3 text-sm"
            >
              <AlertTriangle className="size-4 mt-0.5 shrink-0" aria-hidden />
              <p>
                {overLength
                  ? isVi
                    ? 'Rút gọn danh sách còn tối đa ' + maxChars.toLocaleString(locale) + ' ký tự.'
                    : 'Shorten the list to ' + maxChars.toLocaleString(locale) + ' characters or fewer.'
                  : authenticated
                    ? isVi
                      ? 'Mỗi lượt chỉ kiểm tra tối đa 20 mục đầu. Hãy chia danh sách thành các nhóm nhỏ hơn.'
                      : 'Only the first 20 entries can be checked. Split longer lists into smaller groups.'
                    : isVi
                      ? 'Khách có thể kiểm tra tối đa 3 trích dẫn mỗi lượt.'
                      : 'Guests can check up to 3 citations at a time.'}
                {!authenticated && (
                  <Link className="underline ml-1 font-semibold" to="/login?redirect=%2Fsandbox">
                    {isVi ? 'Đăng nhập để kiểm tra thêm' : 'Sign in to check more'}
                  </Link>
                )}
              </p>
            </div>
          )}
          <div
            id="reference-formats"
            className="flex flex-wrap gap-x-2 items-center text-[13px] text-muted-foreground"
          >
            <FileText className="size-4" aria-hidden /> APA, IEEE, Vancouver, DOI, BibTeX
          </div>
        </div>
        <div className="flex flex-col gap-3 py-3 sm:py-4 px-4 sm:px-6 border-t border-border bg-slate-50/60 dark:bg-slate-950/25 rounded-b-2xl">
          <div className="flex flex-wrap gap-x-4 gap-y-2 items-center justify-between">
            {authenticated ? (
              <Button
                type="button"
                data-testid="sandbox-claim-toggle"
                variant="ghost"
                className="h-auto min-h-11 px-2 -ml-2 text-left text-[13px] sm:text-sm whitespace-normal"
                aria-expanded={showClaim}
                aria-controls={showClaim ? 'sandbox-claim-panel' : undefined}
                onClick={() => setShowClaim((prev) => !prev)}
              >
                <MessageSquareQuote className="size-4 shrink-0" aria-hidden />
                <span>
                  {claim.trim()
                    ? isVi
                      ? 'Đã thêm nhận định'
                      : 'Claim included'
                    : isVi
                      ? 'Đối chiếu nhận định với tóm tắt (tùy chọn)'
                      : 'Check claim against abstract (optional)'}
                </span>
                <ChevronDown
                  className={cn('size-4 shrink-0 transition-transform', showClaim && 'rotate-180')}
                  aria-hidden
                />
              </Button>
            ) : (
              <span
                data-testid="sandbox-guest-badge"
                className="text-sm font-medium text-muted-foreground"
              >
                {isVi
                  ? 'Dùng thử miễn phí, không cần đăng ký'
                  : 'Free guest check · No sign-up required'}
              </span>
            )}
            {authenticated && showClaim && (
              <div
                id="sandbox-claim-panel"
                data-testid="sandbox-claim-panel"
                className="space-y-2 w-full"
              >
                <label htmlFor="sandbox-claim-context-input" className="text-sm font-medium">
                  {isVi
                    ? 'Dán câu có trích dẫn để xem tóm tắt bài gốc có ủng hộ nhận định đó không.'
                    : 'Paste the sentence that cites this source to see if the abstract supports your claim.'}
                </label>
                <Textarea
                  id="sandbox-claim-context-input"
                  data-testid="sandbox-claim-textarea"
                  rows={2}
                  value={claim}
                  readOnly={busy}
                  aria-invalid={claimTooLong}
                  className="text-base sm:text-sm"
                  onChange={(e) => onClaimChange(e.target.value)}
                  placeholder={
                    isVi
                      ? 'Theo Vaswani và cộng sự (2017), Transformer không cần mạng hồi quy.'
                      : 'Vaswani et al. (2017) showed that the Transformer dispenses with recurrence.'
                  }
                />
              </div>
            )}
            {claimTooLong && (
              <p role="alert" className="w-full text-sm text-red-700 dark:text-red-300">
                {isVi
                  ? 'Rút gọn nhận định còn tối đa 5.000 ký tự.'
                  : 'Shorten the claim to 5,000 characters or fewer.'}
              </p>
            )}
            <Button
              data-testid="sandbox-verify-submit-btn"
              type="submit"
              disabled={!canVerify}
              aria-keyshortcuts="Meta+Enter Control+Enter"
              className="w-full sm:w-auto sm:ml-auto min-h-11 h-auto px-5 whitespace-normal"
            >
              {busy ? (
                <Loader2 className="size-4 animate-spin" aria-hidden />
              ) : (
                <Zap className="size-4 text-amber-300 dark:text-amber-700" aria-hidden />
              )}
              {busy
                ? isVi
                  ? 'Đang kiểm tra...'
                  : 'Checking...'
                : retryIn > 0
                  ? isVi
                    ? 'Đợi ' + retryIn + 's'
                    : 'Retry in ' + retryIn + 's'
                  : isVi
                    ? 'Kiểm tra trích dẫn ngay'
                    : 'Check Citations Now'}
            </Button>
          </div>
        </div>
      </form>
    </Card>
  );
}
