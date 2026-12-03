import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { Routes, Route, useLocation } from 'react-router-dom';
import {
  api,
  type EssayStatus,
  type EssaySummary,
  type ApiError,
} from '@/api/client';
import i18n from '@/i18n';
import {
  renderWithProviders,
  makeUser,
  QUOTA_BY_TIER,
  screen,
  fireEvent,
  waitFor,
} from '@/test-utils';
import { DashboardPage } from '@/pages/DashboardPage';
import { HistoryPage } from '@/pages/HistoryPage';
import { UploadPage } from '@/pages/UploadPage';
import { ProcessingPage } from '@/pages/ProcessingPage';
import {
  BatchUploadPage,
  batchTiming,
} from '@/pages/BatchUploadPage';
import { EssaySortSelect } from '@/components/EssaySortSelect';
import { PageSkeleton } from '@/components/PageSkeleton';
import { StatCard } from '@/components/StatCard';

function makePdf(name: string, sizeBytes = 2048): File {
  return new File([new Uint8Array(sizeBytes)], name, {
    type: 'application/pdf',
  });
}

function makeEssay(overrides: Partial<EssaySummary> = {}): EssaySummary {
  return {
    id: 1,
    filename: 'Sample_Thesis.pdf',
    num_pages: 24,
    uploaded_at: '2026-11-20T08:30:00Z',
    user_id: 10,
    cis_score: 91.5,
    num_citations: 64,
    num_verdicts: 64,
    num_verified: 58,
    job_status: 'completed',
    ...overrides,
  };
}

function ReportLocationProbe() {
  const loc = useLocation();
  const state = loc.state as { returnTo?: string; returnLabel?: string } | null;
  return (
    <div data-testid="report-location-probe">
      {`${loc.pathname}|${state?.returnTo ?? ''}|${state?.returnLabel ?? ''}`}
    </div>
  );
}

function UploadDropStateProbe() {
  const loc = useLocation();
  const state = loc.state as { droppedFile?: File } | null;
  return (
    <div data-testid="upload-drop-probe">
      {`${loc.pathname}|${state?.droppedFile?.name ?? ''}`}
    </div>
  );
}

describe('Stage B — Workspace, History, Upload, Processing & Batch Upload Suite', () => {
  beforeEach(async () => {
    vi.restoreAllMocks();
    sessionStorage.clear();
    batchTiming.pollIntervalMs = 0;
    await i18n.changeLanguage('en');
    vi.spyOn(api, 'listMyClasses').mockResolvedValue([]);
    vi.spyOn(api, 'listEnrolledClasses').mockResolvedValue([]);
  });

  afterEach(() => {
    batchTiming.pollIntervalMs = 2000;
    sessionStorage.clear();
    vi.restoreAllMocks();
  });

  // =========================================================================
  // 1. DashboardPage (#62 Consensus + [DASH-02..06] + [HIST-01] + [UX-03])
  // =========================================================================
  describe('DashboardPage upgrades', () => {
    it('renders dynamic CIS band color (Academic Sky for 70-84), locale number formatting, compact 1-line Verdict Distribution bar, Citations column, 10-row cap, and report returnTo state', async () => {
      const twelveEssays: EssaySummary[] = Array.from({ length: 12 }, (_, idx) =>
        makeEssay({
          id: idx + 1,
          filename: `Paper_${String(idx + 1).padStart(2, '0')}.pdf`,
          uploaded_at: `2026-11-${String(20 - idx).padStart(2, '0')}T10:00:00Z`,
          cis_score: 76.4,
          num_citations: 64,
          num_verdicts: 64,
          num_verified: 44,
        }),
      );
      vi.spyOn(api, 'listEssays').mockResolvedValue(twelveEssays);
      vi.spyOn(api, 'getEssayStats').mockResolvedValue({
        total_essays: 12,
        total_citations: 2145,
        verified: 1800,
        metadata_error: 210,
        suspected_hallucination: 55,
        unresolved: 30,
        resource: 50,
      });

      const { container } = renderWithProviders(
        <Routes>
          <Route path="/dashboard" element={<DashboardPage />} />
          <Route path="/verification/report/:id" element={<ReportLocationProbe />} />
        </Routes>,
        { user: makeUser('user', 'pro'), initialRoute: '/dashboard' },
      );

      // Locale number formatting (EN: 2,145)
      await waitFor(() => expect(screen.getByText('2,145')).toBeDefined());

      // Dynamic Avg CIS color for 76.4 -> Academic Sky (sky-700)
      const cisKpiVal = screen.getByTestId('dashboard-kpi-value-cis');
      expect(cisKpiVal.className).toContain('text-sky-700');

      // Compact 1-line Verdict Distribution bar renders all canonical segments incl. Web/Legal
      const distBar = await screen.findByTestId('dashboard-verdict-distribution');
      expect(distBar.textContent).toContain('Verified');
      expect(distBar.textContent).toContain('Details Mismatch');
      expect(distBar.textContent).toContain('Source Not Found');
      expect(distBar.textContent).toContain('Web / Legal Source');

      // Recent Activity capped at 10 rows with "View all 12 in History" link
      const rowLinks = container.querySelectorAll('[data-testid^="dashboard-essay-link-"]');
      expect(rowLinks.length).toBe(10);
      expect(screen.getByTestId('dashboard-view-all-history').getAttribute('href')).toBe('/history');
      expect(screen.getByTestId('dashboard-view-all-history').textContent).toContain('12');

      // Citations column replaces Pages ("44/64 verified") & filename uses Onest font-sans font-medium
      expect(screen.getByTestId('dashboard-essay-citations-1').textContent).toBe('44/64 verified');
      const firstFileLink = screen.getByTestId('dashboard-essay-link-1');
      expect(firstFileLink.className).toContain('font-sans');
      expect(firstFileLink.className).toContain('font-medium');
      expect(firstFileLink.className).not.toContain('font-display');

      // Clicking into a report passes explicit router state={{ returnTo: '/dashboard', returnLabel }}
      fireEvent.click(firstFileLink);
      expect(await screen.findByTestId('report-location-probe')).toBeDefined();
      expect(screen.getByTestId('report-location-probe').textContent).toBe(
        '/verification/report/1|/dashboard|Dashboard',
      );
    });

    it('enforces [DASH-02] delete ownership gating, Teacher Owner/Class badges, [DASH-04] 0-citation neutral badge, and [HIST-01] NFD Vietnamese search', async () => {
      const nfdFilename = 'Lê Anh Cường_Thesis.pdf'.normalize('NFD');
      vi.spyOn(api, 'listEssays').mockResolvedValue([
        makeEssay({
          id: 11,
          filename: nfdFilename,
          user_id: 10, // student essay
          owner_username: 'student_cuong',
          class_name: 'CS501 Capstone',
          cis_score: 88,
          num_citations: 30,
          num_verified: 28,
        }),
        makeEssay({
          id: 12,
          filename: 'Scanned_Zero_Citations.pdf',
          user_id: 2, // teacher's own essay
          owner_username: 'lecturer1',
          cis_score: 0,
          num_citations: 0,
          num_verdicts: 0,
          num_verified: 0,
        }),
      ]);
      vi.spyOn(api, 'getEssayStats').mockRejectedValue(new Error('404'));

      renderWithProviders(<DashboardPage />, {
        user: makeUser('teacher', 'pro', { id: 2 }),
      });

      await waitFor(() =>
        expect(screen.getByTestId('dashboard-essay-link-11')).toBeDefined(),
      );

      // [DASH-02]: Teacher CANNOT delete student's essay (id=11, user_id=10), CAN delete own essay (id=12, user_id=2)
      expect(screen.queryByRole('button', { name: `Delete ${nfdFilename}` })).toBeNull();
      expect(screen.getByRole('button', { name: 'Delete Scanned_Zero_Citations.pdf' })).toBeDefined();
      expect(screen.getByTestId('dashboard-owner-badge-11').textContent).toContain('student_cuong');
      expect(screen.getByTestId('dashboard-class-badge-11').textContent).toContain('CS501 Capstone');

      // [DASH-04]: 0-citation completed doc shows neutral "No citations" instead of crimson 0.0 / 100
      const zeroBadge = screen.getByTestId('essay-cis-12');
      expect(zeroBadge.textContent).toBe('No citations');
      expect(zeroBadge.className).not.toContain('rose');

      // [HIST-01]: NFC search "Lê Anh Cường" matches NFD macOS filename
      const searchInput = screen.getByLabelText('Search documents');
      fireEvent.change(searchInput, { target: { value: 'Lê Anh Cường'.normalize('NFC') } });
      expect(screen.getByTestId('dashboard-essay-link-11')).toBeDefined();
      expect(screen.queryByTestId('dashboard-essay-link-12')).toBeNull();
    });

    it('renders [DASH-03]/[EDGE-08] Error Recovery card with Retry button, — KPIs, and never shows "No documents yet" on API failure', async () => {
      const listSpy = vi
        .spyOn(api, 'listEssays')
        .mockRejectedValueOnce(new Error('API 429: Too Many Requests'))
        .mockResolvedValueOnce([makeEssay({ id: 50, filename: 'Recovered.pdf' })]);

      renderWithProviders(<DashboardPage />, { user: makeUser('user', 'pro') });

      const recovery = await screen.findByTestId('dashboard-error-recovery');
      expect(recovery).toBeDefined();
      expect(screen.queryByText(/No documents yet/i)).toBeNull();
      expect(screen.getByTestId('dashboard-kpi-value-documents').textContent).toBe('—');
      expect(screen.getByTestId('dashboard-kpi-value-citations').textContent).toBe('—');
      expect(screen.getByTestId('dashboard-kpi-value-cis').textContent).toBe('—');
      expect(screen.getByTestId('dashboard-kpi-value-verified').textContent).toBe('—');

      fireEvent.click(screen.getByTestId('dashboard-retry-btn'));
      expect(await screen.findByTestId('dashboard-essay-link-50')).toBeDefined();
      expect(listSpy).toHaveBeenCalledTimes(2);
    });

    it('renders 0px-at-rest window drag-over overlay handing off to /upload and empty-state role CTAs (#62 + [UX-03])', async () => {
      vi.spyOn(api, 'listEssays').mockResolvedValue([]);

      const { unmount } = renderWithProviders(
        <Routes>
          <Route path="/dashboard" element={<DashboardPage />} />
          <Route path="/upload" element={<UploadDropStateProbe />} />
        </Routes>,
        { user: makeUser('teacher', 'pro'), initialRoute: '/dashboard' },
      );

      // Empty-state drop-ready card renders Teacher CTAs
      expect(await screen.findByTestId('dashboard-empty-state')).toBeDefined();
      expect(screen.getByTestId('dashboard-empty-teacher-classes-cta')).toBeDefined();
      expect(screen.queryByTestId('dashboard-drop-overlay')).toBeNull();

      // Window dragenter reveals overlay; dropping a PDF navigates to /upload with droppedFile in state
      const file = makePdf('Dragged_Thesis.pdf');
      const dragEnterEvt = new Event('dragenter', { bubbles: true, cancelable: true });
      Object.defineProperty(dragEnterEvt, 'dataTransfer', {
        value: { types: ['Files'], files: [file] },
      });
      fireEvent(window, dragEnterEvt);
      expect(screen.getByTestId('dashboard-drop-overlay')).toBeDefined();

      const dropEvt = new Event('drop', { bubbles: true, cancelable: true });
      Object.defineProperty(dropEvt, 'dataTransfer', {
        value: { types: ['Files'], files: [file] },
      });
      fireEvent(window, dropEvt);

      expect(await screen.findByTestId('upload-drop-probe')).toBeDefined();
      expect(screen.getByTestId('upload-drop-probe').textContent).toBe(
        '/upload|Dragged_Thesis.pdf',
      );
      unmount();

      // Admin empty state renders Admin CTAs
      renderWithProviders(<DashboardPage />, { user: makeUser('admin') });
      expect(await screen.findByTestId('dashboard-empty-admin-users-cta')).toBeDefined();
    });
  });

  // =========================================================================
  // 2. HistoryPage & EssaySortSelect ([HIST-01..06], [EDGE-07/08])
  // =========================================================================
  describe('HistoryPage & EssaySortSelect upgrades', () => {
    it('syncs q, band, type, sort, page to URL query params, shows live chip counts, accurate range copy, removes duplicate mini icon, and adds datetime tooltip', async () => {
      const eighteenEssays: EssaySummary[] = Array.from({ length: 18 }, (_, i) =>
        makeEssay({
          id: i + 1,
          filename:
            i === 0
              ? 'Lê Anh Cường_Chapter1.pdf'.normalize('NFD')
              : i === 1
                ? 'Methods.docx'
                : `Thesis_${String(i + 1).padStart(2, '0')}.pdf`,
          uploaded_at: `2026-11-${String(25 - i).padStart(2, '0')}T14:15:00Z`,
          cis_score: i < 10 ? 92 : 76,
          user_id: i === 0 ? 10 : 99,
          owner_username: i === 0 ? 'student1' : 'other_student',
          class_name: 'NLP-2026',
        }),
      );
      vi.spyOn(api, 'listEssays').mockResolvedValue(eighteenEssays);
      const scrollSpy = vi.spyOn(window, 'scrollTo').mockImplementation(() => {});

      const { container } = renderWithProviders(
        <Routes>
          <Route path="/history" element={<HistoryPage />} />
          <Route path="/verification/report/:id" element={<ReportLocationProbe />} />
        </Routes>,
        {
          user: makeUser('teacher', 'pro', { id: 2 }),
          initialRoute: '/history',
        },
      );

      // Page 1 shows accurate range "Showing 1–15 of 18 documents"
      await waitFor(() =>
        expect(screen.getByTestId('history-range-summary').textContent).toContain(
          'Showing 1–15 of 18 documents',
        ),
      );

      // Live counts inside filter chips + [THEME-04] WCAG AA active chip contrast
      expect(screen.getByTestId('history-cis-count-excellent').textContent).toBe('10');
      expect(screen.getByTestId('history-cis-count-good').textContent).toBe('8');
      expect(screen.getByTestId('history-format-count-docx').textContent).toBe('1');

      const goodChip = screen.getByRole('button', { name: /70–84/ });
      fireEvent.click(goodChip);
      expect(goodChip.className).toContain('bg-sky-700');
      expect(goodChip.className).not.toContain('bg-sky-600');
      const criticalChip = screen.getByRole('button', { name: /< 50/ });
      fireEvent.click(criticalChip);
      expect(criticalChip.className).toContain('dark:bg-rose-400');
      expect(criticalChip.className).toContain('dark:text-slate-950');
      fireEvent.click(screen.getByRole('button', { name: /^All\s+18$/ }));

      // [HIST-04]: Only 1 FileFormatIcon per card (no duplicate xs icon in format pill)
      const firstCard = container.querySelectorAll('[data-testid="essay-item"]')[0];
      expect(firstCard.querySelectorAll('[data-testid^="file-format-icon"]').length).toBeLessThanOrEqual(1);

      // [HIST-05]: Full datetime tooltip on upload date
      const dateSpan = screen.getByTestId('history-date-1');
      expect(dateSpan.getAttribute('title')).toMatch(/2026.*14:15|21:15/);

      // [DASH-02]: Teacher sees Owner/Class badges and NO delete button on student essays
      expect(screen.getByTestId('history-owner-badge-1').textContent).toContain('student1');
      expect(screen.getByTestId('history-class-badge-1').textContent).toContain('NLP-2026');
      expect(screen.queryByRole('button', { name: /Delete.*Thesis_03/i })).toBeNull();

      // [HIST-03]: Click Next Page -> updates range to 16–18 and scrolls to top
      fireEvent.click(screen.getByTestId('history-next-page'));
      expect(screen.getByTestId('history-range-summary').textContent).toContain(
        'Showing 16–18 of 18 documents',
      );
      expect(scrollSpy).toHaveBeenCalled();

      // [HIST-01] + [HIST-02]: Search NFC "Lê Anh Cường" matches NFD macOS filename and passes returnTo query URL on report click
      const searchInput = screen.getByLabelText('Search documents');
      fireEvent.change(searchInput, { target: { value: 'Lê Anh Cường'.normalize('NFC') } });
      await waitFor(() =>
        expect(screen.getByTestId('history-range-summary').textContent).toContain(
          'Showing 1–1 of 1 document (18 total)',
        ),
      );
      fireEvent.click(screen.getAllByTestId('essay-item')[0]);
      const probe = await screen.findByTestId('report-location-probe');
      expect(probe.textContent).toContain('/verification/report/1|/history?q=');
    });

    it('shows Error Recovery with Retry on API failure and aligns EssaySortSelect labels ([EDGE-08], [HIST-06])', async () => {
      vi.spyOn(api, 'listEssays').mockRejectedValue(new Error('API 429: Rate limit'));

      const { unmount } = renderWithProviders(<HistoryPage />, {
        user: makeUser('user', 'pro'),
      });
      expect(await screen.findByTestId('history-error-recovery')).toBeDefined();
      expect(screen.getByTestId('history-retry-btn')).toBeDefined();
      expect(screen.queryByText(/No documents yet/i)).toBeNull();
      unmount();

      // [HIST-06]: EssaySortSelect labels in EN & VI
      const { unmount: uEn } = renderWithProviders(
        <EssaySortSelect value="date_desc" onChange={vi.fn()} />,
      );
      expect(screen.getByTestId('essay-sort-select').textContent).toContain(
        'Citation Score: High → Low',
      );
      uEn();

      await i18n.changeLanguage('vi');
      renderWithProviders(<EssaySortSelect value="date_desc" onChange={vi.fn()} />);
      expect(screen.getByTestId('essay-sort-select').textContent).toContain(
        'Điểm trích dẫn: Cao → Thấp',
      );
    });
  });

  // =========================================================================
  // 3. UploadPage ([UPLOAD-01..06], [VISUAL-01])
  // =========================================================================
  describe('UploadPage upgrades', () => {
    it('resets file input on selection and removal ([UPLOAD-01]), validates 0-byte & Ultra >100MB immediately without green Ready badge ([UPLOAD-02/06]), submits class code on Enter ([UPLOAD-04/05]), and accepts Dashboard droppedFile state', async () => {
      const joinSpy = vi.spyOn(api, 'joinClassByCode').mockResolvedValue({
        id: 77,
        name: 'Research Seminar',
        description: null,
        teacher_id: 2,
        teacher_username: 'dr_minh',
        join_code: 'CITRA-2026',
        created_at: '2026-10-01T00:00:00Z',
        student_count: 10,
        essay_count: 5,
      });

      const { container } = renderWithProviders(
        <Routes>
          <Route path="/upload" element={<UploadPage />} />
        </Routes>,
        {
          user: makeUser('user', 'ultra'),
          initialRoute: '/upload',
        },
      );

      // [VISUAL-01]: H1 uses font-solva-serif font-light (not faux-bold)
      const h1 = screen.getByRole('heading', { level: 1 });
      expect(h1.className).toContain('font-solva-serif');
      expect(h1.className).toContain('font-light');
      expect(h1.className).not.toContain('font-bold');

      // [UPLOAD-04]: KeyRound icon has z-10 above input
      expect(screen.getByTestId('join-class-key-icon').getAttribute('class') ?? '').toContain('z-10');

      // [UPLOAD-05]: Pressing Enter submits join class code
      const codeInput = screen.getByTestId('join-class-code-input');
      fireEvent.change(codeInput, { target: { value: 'CITRA-2026' } });
      fireEvent.keyDown(codeInput, { key: 'Enter' });
      await waitFor(() => expect(joinSpy).toHaveBeenCalledWith('CITRA-2026'));

      // [UPLOAD-06]: 0-byte file shows immediate error and NEVER shows green Ready badge
      const input = container.querySelector('#upload-file-input') as HTMLInputElement;
      fireEvent.change(input, { target: { files: [makePdf('empty.pdf', 0)] } });
      expect(screen.getByTestId('upload-file-invalid-badge').textContent).toContain('Empty file');
      expect(screen.queryByTestId('upload-file-ready-badge')).toBeNull();
      expect(screen.getByTestId('upload-error-alert').textContent).toMatch(/empty \(0 bytes\)/i);

      // [UPLOAD-01]: Clicking X resets input value cleanly
      fireEvent.click(screen.getByTestId('upload-remove-file-btn'));
      expect(input.value).toBe('');
      expect(screen.queryByText('empty.pdf')).toBeNull();

      // [UPLOAD-02]: Ultra user exceeding 100 MB sees accurate Ultra ceiling message, NEVER "Upgrade to Pro (25 MB) or Ultra (100 MB)"
      const hugeUltraFile = new File([], 'massive_thesis.pdf', {
        type: 'application/pdf',
      });
      Object.defineProperty(hugeUltraFile, 'size', { value: 105 * 1024 * 1024 });
      fireEvent.change(input, { target: { files: [hugeUltraFile] } });
      const errAlert = screen.getByTestId('upload-error-alert');
      expect(errAlert.textContent).toMatch(/100 MB on Ultra/i);
      expect(errAlert.textContent).not.toMatch(/Upgrade to Pro/i);
      expect(screen.queryByTestId('upload-file-ready-badge')).toBeNull();
      expect(screen.queryByTestId('upgrade-modal')).toBeNull();

      // [UPLOAD-06]: Nested dragenter/dragleave on child elements does not drop dragActive prematurely
      const dropzone = screen.getByTestId('upload-dropzone');
      fireEvent.dragEnter(dropzone);
      fireEvent.dragEnter(dropzone);
      fireEvent.dragLeave(dropzone);
      expect(dropzone.getAttribute('data-drag-active')).toBe('true');
      fireEvent.dragLeave(dropzone);
      expect(dropzone.getAttribute('data-drag-active')).toBe('false');
    });
  });

  // =========================================================================
  // 4. ProcessingPage ([PROC-03/04/05], [EDGE-06], [A11Y-07], [I18N-02])
  // =========================================================================
  describe('ProcessingPage upgrades', () => {
    it('guards against non-numeric/UUID IDs and stops polling immediately on 404 ([EDGE-06])', async () => {
      const statusSpy = vi.spyOn(api, 'getEssayStatus');

      const { unmount } = renderWithProviders(
        <Routes>
          <Route path="/verification/processing/:id" element={<ProcessingPage />} />
        </Routes>,
        {
          user: makeUser('user', 'pro'),
          initialRoute: '/verification/processing/0000-0000-uuid',
        },
      );

      expect(screen.getByTestId('processing-not-found-state')).toBeDefined();
      expect(screen.getByText('Document not found')).toBeDefined();
      expect(statusSpy).not.toHaveBeenCalled();
      unmount();

      // Valid integer ID returning 404 stops immediately after 1 call
      const err404 = Object.assign(new Error('API 404: Essay not found'), {
        status: 404,
      }) as ApiError;
      statusSpy.mockRejectedValue(err404);

      renderWithProviders(
        <Routes>
          <Route path="/verification/processing/:id" element={<ProcessingPage />} />
        </Routes>,
        {
          user: makeUser('user', 'pro'),
          initialRoute: '/verification/processing/999999',
        },
      );

      expect(await screen.findByTestId('processing-not-found-state')).toBeDefined();
      expect(statusSpy).toHaveBeenCalledTimes(1);
    });

    it('renames StatCard #4 to Citations Processed ([PROC-04]), syncs 100% completion on reload ([PROC-03]), restores filename from API ([PROC-05]), and exposes aria-live="polite" ([A11Y-07])', async () => {
      vi.spyOn(api, 'getEssayStatus').mockResolvedValue({
        status: 'completed',
        step: 'done',
        step_index: 7,
        total_steps: 8,
        message: 'Analysis complete',
        citations_found: 18,
        references_found: 14,
        linked: 14,
        sources_queried: { crossref: 'ok' },
        elapsed_seconds: 12.1,
        finished_at: Date.now() / 1000,
        error: null,
      } as EssayStatus);
      vi.spyOn(api, 'listEssays').mockResolvedValue([
        makeEssay({ id: 321, filename: 'Persisted_Reload_Paper.pdf' }),
      ]);
      vi.spyOn(api, 'getEssay').mockResolvedValue(null);

      renderWithProviders(
        <Routes>
          <Route path="/verification/processing/:id" element={<ProcessingPage />} />
          <Route path="/verification/report/:id" element={<div>Report 321</div>} />
        </Routes>,
        {
          user: makeUser('user', 'pro'),
          initialRoute: '/verification/processing/321',
        },
      );

      // [PROC-04]: StatCard #4 reads "Citations Processed", NOT misleading "Verified"
      const stat4 = await screen.findByTestId('processing-stat-processed');
      expect(stat4.textContent).toContain('Citations Processed');
      expect(stat4.textContent).not.toContain('Verified');

      // [PROC-03]: Hard reload of completed essay synchronizes 100% + Complete + all 8 steps completed immediately
      expect(screen.getByTestId('processing-progress-percent').textContent).toContain('100%');
      expect(screen.getByTestId('processing-status-pill').textContent).toBe('Complete');
      expect(screen.getByTestId('pipeline-step-8').getAttribute('data-step-status')).toBe('completed');

      // [PROC-05]: Filename restored from API across reload
      expect(await screen.findByTestId('processing-filename-badge')).toBeDefined();
      expect(screen.getByTestId('processing-filename-badge').textContent).toContain(
        'Persisted_Reload_Paper.pdf',
      );

      // [A11Y-07]: Live status region has aria-live="polite"
      expect(
        screen.getByTestId('processing-live-region').getAttribute('aria-live'),
      ).toBe('polite');

      // [THEME-04]: Open Report CTA meets WCAG AA (>= 4.5:1) with bg-emerald-700
      const openReportBtn = screen.getByTestId('processing-open-report-btn');
      expect(openReportBtn.className).toContain('bg-emerald-700');
      expect(openReportBtn.className).not.toContain('bg-emerald-600');
    });
  });

  // =========================================================================
  // 5. BatchUploadPage ([BATCH-01..09]), PageSkeleton & StatCard
  // =========================================================================
  describe('BatchUploadPage, PageSkeleton & StatCard upgrades', () => {
    it('renders encouraging PRO Feature Preview + Upgrade CTA for Basic users without redirecting ([BATCH-01])', async () => {
      renderWithProviders(<BatchUploadPage />, {
        user: makeUser('user', 'basic'),
      });

      const preview = screen.getByTestId('batch-pro-preview-card');
      expect(preview).toBeDefined();
      expect(screen.queryByTestId('batch-dropzone')).toBeNull();

      fireEvent.click(screen.getByTestId('batch-preview-upgrade-btn'));
      expect(await screen.findByTestId('upgrade-modal')).toBeDefined();
    });

    it('flips queue ABOVE compact dropzone ([BATCH-08]), warns on duplicates ([BATCH-04]), clears stale quota warning on Clear All ([BATCH-03]), and shows Retry All Failed when 100% fail ([BATCH-02])', async () => {
      let shouldFail = true;
      vi.spyOn(api, 'uploadEssay').mockImplementation(async (file: File) => {
        if (shouldFail) throw new Error('API 429: Too Many Requests');
        return { essay_id: file.name === 'first.pdf' ? 501 : 502 } as never;
      });
      vi.spyOn(api, 'getEssayStatus').mockResolvedValue({
        status: 'completed',
        step: 'done',
        step_index: 7,
        total_steps: 8,
        step_label: 'Analysis complete',
        cis_score: 82.5,
        total_citations: 20,
        flagged_count: 3,
      } as EssayStatus);

      const { container } = renderWithProviders(<BatchUploadPage />, {
        user: makeUser('user', 'pro', {
          quota: { ...QUOTA_BY_TIER.pro, max_batch_files: 2 },
        }),
      });

      const input = container.querySelector('input[type="file"]') as HTMLInputElement;
      // Add duplicate filename -> warns and deduplicates
      fireEvent.change(input, {
        target: { files: [makePdf('first.pdf'), makePdf('first.pdf'), makePdf('second.pdf'), makePdf('third.pdf')] },
      });
      expect(screen.getByTestId('batch-duplicate-warning').textContent).toContain('first.pdf');

      // [BATCH-08]: Queue section appears BEFORE compact "+ Add more files" dropzone in DOM
      const queueEl = screen.getByTestId('batch-file-queue-section');
      const compactDropzone = screen.getByTestId('batch-dropzone');
      expect(compactDropzone.getAttribute('data-compact')).toBe('true');
      expect(
        Boolean(queueEl.compareDocumentPosition(compactDropzone) & Node.DOCUMENT_POSITION_FOLLOWING),
      ).toBe(true);

      // Trigger quota error (3 > 2), dismiss UpgradeModal, then Clear All clears stale warning ([BATCH-03])
      fireEvent.click(screen.getByRole('button', { name: /start check/i }));
      expect(await screen.findByTestId('batch-quota-errors')).toBeDefined();
      fireEvent.keyDown(document, { key: 'Escape' });
      await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
      expect(screen.getByTestId('batch-quota-errors')).toBeDefined();
      fireEvent.click(screen.getByRole('button', { name: /clear all/i }));
      expect(screen.queryByTestId('batch-quota-errors')).toBeNull();

      // Now add 2 files, let 100% fail with 429 -> [BATCH-02] ALWAYS shows Retry All Failed
      const input2 = container.querySelector('input[type="file"]') as HTMLInputElement;
      fireEvent.change(input2, {
        target: { files: [makePdf('first.pdf'), makePdf('second.pdf')] },
      });
      fireEvent.click(screen.getByRole('button', { name: /start check/i }));

      expect(await screen.findByTestId('batch-all-failed-banner')).toBeDefined();
      const retryAllBtn = screen.getByTestId('batch-retry-failed-btn');
      expect(retryAllBtn.textContent).toContain('Retry All Failed');

      // Click Retry All Failed -> succeeds and shows color-coded CIS + flagged counts + target="_blank" Open Report ([BATCH-09])
      shouldFail = false;
      fireEvent.click(retryAllBtn);

      await waitFor(() => {
        expect(screen.getAllByText('82.5 / 100').length).toBe(2);
      });
      expect(screen.getAllByText('3/20 flagged').length).toBe(2);
      const openReportLinks = container.querySelectorAll<HTMLAnchorElement>(
        '[data-testid^="batch-open-report-"]',
      );
      expect(openReportLinks.length).toBe(2);
      for (const link of openReportLinks) {
        expect(link.getAttribute('target')).toBe('_blank');
        expect(link.getAttribute('rel')).toContain('noopener');
      }
    });

    it('renders reload-detached pending files as "Needs re-selection" instead of red Failed ([BATCH-05]), and verifies PageSkeleton & StatCard polish ([VISUAL-03/04])', async () => {
      const user = makeUser('user', 'pro');
      sessionStorage.setItem(
        `citra_batch_check_v1_${user.id}`,
        JSON.stringify({
          savedAt: Date.now(),
          targetClassId: null,
          hasAutoNavigated: false,
          files: [
            {
              id: 'pending-before-f5',
              fileName: 'Unsent_Draft.pdf',
              fileSize: 8192,
              status: 'pending',
              progress: 0,
            },
            {
              id: 'zero-cit-pdf',
              fileName: 'Scanned_No_Refs.pdf',
              fileSize: 16384,
              status: 'completed',
              essayId: 888,
              progress: 100,
              cisScore: 0,
              totalCitations: 0,
              flaggedCount: 0,
            },
          ],
        }),
      );

      const { unmount } = renderWithProviders(<BatchUploadPage />, { user });

      expect(await screen.findByTestId('batch-reload-reselect-banner')).toBeDefined();
      expect(screen.getByTestId('batch-reselect-badge-pending-before-f5').textContent).toBe(
        'Needs re-selection',
      );
      expect(screen.queryByTestId('batch-all-failed-banner')).toBeNull();

      // [DASH-04]/[SUBPAGE-02] parity: 0-citation PDF shows neutral "No citations" (never "0.0 / 100" or green "0 flagged")
      expect(screen.getByTestId('batch-cis-zero-cit-pdf').textContent).toBe('No citations');
      expect(screen.queryByText('0.0 / 100')).toBeNull();
      expect(screen.queryByTestId('batch-flagged-zero-cit-pdf')).toBeNull();
      unmount();

      // PageSkeleton omits fake macOS traffic-light dots ([VISUAL-04])
      const { container: skelC, unmount: uSkel } = renderWithProviders(<PageSkeleton />);
      expect(skelC.querySelector('.bg-red-400\\/60')).toBeNull();
      uSkel();

      // StatCard supports Academic Sky band ([VISUAL-03])
      const { container: statC } = renderWithProviders(
        <StatCard label="Avg Score" value="78.0 / 100" color="sky" />,
      );
      expect(statC.innerHTML).toContain('border-sky-200');
    });

    it('locks the class selector while a batch is actively running and displays live stepLabel ([BATCH-06], [BATCH-09])', async () => {
      vi.spyOn(api, 'listMyClasses').mockResolvedValue([
        {
          id: 42,
          name: 'CS401 Capstone',
          code: 'CS401',
          role: 'teacher',
          student_count: 18,
          essay_count: 5,
          created_at: '2026-03-01T00:00:00Z',
        } as never,
      ]);
      vi.spyOn(api, 'uploadEssay').mockResolvedValue({ essay_id: 901 } as never);
      let resolveStatus: ((v: EssayStatus) => void) | null = null;
      vi.spyOn(api, 'getEssayStatus').mockImplementation(
        () =>
          new Promise<EssayStatus>((resolve) => {
            resolveStatus = resolve;
          }),
      );

      const { container } = renderWithProviders(<BatchUploadPage />, {
        user: makeUser('teacher', 'pro'),
      });

      await waitFor(() => {
        expect(container.querySelector('#batch-class-select')).not.toBeNull();
      });
      const classSelect = container.querySelector('#batch-class-select') as HTMLSelectElement;
      expect(classSelect.disabled).toBe(false);

      const input = container.querySelector('input[type="file"]') as HTMLInputElement;
      fireEvent.change(input, { target: { files: [makePdf('live-run.pdf')] } });
      fireEvent.click(screen.getByRole('button', { name: /start check/i }));

      await waitFor(() => {
        expect((container.querySelector('#batch-class-select') as HTMLSelectElement).disabled).toBe(true);
      });
      expect(screen.getByTestId('batch-class-locked-hint')).toBeDefined();

      // Wait until polling enters getEssayStatus, then resolve to completed and confirm selector unlocks
      await waitFor(() => {
        expect(resolveStatus).not.toBeNull();
      });
      resolveStatus!({
        status: 'completed',
        step: 'done',
        step_index: 7,
        total_steps: 8,
        step_label: 'Analysis complete',
        cis_score: 91.2,
        total_citations: 10,
        flagged_count: 0,
      } as EssayStatus);

      await waitFor(() => {
        expect((container.querySelector('#batch-class-select') as HTMLSelectElement).disabled).toBe(false);
      });
      expect(screen.getByText('91.2 / 100')).toBeDefined();
    });
  });
});
