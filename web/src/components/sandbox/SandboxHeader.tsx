import { BookOpenCheck, FileText, Library, LogIn, Sparkles } from 'lucide-react';
import { Link } from 'react-router-dom';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';

export type SandboxMode = 'raw_paste' | 'acl_studio';

interface Props {
  isVi: boolean;
  authenticated: boolean;
  mode: SandboxMode;
  onSwitch: (mode: SandboxMode) => void;
  busy: boolean;
}

export function SandboxHeader({ isVi, authenticated, mode, onSwitch, busy }: Props) {
  const pdf = mode === 'acl_studio';
  const modes = [
    { id: 'raw_paste', icon: Sparkles, label: isVi ? 'Kiểm tra nhanh' : 'Quick Check' },
    { id: 'acl_studio', icon: FileText, label: isVi ? 'Tạo bài mẫu PDF' : 'Sample PDF' },
  ] as const;

  return (
    <header
      data-testid="sandbox-studio-header"
      className="flex flex-wrap items-center justify-between gap-4 text-slate-900 dark:text-slate-50"
    >
      <div className="min-w-0 flex-auto space-y-2">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
          <h1 className="font-solva-serif text-[1.75rem] sm:text-[2.125rem] font-light tracking-tight">
            {pdf
              ? isVi
                ? 'Tạo bài mẫu PDF'
                : 'Sample paper builder'
              : isVi
                ? 'Kiểm tra trích dẫn'
                : 'Quick citation check'}
          </h1>
          <Badge variant="verified" data-testid="sandbox-corpus-badge" className="font-medium gap-1.5">
            <Library className="size-3.5" aria-hidden />
            {pdf
              ? isVi
                ? '128.000+ bài báo học thuật'
                : '128K+ scholarly papers'
              : isVi
                ? '15+ thư viện học thuật'
                : '15+ academic libraries'}
          </Badge>
        </div>
        <p
          data-testid="sandbox-studio-subtitle"
          className="text-sm text-muted-foreground leading-relaxed"
        >
          {pdf
            ? isVi
              ? 'Chọn bài từ thư viện 128.000+ bài báo học thuật để tạo và kiểm tra bản thảo.'
              : 'Build a manuscript from real papers and test how citation errors appear in a report.'
            : isVi
              ? 'Dán trực tiếp danh sách tài liệu tham khảo hoặc mã DOI để đối chiếu với nguồn gốc.'
              : 'Paste references or DOIs to check each citation against the original source.'}
        </p>
      </div>
      {authenticated ? (
        <div
          role="group"
          aria-label={isVi ? 'Chế độ làm việc' : 'Workspace mode'}
          data-testid="sandbox-mode-switcher"
          className="inline-flex w-full sm:w-auto items-stretch gap-1 p-1 rounded-2xl border border-border bg-slate-100 dark:bg-slate-800"
        >
          {modes.map(({ id, icon: Icon, label }) => (
            <button
              type="button"
              key={id}
              aria-pressed={mode === id}
              data-testid={id === 'raw_paste' ? 'sandbox-mode-raw-btn' : 'sandbox-mode-acl-btn'}
              onClick={() => onSwitch(id)}
              disabled={busy}
              className={cn(
                'flex flex-1 sm:flex-auto items-center justify-center gap-2 min-h-10 px-1 sm:px-4 min-w-0 rounded-xl text-xs sm:text-sm font-semibold transition-colors focus-visible:outline-offset-2 disabled:cursor-wait',
                mode === id
                  ? 'bg-primary text-primary-foreground shadow-sm'
                  : 'text-slate-600 dark:text-slate-300 hover:bg-white/80 dark:hover:bg-slate-700',
              )}
            >
              <Icon className="hidden min-[400px]:block size-4 shrink-0" aria-hidden />
              {label}
            </button>
          ))}
        </div>
      ) : (
        <Button asChild variant="outline" className="text-sm hidden sm:inline-flex">
          <Link to="/login?redirect=%2Fsandbox" data-testid="sandbox-guest-signin-cta">
            <LogIn className="size-4" aria-hidden />
            {isVi ? 'Đăng nhập để tạo PDF' : 'Sign in to build a PDF'}
          </Link>
        </Button>
      )}
    </header>
  );
}

export function GuestUpgrade({ isVi }: { isVi: boolean }) {
  return (
    <div
      data-testid="sandbox-guest-upgrade-strip"
      className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 text-sm text-muted-foreground"
    >
      <span className="flex gap-2 items-center">
        <BookOpenCheck className="size-4 shrink-0" aria-hidden />
        {isVi
          ? 'Đăng ký để kiểm tra toàn văn PDF, Word hoặc tạo bài mẫu.'
          : 'Check a full PDF or Word document, or build a sample paper.'}
      </span>
      <Link
        className="min-h-10 inline-flex items-center underline underline-offset-4 font-semibold text-foreground"
        to="/register?redirect=%2Fsandbox"
      >
        {isVi ? 'Tạo tài khoản miễn phí' : 'Create a free account'}
      </Link>
    </div>
  );
}
