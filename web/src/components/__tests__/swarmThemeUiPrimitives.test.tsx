import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, fireEvent, act, waitFor, cleanup } from '@testing-library/react';
import { useState } from 'react';
import { MemoryRouter } from 'react-router-dom';
import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs';
import { resolve } from 'node:path';
import vm from 'node:vm';
import i18n from '@/i18n';
import tailwindConfig from '../../../tailwind.config';
import { ThemeProvider, ThemeToggle, useTheme } from '@/contexts/ThemeContext';
import { ToastProvider, useToast } from '@/contexts/ToastContext';
import { AuthContext } from '@/contexts/AuthContext';
import { api, type User } from '@/api/client';
import { Switch } from '@/components/ui/switch';
import { Input } from '@/components/ui/input';
import { Select } from '@/components/ui/select';
import { Textarea } from '@/components/ui/textarea';
import { Label } from '@/components/ui/label';
import { Progress } from '@/components/ui/progress';
import { Table, TableHeader, TableRow, TableHead, TableBody, TableCell } from '@/components/ui/table';
import { Dialog, DialogContent, DialogTitle, DialogDescription } from '@/components/ui/dialog';
import { Sheet, SheetContent, SheetTitle, SheetDescription } from '@/components/ui/sheet';
import {
  AlertDialog,
  AlertDialogContent,
  AlertDialogTitle,
  AlertDialogDescription,
} from '@/components/ui/alert-dialog';
import { NumberPopIn } from '@/components/ui/transitions';
import { useExitPresence } from '@/hooks/useExitPresence';
import { DecisionSupportBanner } from '@/components/DecisionSupportBanner';
import { FileFormatIcon, FileFormatBadge } from '@/components/FileFormatIcon';
import { HelpModal } from '@/components/HelpModal';
import { ConfirmationModal } from '@/components/ConfirmationModal';
import { UpgradeModal } from '@/components/UpgradeModal';
import { VerdictBadge } from '@/components/VerdictBadge';
import { MappingStatusBadge } from '@/components/MappingStatusBadge';

const WEB_ROOT = resolve(__dirname, '../../..');

function makeUser(planTier: User['plan_tier'] = 'basic'): User {
  return {
    id: 11,
    username: 'academic_tester',
    email: 'tester@tdtu.edu.vn',
    full_name: 'Academic Tester',
    role: 'user',
    is_active: true,
    avatar_url: null,
    last_login_at: null,
    created_at: null,
    institution: 'TDTU',
    can_override_verdicts: false,
    plan_tier: planTier,
    billing_cycle: 'annual',
    subscription_status: 'active',
    cancel_at_period_end: false,
    current_period_end: null,
    quota: {
      monthly_uploads_used: 1,
      monthly_uploads_limit: planTier === 'ultra' ? 1000 : planTier === 'pro' ? 50 : 3,
      monthly_uploads_remaining: 2,
      max_file_size_mb: planTier === 'ultra' ? 100 : planTier === 'pro' ? 25 : 5,
      max_pages_per_pdf: planTier === 'ultra' ? 500 : planTier === 'pro' ? 100 : 15,
      max_citations_per_essay: planTier === 'ultra' ? 2000 : planTier === 'pro' ? 200 : 50,
      max_batch_files: planTier === 'ultra' ? 50 : planTier === 'pro' ? 10 : 1,
      allowed_export_formats: ['json'],
      allow_batch_upload: planTier !== 'basic',
      allow_deep_inspector: planTier !== 'basic',
      allow_serpapi_fallback: planTier === 'ultra',
      quota_reset_at: '2026-12-31T00:00:00Z',
    },
  };
}

describe('Stage A — Frontend Design System, Solva Theme/Contrast Tokens, FOUC, Motion & Shared UI Primitives', () => {
  beforeEach(async () => {
    localStorage.clear();
    document.documentElement.classList.remove('light', 'dark');
    document.documentElement.removeAttribute('data-theme-switching');
    Object.defineProperty(window, 'matchMedia', {
      writable: true,
      value: vi.fn().mockImplementation((query: string) => ({
        matches: false,
        media: query,
        onchange: null,
        addListener: vi.fn(),
        removeListener: vi.fn(),
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
        dispatchEvent: vi.fn(),
      })),
    });
    await i18n.changeLanguage('en');
  });

  afterEach(() => {
    delete (globalThis as { __CITRA_ENABLE_TEST_MOTION__?: boolean })
      .__CITRA_ENABLE_TEST_MOTION__;
    vi.useRealTimers();
    vi.restoreAllMocks();
    cleanup();
  });

  describe('1. RC-2 / THEME-01/02/08 / A11Y-02 / VISUAL-01/03/06 / SHARE-03 / PERF-09 CSS & Tailwind Invariants', () => {
    it('eliminates the blanket .dark .bg-indigo-600 !important hammer and defines --focus-ring, print light-paper, Sentient font-synthesis-weight: none, and dark elevated bevel', () => {
      const css = readFileSync(resolve(WEB_ROOT, 'src/index.css'), 'utf-8');

      // RC-2: blanket !important hammer must be gone
      expect(css).not.toMatch(/\.dark\s+\.bg-indigo-600\s*\{[^}]*!important/s);
      expect(css).not.toMatch(/\.dark\s+\.hover\\:bg-indigo-700:hover[^{]*\{[^}]*!important/s);

      // Scoped dark CTA rules without !important, pill count contrast, amber icon contrast, and dark focus rings
      expect(css).toContain("--focus-ring: 43 15% 10%;");
      expect(css).toContain("--focus-ring: 48 45% 97%;");
      expect(css).toContain("background-color: hsl(var(--primary));");
      expect(css).toContain("color: #b45309;");
      expect(css).toContain("--tw-ring-color: hsl(var(--focus-ring) / 0.9);");

      // VISUAL-01: Sentient never faux-bolds
      expect(css).toContain('font-synthesis-weight: none;');

      // VISUAL-06: dark elevated surface bevel
      expect(css).toContain('inset 0 1px 0 rgba(251, 250, 246, 0.05)');
      expect(css).toContain('dark:border-[#332F26]');

      // SHARE-03: @media print forces light paper & dark ink even on html.dark
      expect(css).toMatch(/@media print\s*\{[\s\S]*html\.dark[\s\S]*#ffffff[\s\S]*#1c1a15/);

      // ADMIN-10: native date inputs honor dark color-scheme
      expect(css).toContain("color-scheme: dark;");
    });

    it('excludes test files from Tailwind content globs ([PERF-09]) and exposes semantic focus-ring token', () => {
      const content = tailwindConfig.content as string[];
      expect(content).toContain('!./src/**/*.test.{ts,tsx}');
      expect(content).toContain('!./src/test-*.{ts,tsx}');

      const colors = tailwindConfig.theme?.extend?.colors as Record<string, unknown>;
      expect(colors['focus-ring']).toBe('hsl(var(--focus-ring) / <alpha-value>)');
    });

    it('keeps RESOURCE VerdictBadge strictly Violet (#8B5CF6 palette) and MappingStatusBadge responsive to i18n', async () => {
      await i18n.changeLanguage('en');
      const { container, rerender } = render(
        <div>
          <VerdictBadge verdict="RESOURCE" />
          <MappingStatusBadge status="matched" />
        </div>,
      );
      const resourceEl = container.querySelector('span[title]') as HTMLElement;
      expect(resourceEl.className).toContain('bg-violet-50');
      expect(resourceEl.className).toContain('border-violet-200');
      expect(resourceEl.innerHTML).toContain('text-violet-700');

      await i18n.changeLanguage('vi');
      rerender(
        <div>
          <VerdictBadge verdict="RESOURCE" />
          <MappingStatusBadge status="matched" />
        </div>,
      );
      expect(container.textContent).toContain('Nguồn Web / Văn bản');
      expect(container.textContent).toContain('Đã liên kết');
    });
  });

  describe('2. THEME-03 / Conflict Resolution #4 / RESP-09 / Blind Spot #5 — Zero-FOUC & Build Hardening', () => {
    it('theme-init.js applies .dark on first visit when localStorage.theme is null and OS prefers dark', () => {
      const scriptSrc = readFileSync(resolve(WEB_ROOT, 'public/theme-init.js'), 'utf-8');
      const meta = document.createElement('meta');
      meta.setAttribute('name', 'theme-color');
      meta.setAttribute('content', '#FBFAF6');
      document.head.appendChild(meta);

      Object.defineProperty(window, 'matchMedia', {
        writable: true,
        value: vi.fn().mockImplementation((query: string) => ({
          matches: query === '(prefers-color-scheme: dark)',
          media: query,
          addEventListener: vi.fn(),
          removeEventListener: vi.fn(),
        })),
      });

      expect(localStorage.getItem('theme')).toBeNull();
      vm.runInNewContext(scriptSrc, {
        window,
        document,
        localStorage,
        navigator,
      });

      expect(document.documentElement.classList.contains('dark')).toBe(true);
      expect(meta.getAttribute('content')).toBe('#141310');
      meta.remove();
    });

    it('ThemeProvider initializes resolvedTheme from DOM/matchMedia on Frame 1 and ThemeToggle sm hit target uses h-10 w-10 sm:h-8 sm:w-8', () => {
      document.documentElement.classList.add('dark');
      Object.defineProperty(window, 'matchMedia', {
        writable: true,
        value: vi.fn().mockImplementation((query: string) => ({
          matches: query === '(prefers-color-scheme: dark)',
          media: query,
          addEventListener: vi.fn(),
          removeEventListener: vi.fn(),
        })),
      });

      let initialIsDark: boolean | null = null;
      function Probe() {
        const { isDark } = useTheme();
        if (initialIsDark === null) initialIsDark = isDark;
        return <ThemeToggle size="sm" />;
      }

      render(
        <ThemeProvider defaultTheme="system">
          <Probe />
        </ThemeProvider>,
      );

      expect(initialIsDark).toBe(true);
      const btn = screen.getByRole('button');
      expect(btn.className).toContain('h-10 w-10 sm:h-8 sm:w-8');
      expect(btn.getAttribute('type')).toBe('button');
    });

    it('index.html has safe generic Open Graph tags + external theme-init.js, and vite.config.ts defines hashedThemeInitPlugin & experimentalMinChunkSize', () => {
      const indexHtml = readFileSync(resolve(WEB_ROOT, 'index.html'), 'utf-8');
      expect(indexHtml).toContain('<script src="/theme-init.js"></script>');
      expect(indexHtml).toContain('property="og:title"');
      expect(indexHtml).toContain('property="og:description"');
      const ogDescMatch = indexHtml.match(
        /property="og:description"[\s\S]*?content="([^"]+)"/,
      );
      expect(ogDescMatch?.[1]).toBeTruthy();
      expect(ogDescMatch?.[1]).not.toContain('R01–R30');

      const viteConfig = readFileSync(resolve(WEB_ROOT, 'vite.config.ts'), 'utf-8');
      expect(viteConfig).toContain('experimentalMinChunkSize: 10000');
      expect(viteConfig).toContain('hashedThemeInitPlugin');
      expect(viteConfig).toContain('slimMotionSplitPlugin');
      expect(viteConfig).toContain("'/src/components/ui/'");
      expect(viteConfig).toContain("'/src/components/ui/motion-features'");
      expect(viteConfig).toContain('features-max.mjs');

      const distIndexPath = resolve(WEB_ROOT, 'dist/index.html');
      const distAssetsDir = resolve(WEB_ROOT, 'dist/assets');
      if (existsSync(distIndexPath) && existsSync(distAssetsDir)) {
        const distHtml = readFileSync(distIndexPath, 'utf-8');
        const distAssets = readdirSync(distAssetsDir);
        const hasCurrentThemeInitAsset = distAssets.some((name) =>
          /^theme-init\.[0-9a-f]+\.js$/.test(name),
        );
        if (hasCurrentThemeInitAsset) {
          const motionChunk = distAssets.find((name) =>
            /^motion-features-.*\.js$/.test(name),
          );
          expect(motionChunk).toBeTruthy();
          if (motionChunk) {
            expect(statSync(resolve(distAssetsDir, motionChunk)).size).toBeGreaterThan(50_000);
            expect(distHtml).not.toContain(motionChunk);
          }
        }
      }
    });
  });

  describe('3. MOTION-01/02/05/07/09 & THEME-05 — Switch, NumberPopIn, Dead CSS Removal & Exit Presence', () => {
    it('Switch thumb animates smoothly via transition-transform without .t-toggle-thumb transition:none collision ([MOTION-01])', () => {
      const { container } = render(<Switch checked aria-label="Notifications" />);
      const thumb = container.querySelector('button[role="switch"] > span') as HTMLElement;
      expect(thumb.className).not.toContain('t-toggle-thumb');
      expect(thumb.className).toContain('transition-transform');
      expect(thumb.className).toContain('translate-x-5');

      const css = readFileSync(resolve(WEB_ROOT, 'src/styles/transitions-dev.css'), 'utf-8');
      expect(css).toContain('.t-toggle:not(.is-init) .t-toggle-thumb');
      expect(css).not.toContain('.t-clear-input');
    });

    it('NumberPopIn preserves spaces in "89.6 / 100" visually and keeps textContent 100% pure ([MOTION-07])', () => {
      (globalThis as { __CITRA_ENABLE_TEST_MOTION__?: boolean })
        .__CITRA_ENABLE_TEST_MOTION__ = true;
      const { container, rerender } = render(
        <NumberPopIn value="89.6 / 100" data-testid="cis-score" />,
      );
      const root = screen.getByTestId('cis-score');
      expect(root.textContent).toBe('89.6 / 100');

      const digits = Array.from(container.querySelectorAll('.t-digit'));
      const chars = digits.map((d) => d.getAttribute('data-char'));
      expect(chars).toEqual(['8', '9', '.', '6', '\u00A0', '/', '\u00A0', '1', '0', '0']);

      rerender(<NumberPopIn value="92.4 / 100" data-testid="cis-score" />);
      expect(root.textContent).toBe('92.4 / 100');
    });

    it('Input, Select, and Textarea remove transition-all, boost Light placeholder contrast >= 4.6:1, and add dark:[color-scheme:dark] for date inputs', () => {
      const { container } = render(
        <div>
          <Input type="date" data-testid="date-in" placeholder="Pick date" />
          <Select data-testid="sel-in">
            <option value="a">A</option>
          </Select>
          <Textarea data-testid="ta-in" placeholder="Notes" />
        </div>,
      );

      const inputEl = screen.getByTestId('date-in');
      const selectEl = screen.getByTestId('sel-in');
      const textareaEl = screen.getByTestId('ta-in');

      for (const el of [inputEl, selectEl, textareaEl]) {
        expect(el.className).not.toContain('transition-all');
        expect(el.className).toContain('focus-visible:ring-focus-ring');
      }
      expect(inputEl.className).toContain('placeholder:text-[#6B665D]');
      expect(inputEl.className).toContain('dark:[color-scheme:dark]');
      expect(textareaEl.className).toContain('placeholder:text-[#6B665D]');
      expect(container).toBeTruthy();
    });

    it('useExitPresence retains mounted=true with phase="closing" for 150ms across HelpModal, ConfirmationModal, Sheet, and AlertDialog ([MOTION-02])', () => {
      (globalThis as { __CITRA_ENABLE_TEST_MOTION__?: boolean })
        .__CITRA_ENABLE_TEST_MOTION__ = true;
      vi.useFakeTimers();

      const onConfirmSpy = vi.fn();
      const onCancelSpy = vi.fn();

      function ModalSuiteHarness() {
        const [open, setOpen] = useState(true);
        const presence = useExitPresence(open, 150);
        return (
          <div>
            <button type="button" onClick={() => setOpen(false)}>
              close-all
            </button>
            <div data-testid="hook-phase">{`${presence.mounted}:${presence.phase}`}</div>
            <HelpModal isOpen={open} onClose={() => setOpen(false)} />
            <ConfirmationModal
              isOpen={open}
              title="Delete entry?"
              message="Confirm action"
              onConfirm={onConfirmSpy}
              onCancel={() => {
                onCancelSpy();
                setOpen(false);
              }}
            />
            <Sheet open={open} onOpenChange={setOpen}>
              <SheetContent data-testid="exit-sheet">
                <SheetTitle>Sheet Title</SheetTitle>
                <SheetDescription>Sheet Desc</SheetDescription>
              </SheetContent>
            </Sheet>
            <AlertDialog open={open} onOpenChange={setOpen}>
              <AlertDialogContent data-testid="exit-alert">
                <AlertDialogTitle>Alert Title</AlertDialogTitle>
                <AlertDialogDescription>Alert Desc</AlertDialogDescription>
              </AlertDialogContent>
            </AlertDialog>
          </div>
        );
      }

      render(<ModalSuiteHarness />);
      expect(screen.getByTestId('hook-phase').textContent).toBe('true:open');
      expect(screen.getByTestId('exit-sheet').getAttribute('data-phase')).toBe('open');
      expect(screen.getByTestId('exit-alert').getAttribute('data-phase')).toBe('open');

      fireEvent.click(screen.getByText('close-all'));

      // During 150ms exit window, all overlays stay mounted in closing phase
      expect(screen.getByTestId('hook-phase').textContent).toBe('true:closing');
      expect(screen.getByTestId('exit-sheet').getAttribute('data-phase')).toBe('closing');
      expect(screen.getByTestId('exit-alert').getAttribute('data-phase')).toBe('closing');

      // ConfirmationModal buttons must be disabled & ignore duplicate clicks while closing
      const confirmCancelBtn = screen.getByTestId('confirmation-cancel-btn') as HTMLButtonElement;
      const confirmOkBtn = screen.getByTestId('confirmation-confirm-btn') as HTMLButtonElement;
      expect(confirmCancelBtn.disabled).toBe(true);
      expect(confirmOkBtn.disabled).toBe(true);
      fireEvent.click(confirmCancelBtn);
      fireEvent.click(confirmOkBtn);
      expect(onCancelSpy).not.toHaveBeenCalled();
      expect(onConfirmSpy).not.toHaveBeenCalled();

      act(() => {
        vi.advanceTimersByTime(160);
      });

      expect(screen.getByTestId('hook-phase').textContent).toBe('false:closed');
      expect(screen.queryByTestId('exit-sheet')).toBeNull();
      expect(screen.queryByTestId('exit-alert')).toBeNull();
    });
  });

  describe('4. A11Y-03/07/08/09/14, I18N-04/10/11, SANDBOX-13 & Conflict Resolution #1 — Shared UI & Modals', () => {
    it('DialogContent & SheetContent default aria-modal="true" and localize Close/Đóng sr-only labels', async () => {
      await i18n.changeLanguage('vi');
      render(
        <div>
          <Dialog open>
            <DialogContent data-testid="dlg-vi">
              <DialogTitle>Tiêu đề</DialogTitle>
              <DialogDescription>Mô tả</DialogDescription>
            </DialogContent>
          </Dialog>
          <Sheet open>
            <SheetContent data-testid="sheet-vi">
              <SheetTitle>Ngăn trượt</SheetTitle>
              <SheetDescription>Chi tiết</SheetDescription>
            </SheetContent>
          </Sheet>
        </div>,
      );

      expect(screen.getByTestId('dlg-vi').getAttribute('aria-modal')).toBe('true');
      expect(screen.getByTestId('sheet-vi').getAttribute('aria-modal')).toBe('true');
      expect(screen.getAllByText('Đóng').length).toBeGreaterThanOrEqual(2);
    });

    it('TableHead defaults scope="col", Progress forwards aria-valuenow/min/max, and Label uses leading-snug', () => {
      render(
        <div>
          <Label htmlFor="vn-field" data-testid="vn-label">
            Trường tiếng Việt ẨỮỆ
          </Label>
          <Progress value={64} aria-label="Verification progress" data-testid="prog-bar" />
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead data-testid="col-head">Citation</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              <TableRow>
                <TableCell>Vaswani et al., 2017</TableCell>
              </TableRow>
            </TableBody>
          </Table>
        </div>,
      );

      expect(screen.getByTestId('col-head').getAttribute('scope')).toBe('col');
      expect(screen.getByTestId('vn-label').className).toContain('leading-snug');
      const progress = screen.getByTestId('prog-bar');
      expect(progress.getAttribute('aria-valuenow')).toBe('64');
      expect(progress.getAttribute('aria-valuemin')).toBe('0');
      expect(progress.getAttribute('aria-valuemax')).toBe('100');
    });

    it('ToastContext stack toolbar uses warm dark slate (dark:bg-[#24221E] dark:text-[#FBFAF6]) instead of stark white pill ([SANDBOX-13])', () => {
      function TwoToastTrigger() {
        const toast = useToast();
        return (
          <button
            type="button"
            onClick={() => {
              toast.success('First', 'One');
              toast.info('Second', 'Two');
            }}
          >
            fire-two
          </button>
        );
      }

      render(
        <ToastProvider>
          <TwoToastTrigger />
        </ToastProvider>,
      );

      fireEvent.click(screen.getByText('fire-two'));
      const toolbar = screen.getByTestId('toast-stack-toolbar');
      expect(toolbar.className).toContain('dark:bg-[#24221E]');
      expect(toolbar.className).toContain('dark:text-[#FBFAF6]');
      expect(toolbar.className).not.toContain('dark:bg-[#FBFAF6]');
    });

    it('DecisionSupportBanner compact renders sleek 28px inline hairline strip without dismiss button in EN and VI (Conflict Resolution #1)', async () => {
      await i18n.changeLanguage('en');
      const { rerender } = render(<DecisionSupportBanner variant="compact" />);
      const banner = screen.getByTestId('decision-support-banner');
      expect(banner.className).toContain('min-h-[28px]');
      expect(banner.querySelector('button')).toBeNull();
      expect(banner.textContent).toContain('Academic Decision-Support Notice');

      await i18n.changeLanguage('vi');
      rerender(<DecisionSupportBanner variant="compact" />);
      expect(banner.textContent).toContain('Công cụ hỗ trợ rà soát học thuật');
      expect(banner.querySelector('button')).toBeNull();
    });

    it('FileFormatIcon & FileFormatBadge localize tooltips and ARIA labels in EN and VI ([I18N-04])', async () => {
      await i18n.changeLanguage('vi');
      const { rerender } = render(
        <div>
          <FileFormatIcon filename="thesis.pdf" size="md" />
          <FileFormatIcon filename="refs.bib" size="xs" />
          <FileFormatBadge filename="draft.docx" />
        </div>,
      );
      expect(screen.getByTestId('file-format-icon-pdf').getAttribute('aria-label')).toBe(
        'Tài liệu PDF',
      );
      expect(screen.getByTestId('file-format-icon-bib').getAttribute('title')).toContain(
        'Danh mục BibTeX',
      );
      expect(screen.getByTestId('file-format-badge-docx').getAttribute('aria-label')).toBe(
        'Tài liệu Word (.DOCX)',
      );

      await i18n.changeLanguage('en');
      rerender(
        <div>
          <FileFormatIcon filename="thesis.pdf" size="md" />
          <FileFormatIcon filename="refs.bib" size="xs" />
          <FileFormatBadge filename="draft.docx" />
        </div>,
      );
      expect(screen.getByTestId('file-format-icon-pdf').getAttribute('aria-label')).toBe(
        'PDF Document',
      );
    });

    it('HelpModal documents ?, J / K, and / report shortcuts cleanly with OS-aware modifier glyphs ([DASH-07]/[UX-01])', () => {
      render(<HelpModal isOpen onClose={vi.fn()} />);
      fireEvent.click(screen.getByRole('button', { name: /Keyboard Shortcuts/i }));

      const dialog = screen.getByRole('dialog');
      expect(dialog.textContent).toContain('?');
      expect(dialog.textContent).toContain('J');
      expect(dialog.textContent).toContain('K');
      expect(dialog.textContent).toContain('Move to next / previous citation in report');
      expect(dialog.textContent).toContain('Focus citation search input in report');
    });

    it('UpgradeModal announces errors with aria-live="polite", restores focus on close ([A11Y-03/08]), and uses polished academic VI copy ([I18N-10])', async () => {
      await i18n.changeLanguage('vi');
      vi.spyOn(api, 'createCheckoutSession').mockRejectedValueOnce(
        new Error('Checkout service unavailable'),
      );

      function UpgradeFocusHarness() {
        const [open, setOpen] = useState(false);
        return (
          <MemoryRouter>
            <AuthContext.Provider
              value={{
                user: makeUser('basic'),
                token: 'tok',
                isLoading: false,
                isAdmin: false,
                login: vi.fn(),
                logout: vi.fn(),
                refreshUser: vi.fn().mockResolvedValue(undefined),
              }}
            >
              <button
                type="button"
                data-testid="upgrade-trigger"
                onClick={() => setOpen(true)}
              >
                Open Upgrade
              </button>
              <UpgradeModal open={open} onOpenChange={setOpen} />
            </AuthContext.Provider>
          </MemoryRouter>
        );
      }

      render(<UpgradeFocusHarness />);
      const trigger = screen.getByTestId('upgrade-trigger');
      trigger.focus();
      expect(document.activeElement).toBe(trigger);

      fireEvent.click(trigger);
      const modal = screen.getByTestId('upgrade-modal');
      expect(modal.textContent).not.toContain('còn mở được không');
      expect(modal.textContent).toContain('khả năng truy cập đường dẫn, mã DOI');

      // Trigger checkout error -> announced inside aria-live="polite"
      fireEvent.click(screen.getByTestId('modal-upgrade-pro-btn'));
      const errBanner = await screen.findByTestId('upgrade-modal-error');
      expect(errBanner.getAttribute('role')).toBe('alert');
      expect(errBanner.parentElement?.getAttribute('aria-live')).toBe('polite');

      // Close modal -> focus restored back to triggering button (never dropped to document.body)
      fireEvent.click(screen.getByRole('button', { name: 'Đóng' }));
      await waitFor(() => {
        expect(screen.queryByTestId('upgrade-modal')).toBeNull();
      });
      expect(document.activeElement).toBe(trigger);
    });

    it('UpgradeModal renders accurate Ultra-tier badge, title, and description when opened for an Ultra user ([UPLOAD-02])', async () => {
      await i18n.changeLanguage('en');
      const { rerender } = render(
        <MemoryRouter>
          <AuthContext.Provider
            value={{
              user: makeUser('ultra'),
              token: 'tok',
              isLoading: false,
              isAdmin: false,
              login: vi.fn(),
              logout: vi.fn(),
              refreshUser: vi.fn().mockResolvedValue(undefined),
            }}
          >
            <UpgradeModal open={true} onOpenChange={vi.fn()} />
          </AuthContext.Provider>
        </MemoryRouter>,
      );

      const enModal = screen.getByTestId('upgrade-modal');
      expect(enModal.textContent).toContain('CURRENT CITRA ULTRA PLAN LIMITS');
      expect(enModal.textContent).toContain('You Are on Our Highest Plan (CITRA Ultra)');
      expect(enModal.textContent).not.toContain('UPGRADE TO CITRA PREMIUM');
      expect(enModal.textContent).not.toContain('You are currently on CITRA Pro');

      await i18n.changeLanguage('vi');
      rerender(
        <MemoryRouter>
          <AuthContext.Provider
            value={{
              user: makeUser('ultra'),
              token: 'tok',
              isLoading: false,
              isAdmin: false,
              login: vi.fn(),
              logout: vi.fn(),
              refreshUser: vi.fn().mockResolvedValue(undefined),
            }}
          >
            <UpgradeModal open={true} onOpenChange={vi.fn()} />
          </AuthContext.Provider>
        </MemoryRouter>,
      );

      const viModal = screen.getByTestId('upgrade-modal');
      expect(viModal.textContent).toContain('HẠN MỨC GÓI CITRA ULTRA HIỆN TẠI');
      expect(viModal.textContent).toContain('Bạn đang sử dụng gói cao nhất (CITRA Ultra)');
      expect(viModal.textContent).not.toContain('NÂNG CẤP TÀI KHOẢN CITRA PREMIUM');
    });

    it('Sheet and AlertDialog restore trigger focus on programmatic controlled close ([A11Y-03])', async () => {
      function ControlledOverlaysHarness() {
        const [sheetOpen, setSheetOpen] = useState(false);
        const [alertOpen, setAlertOpen] = useState(false);
        return (
          <div>
            <button
              type="button"
              data-testid="sheet-trigger"
              onClick={() => setSheetOpen(true)}
            >
              Open Sheet
            </button>
            <button
              type="button"
              data-testid="alert-trigger"
              onClick={() => setAlertOpen(true)}
            >
              Open Alert
            </button>
            <Sheet open={sheetOpen} onOpenChange={setSheetOpen}>
              <SheetContent data-testid="controlled-sheet">
                <SheetTitle>Sheet</SheetTitle>
                <SheetDescription>Body</SheetDescription>
                <button
                  type="button"
                  data-testid="programmatic-close-sheet"
                  onClick={() => setSheetOpen(false)}
                >
                  Done
                </button>
              </SheetContent>
            </Sheet>
            <AlertDialog open={alertOpen} onOpenChange={setAlertOpen}>
              <AlertDialogContent data-testid="controlled-alert">
                <AlertDialogTitle>Alert</AlertDialogTitle>
                <AlertDialogDescription>Confirm</AlertDialogDescription>
                <button
                  type="button"
                  data-testid="programmatic-close-alert"
                  onClick={() => setAlertOpen(false)}
                >
                  Confirm
                </button>
              </AlertDialogContent>
            </AlertDialog>
          </div>
        );
      }

      render(<ControlledOverlaysHarness />);

      const sheetBtn = screen.getByTestId('sheet-trigger');
      sheetBtn.focus();
      fireEvent.click(sheetBtn);
      expect(screen.getByTestId('controlled-sheet')).toBeTruthy();
      fireEvent.click(screen.getByTestId('programmatic-close-sheet'));
      await waitFor(() => {
        expect(screen.queryByTestId('controlled-sheet')).toBeNull();
      });
      expect(document.activeElement).toBe(sheetBtn);

      const alertBtn = screen.getByTestId('alert-trigger');
      alertBtn.focus();
      fireEvent.click(alertBtn);
      expect(screen.getByTestId('controlled-alert')).toBeTruthy();
      fireEvent.click(screen.getByTestId('programmatic-close-alert'));
      await waitFor(() => {
        expect(screen.queryByTestId('controlled-alert')).toBeNull();
      });
      expect(document.activeElement).toBe(alertBtn);
    });
  });
});
