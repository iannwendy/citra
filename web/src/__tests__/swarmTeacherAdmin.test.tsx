import { useState } from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { Routes, Route, useLocation } from 'react-router-dom';
import {
  api,
  type Class,
  type ClassAnalytics,
  type PendingVerdict,
  type PromoCodeItem,
  type SecurityAuditEvent,
  type SystemHealth,
  type TeacherDashboard,
  type User,
  type Verdict,
} from '@/api/client';
import i18n from '@/i18n';
import {
  renderWithProviders,
  makeUser,
  screen,
  fireEvent,
  waitFor,
} from '@/test-utils';
import { PendingReviewsPage } from '@/pages/PendingReviewsPage';
import { MyClassesPage } from '@/pages/MyClassesPage';
import { ClassDetailPage } from '@/pages/ClassDetailPage';
import { CreateClassDialog } from '@/components/CreateClassDialog';
import { AddStudentDialog } from '@/components/AddStudentDialog';
import { AuditLogPage } from '@/pages/AuditLogPage';
import { SystemHealthPage } from '@/pages/SystemHealthPage';
import { AccountManagementPage } from '@/pages/AccountManagementPage';
import { PromoManagementPage } from '@/pages/PromoManagementPage';
import { UserFormDialog } from '@/components/UserFormDialog';
import { DeleteUserDialog } from '@/components/DeleteUserDialog';

function LocationStateProbe() {
  const loc = useLocation();
  return (
    <div data-testid="location-probe">
      <span data-testid="probe-path">{`${loc.pathname}${loc.search}`}</span>
      <span data-testid="probe-state">{JSON.stringify(loc.state ?? null)}</span>
    </div>
  );
}

const makeClassFixture = (over: Partial<Class> = {}): Class => ({
  id: 42,
  name: 'Advanced Research',
  description: 'Graduate seminar',
  join_code: 'CITRA42',
  teacher_id: 2,
  teacher_username: 'lecturer1',
  created_at: '2026-10-01T00:00:00Z',
  student_count: 12,
  essay_count: 5,
  ...over,
});

const makePendingItem = (over: Partial<PendingVerdict> = {}): PendingVerdict => ({
  verdict_id: 501,
  essay_id: 77,
  filename: 'thesis_draft.pdf',
  student_username: 'sv_an',
  student_name: 'Nguyen Van An',
  class_id: 42,
  class_name: 'Advanced Research',
  citation_raw: 'Vaswani, A., et al. (2017). Attention Is All You Need. NeurIPS.',
  label: 'metadata_error',
  confidence: 0.72,
  reasoning: 'Minor venue abbreviation mismatch.',
  validated_at: '2026-11-28T08:00:00Z',
  is_overridden: false,
  ...over,
});

describe('Stage B — Teacher Classroom & Admin Control Portals (Swarm Regression Suite)', () => {
  beforeEach(async () => {
    vi.restoreAllMocks();
    await i18n.changeLanguage('en');
  });

  // =========================================================================
  // 1. PendingReviewsPage ([TEACHER-01/04/05/14], [A11Y-01], [THEME-04], [RESP-09/10])
  // =========================================================================
  describe('PendingReviewsPage upgrades', () => {
    it('[TEACHER-01/04] syncs ?class_id=, switches Pending/Resolved/All tabs with pagination, renders Zero-Bounce Inline Diff, and reverts via api.revertVerdict', async () => {
      vi.spyOn(api, 'listMyClasses').mockResolvedValue([
        makeClassFixture({ id: 10, name: 'Class 10' }),
        makeClassFixture({ id: 20, name: 'Class 20' }),
      ]);

      const page1Items: PendingVerdict[] = Array.from({ length: 51 }, (_, i) =>
        makePendingItem({
          verdict_id: 100 + i,
          essay_id: 77,
          class_id: 20,
          class_name: 'Class 20',
          matched_sources:
            i === 0
              ? [
                  {
                    source: 'crossref',
                    title: 'Attention Is All You Need',
                    authors: ['Ashish Vaswani', 'Noam Shazeer'],
                    year: '2017',
                    venue: 'Advances in Neural Information Processing Systems',
                    doi: '10.48550/arXiv.1706.03762',
                    matched_fields: ['title', 'authors', 'year'],
                    checked_at: '2026-11-28T08:00:00Z',
                  },
                ]
              : [],
        }),
      );

      const resolvedItem = makePendingItem({
        verdict_id: 901,
        essay_id: 88,
        class_id: 20,
        label: 'verified',
        is_overridden: true,
        overridden_by: 'lecturer1',
      });

      const listSpy = vi
        .spyOn(api, 'listPendingReviews')
        .mockImplementation(async (_cid, opts) => {
          if (opts?.status === 'resolved') return [resolvedItem];
          if (opts?.status === 'all') return [page1Items[0], resolvedItem];
          if ((opts?.offset ?? 0) >= 50) return [makePendingItem({ verdict_id: 199, class_id: 20 })];
          return page1Items;
        });

      const revertSpy = vi.spyOn(api, 'revertVerdict').mockResolvedValue({
        citation_id: '901',
        label: 'metadata_error',
        is_overridden: false,
      } as Verdict);

      renderWithProviders(<PendingReviewsPage />, {
        user: makeUser('teacher', 'pro'),
        initialRoute: '/teacher/reviews?class_id=20',
      });

      // Automatically selected class 20 from ?class_id=20 and fetched page 1 (limit 51)
      await waitFor(() =>
        expect(listSpy).toHaveBeenCalledWith(20, {
          status: 'pending',
          limit: 51,
          offset: 0,
        }),
      );

      // Zero-Bounce Inline Diff compares Cited vs Published Record without exposing raw Crossref source name
      const diffBox = await screen.findByTestId('pending-inline-diff-100');
      expect(diffBox.textContent).toContain('Cited in Paper');
      expect(diffBox.textContent).toContain('Published Record');
      expect(diffBox.textContent).toContain('Attention Is All You Need');
      expect(diffBox.textContent).toContain('Ashish Vaswani, Noam Shazeer');
      expect(diffBox.querySelector('a')?.getAttribute('href')).toBe(
        'https://doi.org/10.48550/arXiv.1706.03762',
      );
      expect(diffBox.textContent?.toLowerCase()).not.toContain('crossref');

      // Pagination advances offset to 50
      const nextBtn = screen.getByTestId('pending-next-page') as HTMLButtonElement;
      expect(nextBtn.disabled).toBe(false);
      fireEvent.click(nextBtn);
      await waitFor(() =>
        expect(listSpy).toHaveBeenCalledWith(20, {
          status: 'pending',
          limit: 51,
          offset: 50,
        }),
      );

      // Switch to Resolved tab -> shows Revert to Pending action wired to api.revertVerdict
      fireEvent.click(screen.getByTestId('pending-status-tab-resolved'));
      await waitFor(() =>
        expect(listSpy).toHaveBeenCalledWith(20, {
          status: 'resolved',
          limit: 51,
          offset: 0,
        }),
      );
      const revertBtn = await screen.findByTestId('pending-revert-btn-901');
      fireEvent.click(revertBtn);
      await waitFor(() =>
        expect(revertSpy).toHaveBeenCalledWith(88, 901, expect.any(String)),
      );

      // Switch to All tab
      fireEvent.click(screen.getByTestId('pending-status-tab-all'));
      await waitFor(() =>
        expect(listSpy).toHaveBeenCalledWith(20, {
          status: 'all',
          limit: 51,
          offset: 0,
        }),
      );
    });

    it('[TEACHER-04] never displays false "All Reviewed!" on an empty Resolved tab', async () => {
      vi.spyOn(api, 'listMyClasses').mockResolvedValue([makeClassFixture({ id: 20, name: 'Class 20' })]);
      vi.spyOn(api, 'listPendingReviews').mockImplementation(async (_cid, opts) => {
        if (opts?.status === 'resolved') return [];
        return [makePendingItem({ verdict_id: 601, class_id: 20 })];
      });

      renderWithProviders(<PendingReviewsPage />, {
        user: makeUser('teacher', 'pro'),
      });

      await screen.findByTestId('pending-review-row-601');
      fireEvent.click(screen.getByTestId('pending-status-tab-resolved'));

      const emptyState = await screen.findByTestId('pending-empty-state');
      expect(emptyState.textContent).toContain('No reviewed citations yet');
      expect(emptyState.textContent).not.toContain('No citations awaiting review');
      expect(screen.getByTestId('pending-summary-title').textContent).toBe(
        'No reviewed citations yet',
      );
      expect(screen.getByTestId('pending-header-count-pill').textContent).toContain(
        'No reviewed citations yet',
      );
      expect(screen.getByTestId('pending-header-count-pill').textContent).not.toContain(
        'All reviewed',
      );
    });

    it('[TEACHER-05] enforces #60 risk-tiered rationale chips: pre-selected on routine items, required on suspected_hallucination -> verified and R-RETRACTED-PAPER dismissal', async () => {
      vi.spyOn(api, 'listMyClasses').mockResolvedValue([makeClassFixture({ id: 42 })]);
      vi.spyOn(api, 'listPendingReviews').mockResolvedValue([
        makePendingItem({
          verdict_id: 301,
          essay_id: 77,
          label: 'metadata_error',
          triggered_rules: [],
        }),
        makePendingItem({
          verdict_id: 302,
          essay_id: 77,
          label: 'suspected_hallucination',
          triggered_rules: [],
        }),
        makePendingItem({
          verdict_id: 303,
          essay_id: 77,
          label: 'metadata_error',
          triggered_rules: ['R-RETRACTED-PAPER'],
        }),
      ]);
      const overrideSpy = vi.spyOn(api, 'overrideVerdict').mockResolvedValue({
        citation_id: '301',
        label: 'verified',
      } as Verdict);
      const revertSpy = vi.spyOn(api, 'revertVerdict').mockResolvedValue({
        citation_id: '301',
        label: 'metadata_error',
        is_overridden: false,
      } as Verdict);

      renderWithProviders(<PendingReviewsPage />, {
        user: makeUser('teacher', 'pro'),
      });

      // 1. Routine metadata_error -> Mark as Valid pre-selects chip so Save Review works in 1 click!
      const approveRoutine = await screen.findByTestId('pending-approve-btn-301');
      fireEvent.click(approveRoutine);
      const routineSubmit = screen.getByTestId('pending-confirm-submit-301') as HTMLButtonElement;
      expect(routineSubmit.disabled).toBe(false);
      expect(screen.queryByTestId('pending-high-risk-guard-301')).toBeNull();
      fireEvent.click(routineSubmit);

      await waitFor(() =>
        expect(overrideSpy).toHaveBeenCalledWith(
          77,
          expect.objectContaining({
            verdict_id: '301',
            new_label: 'verified',
            reason: 'Minor punctuation/title typo',
          }),
        ),
      );

      // Clicking Undo toast invokes real api.revertVerdict (NOT overrideVerdict!)
      const undoBtn = await screen.findByRole('button', { name: 'Undo' });
      fireEvent.click(undoBtn);
      await waitFor(() =>
        expect(revertSpy).toHaveBeenCalledWith(77, 301, expect.any(String)),
      );

      // 2. High-risk suspected_hallucination -> verified requires chip OR >=5 chars
      fireEvent.click(screen.getByTestId('pending-approve-btn-302'));
      const highRiskSubmit = screen.getByTestId('pending-confirm-submit-302') as HTMLButtonElement;
      expect(highRiskSubmit.disabled).toBe(true);
      expect(screen.getByTestId('pending-high-risk-guard-302')).toBeDefined();

      // Typing <5 chars still disabled
      fireEvent.change(screen.getByTestId('pending-confirm-note-302'), {
        target: { value: 'ok' },
      });
      expect(highRiskSubmit.disabled).toBe(true);

      // Clicking 1-click rationale chip enables Save Review immediately
      fireEvent.click(screen.getByTestId('pending-rationale-chip-302-verified_publisher_pdf'));
      expect(highRiskSubmit.disabled).toBe(false);

      // 3. High-risk R-RETRACTED-PAPER dismissal also gated
      fireEvent.click(screen.getByTestId('pending-approve-btn-303'));
      const retractedSubmit = screen.getByTestId('pending-confirm-submit-303') as HTMLButtonElement;
      expect(retractedSubmit.disabled).toBe(true);
      expect(screen.getByTestId('pending-high-risk-guard-303')).toBeDefined();
      fireEvent.change(screen.getByTestId('pending-confirm-note-303'), {
        target: { value: 'Confirmed erratum restored paper' },
      });
      expect(retractedSubmit.disabled).toBe(false);
    });

    it('[A11Y-01/THEME-04/RESP-09/10/TEACHER-14] removes clickable outer div, uses bg-emerald-700 + 40px mobile targets + col-span-2 5th KPI, J/K shortcuts, returnTo state, and keeps username "user"', async () => {
      vi.spyOn(api, 'listMyClasses').mockResolvedValue([makeClassFixture({ id: 42 })]);
      vi.spyOn(api, 'listPendingReviews').mockResolvedValue([
        makePendingItem({
          verdict_id: 401,
          essay_id: 77,
          student_username: 'user',
          student_name: undefined,
        }),
        makePendingItem({
          verdict_id: 402,
          essay_id: 77,
          student_username: 'sv_b',
          student_name: 'Tran Thi B',
        }),
      ]);

      renderWithProviders(
        <>
          <PendingReviewsPage />
          <LocationStateProbe />
        </>,
        {
          user: makeUser('teacher', 'pro'),
          initialRoute: '/teacher/reviews',
        },
      );

      const card401 = await screen.findByTestId('pending-review-row-401');
      // Outer container is <article>, clicking it does NOT trigger navigation ([A11Y-01])
      expect(card401.tagName).toBe('ARTICLE');
      fireEvent.click(card401);
      expect(screen.getByTestId('probe-path').textContent).toBe('/teacher/reviews');

      // Username 'user' is preserved (not suppressed!)
      expect(screen.getByTestId('pending-group-student-77').textContent).toContain('user');

      // Mark as Valid uses AA bg-emerald-700 and 40px mobile touch target ([THEME-04], [RESP-09])
      const approveBtn = screen.getByTestId('pending-approve-btn-401');
      expect(approveBtn.className).toContain('bg-emerald-700');
      expect(approveBtn.className).not.toContain('bg-emerald-600');
      expect(approveBtn.className).toContain('min-h-[40px]');

      // 5th priority card spans 2 cols on mobile to avoid orphan ([RESP-10])
      expect(screen.getByTestId('pending-kpi-unresolved').className).toContain(
        'col-span-2 sm:col-span-1',
      );

      // J/K keyboard shortcuts navigate cards outside inputs, and ignore keys inside search input
      fireEvent.keyDown(window, { key: 'j' });
      expect(screen.getByTestId('pending-review-row-401').getAttribute('data-keyboard-focused')).toBe(
        'true',
      );
      fireEvent.keyDown(window, { key: 'j' });
      expect(screen.getByTestId('pending-review-row-402').getAttribute('data-keyboard-focused')).toBe(
        'true',
      );
      const searchInput = screen.getByTestId('pending-search-input');
      fireEvent.keyDown(searchInput, { key: 'k' });
      expect(screen.getByTestId('pending-review-row-402').getAttribute('data-keyboard-focused')).toBe(
        'true',
      );

      // Clicking real Open Report link navigates with returnTo state ([TEACHER-14])
      fireEvent.click(screen.getByTestId('pending-open-report-link-401'));
      expect(screen.getByTestId('probe-path').textContent).toBe(
        '/verification/report/77?citation=401',
      );
      expect(screen.getByTestId('probe-state').textContent).toContain(
        '"returnTo":"/teacher/reviews"',
      );
    });
  });

  // =========================================================================
  // 2. ClassDetailPage, MyClassesPage, CreateClassDialog, AddStudentDialog
  // =========================================================================
  describe('ClassDetailPage, MyClassesPage, and Class Dialogs upgrades', () => {
    it('[RESP-01/TEACHER-02/08/12/13/14/VISUAL-03] stacks mobile rows, fixes active filter contrast, uses Academic Sky #0284C7, adds flagged CTA & ULTRA lock pill, distinguishes shared vs repeated, and passes returnTo state', async () => {
      const cls = makeClassFixture({ id: 42, name: 'Advanced Research', join_code: 'CITRA42' });
      vi.spyOn(api, 'listMyClasses').mockResolvedValue([cls]);
      vi.spyOn(api, 'listClassStudents').mockResolvedValue([
        { id: 1, username: 'user', email: 'u@citra.edu', full_name: null, is_active: true },
        { id: 2, username: 'sv_b', email: 'b@citra.edu', full_name: 'Le Thi B', is_active: true },
      ]);
      vi.spyOn(api, 'listClassEssays').mockResolvedValue([
        {
          id: 501,
          filename: 'VeryLongVietnameseThesisTitleThatUsedToCrushOn375px.pdf',
          num_pages: 20,
          user_id: 1,
          username: 'user',
          uploaded_at: '2026-11-24T08:00:00Z',
          job_status: 'completed',
          cis_score: 78.4,
        },
      ]);
      const analytics: ClassAnalytics = {
        class_id: 42,
        class_name: 'Advanced Research',
        total_students: 2,
        total_essays: 1,
        avg_cis: 78.4,
        recency_5yr_ratio: 60,
        cis_distribution: { excellent: 0, good: 1, fair: 0, poor: 0 },
        verdict_breakdown: {
          verified: 8,
          metadata_error: 2,
          suspected_hallucination: 1,
        },
        top_triggered_rules: [],
        shared_hallucinations: [
          {
            citation_raw: 'Cross-student citation',
            label: 'suspected_hallucination',
            student_count: 2,
            occurrence_count: 2,
            students: ['user', 'sv_b'],
            essay_ids: [501, 502],
            is_shared: true,
          },
          {
            citation_raw: 'Single-student repeated citation',
            label: 'metadata_error',
            student_count: 1,
            occurrence_count: 3,
            students: ['sv_b'],
            essay_ids: [502, 503],
            is_shared: true,
          },
        ],
      };
      vi.spyOn(api, 'getClassAnalytics').mockResolvedValue(analytics);

      renderWithProviders(
        <>
          <Routes>
            <Route path="/teacher/classes/:classId" element={<ClassDetailPage />} />
            <Route path="*" element={null} />
          </Routes>
          <LocationStateProbe />
        </>,
        {
          user: makeUser('teacher', 'pro'),
          initialRoute: '/teacher/classes/42',
        },
      );

      const row = await screen.findByTestId('class-essay-row-501');
      // [RESP-01] flex-col sm:flex-row prevents mobile 1-char-per-line crush
      expect(row.className).toContain('flex-col');
      expect(row.className).toContain('sm:flex-row');
      expect(row.textContent).toContain('user');

      // [TEACHER-02] Active filter count uses text-current opacity-75 (not invisible text-indigo-100)
      const countPill = screen.getByTestId('class-submission-filter-count-all');
      expect(countPill.className).toContain('text-current');
      expect(countPill.className).not.toContain('text-indigo-100');

      // [VISUAL-03] Good (70-84) CIS ring uses Academic Sky #0284C7
      const ringSvg = screen.getByTestId('cohort-cis-ring').querySelector('circle[stroke="#0284C7"]');
      expect(ringSvg).not.toBeNull();

      // [TEACHER-12] Header CTA deep-links to /teacher/reviews?class_id=42 with flagged count (3)
      const flaggedCta = screen.getByTestId('class-review-flagged-cta');
      expect(flaggedCta.getAttribute('href')).toBe('/teacher/reviews?class_id=42');
      expect(flaggedCta.textContent).toContain('3');

      // Non-Ultra Pro teacher sees ULTRA lock badge on Export ZIP
      expect(screen.getByTestId('export-zip-ultra-badge').textContent).toContain('ULTRA');

      // [TEACHER-13] Shared across 2 students vs Repeated in 3 drafts
      expect(screen.getByTestId('shared-citation-scope-0').textContent).toContain(
        'Shared across 2 students',
      );
      expect(screen.getByTestId('shared-citation-scope-1').textContent).toContain(
        'Repeated in 3 drafts',
      );

      // [TEACHER-14] Clicking submission link passes returnTo + returnLabel
      fireEvent.click(row);
      expect(screen.getByTestId('probe-path').textContent).toBe('/verification/report/501');
      expect(screen.getByTestId('probe-state').textContent).toContain(
        '"returnTo":"/teacher/classes/42"',
      );
      expect(screen.getByTestId('probe-state').textContent).toContain(
        '"returnLabel":"Advanced Research"',
      );
    });

    it('[TEACHER-08/EDGE-10] promotes 3-step onboarding ABOVE empty analytics and renders semantic <h1> on Class Not Found', async () => {
      const cls = makeClassFixture({ id: 55, name: 'Empty Seminar', essay_count: 0 });
      vi.spyOn(api, 'listMyClasses').mockResolvedValue([cls]);
      vi.spyOn(api, 'listClassStudents').mockResolvedValue([]);
      vi.spyOn(api, 'listClassEssays').mockResolvedValue([]);
      vi.spyOn(api, 'getClassAnalytics').mockResolvedValue({
        class_id: 55,
        class_name: 'Empty Seminar',
        total_students: 0,
        total_essays: 0,
        avg_cis: 0,
        recency_5yr_ratio: 0,
        cis_distribution: { excellent: 0, good: 0, fair: 0, poor: 0 },
        verdict_breakdown: {},
        top_triggered_rules: [],
        shared_hallucinations: [],
      });

      const { unmount } = renderWithProviders(
        <Routes>
          <Route path="/teacher/classes/:classId" element={<ClassDetailPage />} />
        </Routes>,
        {
          user: makeUser('teacher', 'ultra'),
          initialRoute: '/teacher/classes/55',
        },
      );

      const onboarding = await screen.findByTestId('empty-class-onboarding');
      const analyticsPanel = screen.getByTestId('cohort-analytics-panel');
      // DOCUMENT_POSITION_FOLLOWING (4): analyticsPanel comes AFTER onboarding in DOM!
      expect(
        Boolean(onboarding.compareDocumentPosition(analyticsPanel) & Node.DOCUMENT_POSITION_FOLLOWING),
      ).toBe(true);
      // Ultra teacher does NOT see ULTRA lock badge on Export ZIP
      expect(screen.queryByTestId('export-zip-ultra-badge')).toBeNull();
      unmount();

      // [EDGE-10] Not-found class renders semantic <h1>
      vi.spyOn(api, 'listMyClasses').mockResolvedValue([]);
      renderWithProviders(
        <Routes>
          <Route path="/teacher/classes/:classId" element={<ClassDetailPage />} />
        </Routes>,
        {
          user: makeUser('teacher', 'pro'),
          initialRoute: '/teacher/classes/999',
        },
      );
      const notFoundHeading = await screen.findByRole('heading', { level: 1 });
      expect(notFoundHeading.textContent).toContain('Class Not Found');
    });

    it('[TEACHER-11/A11Y-11/TEACHER-06/07/MOTION-02] prevents MyClassesPage empty-state flash, fixes h1->h2 hierarchy, distinguishes Already Enrolled in AddStudentDialog, and applies initialFocus + useExitPresence', async () => {
      let resolveDashboard!: (v: TeacherDashboard) => void;
      vi.spyOn(api, 'getTeacherDashboard').mockImplementation(
        () =>
          new Promise<TeacherDashboard>((res) => {
            resolveDashboard = res;
          }),
      );
      vi.spyOn(api, 'listEnrolledClasses').mockResolvedValue([]);

      const { unmount } = renderWithProviders(<MyClassesPage />, {
        user: makeUser('teacher', 'pro'),
      });

      // Loading spinner is shown; "No Classes Yet" NEVER flashes while loading ([TEACHER-11])
      expect(screen.getByTestId('my-classes-loading')).toBeDefined();
      expect(screen.queryByText(/No Classes Yet/i)).toBeNull();

      resolveDashboard({
        classes: [makeClassFixture({ id: 1, name: 'NLP Seminar' })],
        total_classes: 1,
        total_students: 12,
        total_essays: 5,
        pending_reviews: 2,
      });
      await screen.findByText('NLP Seminar');

      // Proper h1 -> h2 hierarchy (no h3 without h2) ([A11Y-11])
      expect(screen.getByRole('heading', { level: 1 })).toBeDefined();
      expect(screen.getByRole('heading', { level: 2, name: 'NLP Seminar' })).toBeDefined();
      unmount();

      // AddStudentDialog distinguishes Already Enrolled vs No Account Found ([TEACHER-06])
      vi.spyOn(api, 'listStudents').mockImplementation(async (q) => {
        if (!q || q.includes('linh')) {
          return [{ id: 9, username: 'sv_linh', email: 'linh@citra.edu', full_name: 'Linh', is_active: true }];
        }
        return [];
      });
      const { unmount: unmountAdd } = renderWithProviders(
        <AddStudentDialog
          open={true}
          classId={42}
          existingStudentIds={[9]}
          onClose={vi.fn()}
          onAdded={vi.fn()}
        />,
        { user: makeUser('teacher', 'pro') },
      );

      const searchInput = screen.getByRole('textbox');
      await waitFor(() => expect(document.activeElement).toBe(searchInput));
      fireEvent.change(searchInput, { target: { value: 'sv_linh' } });
      expect(await screen.findByTestId('student-already-enrolled-state')).toBeDefined();

      fireEvent.change(searchInput, { target: { value: 'unknown_xyz' } });
      await waitFor(() => {
        expect(screen.queryByTestId('student-already-enrolled-state')).toBeNull();
        expect(screen.getByText(/No account found/i)).toBeDefined();
      });
      unmountAdd();

      // CreateClassDialog wires initialFocusRef + useExitPresence data-phase & uses animate-modal-out (not animate-dialog-content-out) on close
      function ControlledCreateDialog() {
        const [open, setOpen] = useState(true);
        return (
          <CreateClassDialog
            open={open}
            onClose={() => setOpen(false)}
            onCreated={vi.fn()}
          />
        );
      }
      const motionFlag = globalThis as { __CITRA_ENABLE_TEST_MOTION__?: boolean };
      motionFlag.__CITRA_ENABLE_TEST_MOTION__ = true;
      try {
        renderWithProviders(<ControlledCreateDialog />, {
          user: makeUser('teacher', 'pro'),
        });
        const dialog = screen.getByRole('dialog');
        expect(dialog.getAttribute('data-phase')).toBe('open');
        const nameInput = screen.getByLabelText(/Class Name/i);
        await waitFor(() => expect(document.activeElement).toBe(nameInput));

        fireEvent.click(screen.getByRole('button', { name: /Cancel/i }));
        const closingDialog = await waitFor(() => {
          const el = screen.getByRole('dialog');
          expect(el.getAttribute('data-phase')).toBe('closing');
          return el;
        });
        expect(closingDialog.className).toContain('animate-modal-out');
        expect(closingDialog.className).not.toContain('animate-dialog-content-out');
      } finally {
        delete motionFlag.__CITRA_ENABLE_TEST_MOTION__;
      }
    });
  });

  // =========================================================================
  // 3. Admin Console (AuditLogPage, SystemHealthPage, AccountManagement, PromoManagement)
  // =========================================================================
  describe('AuditLogPage upgrades ([ADMIN-01/09/13])', () => {
    it('supports 2-tab switcher (Citation Reviews + Security & Admin Events), passes new_label server-side, and fixes 1 review singular', async () => {
      vi.spyOn(api, 'getAuditStats').mockResolvedValue({
        total_events: 1,
        unique_actors: 1,
      });
      const listAuditSpy = vi.spyOn(api, 'listAuditLog').mockResolvedValue([
        {
          id: 1,
          verdict_id: 101,
          essay_id: 9,
          essay_filename: 'paper.pdf',
          student_name: 'An',
          student_username: 'sv_an',
          original_label: 'metadata_error',
          new_label: 'verified',
          user: 'lecturer1',
          note: 'Checked DOI',
          logged_at: '2026-11-28T08:00:00Z',
        },
      ]);
      const securityEvents: SecurityAuditEvent[] = [
        {
          id: 501,
          event_type: 'user_created',
          action: 'user_created',
          actor_id: 1,
          actor_username: 'admin_root',
          actor_role: 'admin',
          target_type: 'user',
          target_id: '99',
          ip_address: '127.0.0.1',
          request_id: 'req-501',
          metadata: { role: 'user', plan_tier: 'pro' },
          created_at: '2026-11-28T09:15:00Z',
        },
      ];
      const listSecuritySpy = vi
        .spyOn(api, 'getSecurityEvents')
        .mockResolvedValue(securityEvents);

      renderWithProviders(<AuditLogPage />, {
        user: makeUser('admin', 'ultra'),
      });

      // Singular "1 review" ([ADMIN-13])
      const badge = await screen.findByTestId('audit-review-count-badge');
      expect(badge.textContent?.trim()).toBe('1 review');

      // Server-side new_label filter ([ADMIN-09])
      fireEvent.change(screen.getByTestId('audit-verdict-filter'), {
        target: { value: 'verified' },
      });
      await waitFor(() =>
        expect(listAuditSpy).toHaveBeenCalledWith(
          expect.objectContaining({ new_label: 'verified' }),
        ),
      );

      // Switch to Security & Admin Events tab ([ADMIN-01])
      fireEvent.click(screen.getByTestId('audit-tab-security'));
      await waitFor(() => expect(listSecuritySpy).toHaveBeenCalledTimes(1));
      const secRow = await screen.findByTestId('security-event-501');
      expect(secRow.textContent).toContain('admin_root');
      expect(secRow.textContent).toContain('user #99');
      expect(secRow.textContent).toContain('plan_tier');

      // Action filter passes event_type server-side
      fireEvent.change(screen.getByTestId('security-action-filter'), {
        target: { value: 'user_created' },
      });
      await waitFor(() =>
        expect(listSecuritySpy).toHaveBeenCalledWith(
          expect.objectContaining({ event_type: 'user_created' }),
        ),
      );
    });
  });

  describe('SystemHealthPage upgrades ([I18N-01], [ADMIN-02/06/11/12/13], [RESP-06])', () => {
    it('translates Upstream request failed in VI, marks 0/1 42.9s provider Unreachable, rescales 0-5s latency bar, enforces canonical Verdict order + 100% largest-remainder sum, shows Active Jobs/Queue pill, deduplicates B1 cache stats, and renders mobile stacked cards', async () => {
      await i18n.changeLanguage('vi');
      const healthPayload: SystemHealth = {
        status: 'ok',
        upstream_status: 'ok',
        active_jobs: 2,
        queued_jobs: 5,
        checked_at: '2026-11-28T09:00:00Z',
        totals: {
          users: 10,
          admins: 1,
          teachers: 2,
          students: 7,
          essays: 15,
          verdicts: 3,
        },
        services: { database: 'ok', grobid: 'ok' },
        // Deliberately unsorted — Verified MUST appear first, and 1/1/1 must sum strictly to 100% (34+33+33)
        verdict_label_counts: {
          unresolved: 1,
          metadata_error: 1,
          verified: 1,
        },
        upstream_sources: {
          openalex: {
            state: 'closed',
            total_calls: 1,
            success_count: 0,
            consecutive_failures: 1,
            timeout_count: 1,
            http_429_count: 0,
            http_5xx_count: 0,
            ema_latency_ms: 42900,
            avg_latency_ms: 42900,
            open_remaining_seconds: 0,
            last_error: 'Upstream request failed',
          },
          crossref: {
            state: 'closed',
            total_calls: 10,
            success_count: 10,
            consecutive_failures: 0,
            timeout_count: 0,
            http_429_count: 0,
            http_5xx_count: 0,
            ema_latency_ms: 1000,
            avg_latency_ms: 1000,
            open_remaining_seconds: 0,
          },
        },
        cache_stats: {
          persistent_entries: 120,
          local_papers_count: 128000,
          session_hit_rate_percent: 87.5,
          wave0_entries: 64,
          singleflight_coalesced: 12,
          negative_cache_entries: 9,
        },
        sqlite_wal: {
          app_db: { journal_mode: 'wal', synchronous: 1, busy_timeout_ms: 15000 },
          local_papers_db: { available: true, read_only: true },
        },
      };
      vi.spyOn(api, 'getSystemHealth').mockResolvedValue(healthPayload);

      renderWithProviders(<SystemHealthPage />, {
        user: makeUser('admin', 'ultra'),
      });

      // [ADMIN-11] Active Jobs / Queue pill
      const jobsPill = await screen.findByTestId('health-jobs-queue-pill');
      expect(jobsPill.textContent).toContain('2');
      expect(jobsPill.textContent).toContain('5');

      // Honest Unreachable status for 0/1 42.9s provider (NEVER Operational!)
      const openalexBadge = screen.getByTestId('circuit-badge-openalex');
      expect(openalexBadge.getAttribute('data-health-status')).toBe('unreachable');
      expect(openalexBadge.textContent).toContain('Không phản hồi');
      expect(openalexBadge.textContent).not.toContain('Đang hoạt động');
      expect(screen.getByTestId('health-status-pill').getAttribute('data-level')).toBe(
        'degraded',
      );

      // [I18N-01] Translates "Upstream request failed" in VI
      const errEl = screen.getByTestId('upstream-last-error-openalex');
      expect(errEl.textContent).toBe('Yêu cầu tới nguồn ngoài thất bại');

      // [ADMIN-06] 1000ms latency bar uses 0-5s logarithmic scale (amber, <100%, NOT 100% crimson!)
      const crossrefBar = screen.getByTestId('upstream-latency-bar-crossref');
      const barPct = Number(crossrefBar.getAttribute('data-bar-pct'));
      expect(barPct).toBeGreaterThan(40);
      expect(barPct).toBeLessThan(80);
      expect(crossrefBar.className).toContain('bg-amber-500');

      // [RESP-06] Mobile stacked cards exist alongside desktop table
      expect(screen.getByTestId('upstream-mobile-cards')).toBeDefined();
      expect(screen.getByTestId('upstream-card-openalex')).toBeDefined();

      // [ADMIN-12] Canonical Verdict order (Verified first) & largest-remainder rounding sums strictly to 100%
      const distRows = Array.from(
        screen.getByTestId('verdict-distribution-list').children,
      );
      expect(distRows[0].getAttribute('data-testid')).toBe('verdict-dist-row-verified');
      const pctSum = distRows.reduce(
        (acc, el) => acc + Number(el.getAttribute('data-verdict-pct') ?? 0),
        0,
      );
      expect(pctSum).toBe(100);

      // [ADMIN-13] B1 session telemetry appears in banner and is NOT duplicated as cache-stat-* cards; no redundant (ms)
      fireEvent.click(screen.getByTestId('toggle-advanced-diagnostics-btn'));
      expect(screen.getByTestId('b1-session-hit-rate')).toBeDefined();
      expect(screen.queryByTestId('cache-stat-session_hit_rate_percent')).toBeNull();
      expect(screen.queryByTestId('cache-stat-wave0_entries')).toBeNull();
      expect(screen.getByTestId('cache-stat-persistent_entries')).toBeDefined();
      const walText = screen.getByTestId('sqlite-wal-telemetry').textContent ?? '';
      expect(walText).toContain('15000 ms');
      expect(walText).not.toContain('(ms):');
    });
  });

  describe('AccountManagementPage, UserFormDialog, DeleteUserDialog, PromoManagementPage upgrades', () => {
    it('[SEAM-06/ADMIN-05/VISUAL-03/A11Y-09] replaces bg-indigo-600 with bg-primary, supports pagination/sorting/refresh, uses Violet ULTRA badge, max-h-[85dvh] form scroll, and DialogDescription in DeleteUserDialog', async () => {
      const adminSelf = makeUser('admin', 'ultra', { id: 1, username: 'admin_root' });
      const usersPage1: User[] = Array.from({ length: 51 }, (_, i) =>
        makeUser(i === 0 ? 'teacher' : 'user', i === 0 ? 'ultra' : i % 2 === 0 ? 'pro' : 'basic', {
          id: 10 + i,
          username: `user_${String(i).padStart(2, '0')}`,
          full_name: i === 0 ? 'Zed Teacher' : `Alpha Student ${i}`,
        }),
      );
      const listUsersSpy = vi.spyOn(api, 'listUsers').mockImplementation(async (opts) => {
        if ((opts?.offset ?? 0) >= 50) {
          return [makeUser('user', 'basic', { id: 999, username: 'page2_user' })];
        }
        return usersPage1;
      });

      const { unmount } = renderWithProviders(<AccountManagementPage />, {
        user: adminSelf,
      });

      await waitFor(() => expect(listUsersSpy).toHaveBeenCalledTimes(1));

      // [SEAM-06 & VISUAL-03] Pro uses bg-primary, Ultra uses unified Violet (bg-violet-600, not amber-500), bars use transition-[width]
      const distBar = screen.getByTestId('plan-tier-distribution-bar');
      expect(distBar.innerHTML).toContain('bg-primary');
      expect(distBar.innerHTML).toContain('bg-violet-600');
      expect(distBar.innerHTML).toContain('transition-[width]');
      expect(distBar.innerHTML).not.toContain('bg-indigo-600');
      expect(distBar.innerHTML).not.toContain('bg-amber-500');

      // Title Case "Total Users"
      expect(screen.getByText('Total Users')).toBeDefined();

      // [VISUAL-03] ULTRA badge in table is Violet; normal finite quota bar uses bg-primary (not dark bg-indigo-500)
      const ultraBadge = screen.getByTestId('user-tier-badge-10');
      expect(ultraBadge.className).toContain('bg-violet-600');
      const finiteQuotaBar = screen.getByTestId('user-quota-bar-11');
      expect(finiteQuotaBar.className).toContain('bg-primary');
      expect(finiteQuotaBar.className).toContain('transition-[width]');
      expect(finiteQuotaBar.className).not.toContain('bg-indigo-500');

      // Sorting & Refresh & Pagination ([ADMIN-05])
      const sortBtn = screen.getByTestId('users-sort-name');
      expect(sortBtn.closest('th')?.getAttribute('aria-sort')).toBe('ascending');
      fireEvent.click(sortBtn);
      expect(sortBtn.closest('th')?.getAttribute('aria-sort')).toBe('descending');

      fireEvent.click(screen.getByTestId('users-refresh-btn'));
      await waitFor(() => expect(listUsersSpy).toHaveBeenCalledTimes(2));

      fireEvent.click(screen.getByTestId('users-next-page'));
      await waitFor(() =>
        expect(listUsersSpy).toHaveBeenCalledWith(
          expect.objectContaining({ limit: 51, offset: 50 }),
        ),
      );
      unmount();

      // UserFormDialog scroll container max-h-[85dvh]
      const { unmount: unmountForm } = renderWithProviders(
        <UserFormDialog
          open={true}
          user={adminSelf}
          currentUserId={adminSelf.id}
          onOpenChange={vi.fn()}
          onSuccess={vi.fn()}
        />,
        { user: adminSelf },
      );
      expect(screen.getByRole('dialog').className).toContain('max-h-[85dvh]');
      unmountForm();

      // DeleteUserDialog uses DialogDescription ([A11Y-09])
      renderWithProviders(
        <DeleteUserDialog
          open={true}
          user={makeUser('user', 'basic', { id: 55, username: 'target_user' })}
          currentUserId={adminSelf.id}
          onOpenChange={vi.fn()}
          onSuccess={vi.fn()}
        />,
        { user: adminSelf },
      );
      const delDialog = screen.getByRole('dialog');
      const descId = delDialog.getAttribute('aria-describedby');
      expect(descId).toBeTruthy();
      expect(document.getElementById(descId!)?.textContent).toContain('target_user');
    });

    it('[ADMIN-04/10/13/I18N-03/RESP-09] validates 4-16 char promo codes, shows VND helper in VI while keeping USD input, shows Active/Total donut ratio, and adds dark:[color-scheme:dark] on date input', async () => {
      await i18n.changeLanguage('vi');
      const promos: PromoCodeItem[] = [
        {
          id: 1,
          code: 'SUMMER2026',
          description: 'Fixed $5 off',
          discount_type: 'fixed',
          discount_value: 5,
          max_discount_usd: null,
          min_amount_usd: 0,
          applicable_tiers: 'all',
          applicable_cycles: 'all',
          max_uses: 100,
          used_count: 12,
          max_uses_per_user: 1,
          expires_at: null,
          is_active: true,
          is_expired: false,
          is_exhausted: false,
          effective_status: 'active',
          created_by: 1,
          created_at: '2026-11-01T00:00:00Z',
          updated_at: '2026-11-01T00:00:00Z',
        },
        {
          id: 2,
          code: 'OLD4',
          description: '20% off',
          discount_type: 'percent',
          discount_value: 20,
          max_discount_usd: null,
          min_amount_usd: 0,
          applicable_tiers: 'all',
          applicable_cycles: 'all',
          max_uses: 50,
          used_count: 50,
          max_uses_per_user: 1,
          expires_at: null,
          is_active: false,
          is_expired: false,
          is_exhausted: true,
          effective_status: 'inactive',
          created_by: 1,
          created_at: '2026-10-01T00:00:00Z',
          updated_at: '2026-10-01T00:00:00Z',
        },
      ];
      vi.spyOn(api, 'listAdminPromoCodes').mockResolvedValue({
        stats: {
          total_codes: 2,
          active_codes: 1,
          total_redemptions: 62,
          total_discount_usd: 120,
        },
        promos,
      });

      renderWithProviders(<PromoManagementPage />, {
        user: makeUser('admin', 'ultra'),
      });

      const row = await screen.findByTestId('promo-row-SUMMER2026');
      // [I18N-03] Fixed USD promo displays read-only ≈ VND hint in VI
      expect(row.textContent).toContain('-$5.00');
      expect(row.textContent).toContain('≈');

      // [ADMIN-13] Promo Overview donut clearly displays Active/Total (1/2)
      expect(screen.getByTestId('promo-donut-ratio').textContent).toContain('1/2');

      // [ADMIN-04 & ADMIN-10] Open Create modal: accepts 4-16 chars, rejects 3 chars & 17 chars, date input has dark:[color-scheme:dark]
      fireEvent.click(screen.getByTestId('create-promo-btn'));
      const codeInput = screen.getByTestId('promo-code-input') as HTMLInputElement;
      fireEvent.change(codeInput, { target: { value: 'CITRA2026SPECIAL' } }); // 16 chars -> valid
      expect(screen.getByTestId('promo-code-counter').textContent).toBe('16/16');
      expect(screen.queryByTestId('promo-code-inline-error')).toBeNull();

      fireEvent.change(codeInput, { target: { value: 'CITRA2026SPECIAL1' } }); // 17 chars -> error
      expect(screen.getByTestId('promo-code-counter').textContent).toBe('17/16');
      expect(screen.getByTestId('promo-code-inline-error')).toBeDefined();

      const expiresInput = screen.getByTestId('promo-expires-input');
      expect(expiresInput.className).toContain('dark:[color-scheme:dark]');
    });
  });
});
