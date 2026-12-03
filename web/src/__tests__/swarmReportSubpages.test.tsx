import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, fireEvent, waitFor, screen } from '@testing-library/react';
import { useState } from 'react';
import i18n from '@/i18n';
import { renderWithProviders, makeUser } from '@/test-utils';
import { makeReport, makeVerdict } from '@/test-fixtures';
import { api, type Citation, type Verdict } from '@/api/client';
import { useWindowedList } from '@/hooks/useWindowedList';
import {
  DocumentInspectorWorkspace,
  findInTextHighlightRange,
  resolvePdfHighlightQuery,
} from '@/pages/DocumentInspectorPage';
import { OrphanConsistencyWorkspace } from '@/pages/OrphanDetectionPage';
import { CitationGraphView } from '@/components/CitationGraph/CitationGraphView';
import { InteractiveDecisionFlowBoard } from '@/components/CitationGraph/InteractiveDecisionFlowBoard';
import { EvidenceGraph, buildEvidenceGraph } from '@/components/CitationGraph/EvidenceGraph';
import { CitationGraphControls } from '@/components/graph/CitationGraphControls';
import { selectReportIssueSummary } from '@/lib/reportSelectors';

function makeManyVerdicts(count: number): Verdict[] {
  return Array.from({ length: count }, (_, idx) =>
    makeVerdict({
      citation_id: `v-${idx + 1}`,
      numeric_index: idx + 1,
      citation_raw: `[${idx + 1}] Author${idx + 1}, A. (${2000 + (idx % 25)}). Scholarly Paper Title Number ${idx + 1}. Journal of Testing.`,
      context: `Prior work [${idx + 1}] demonstrated strong generalization across benchmarks.`,
      label:
        idx % 10 === 0
          ? 'metadata_error'
          : idx % 17 === 0
            ? 'suspected_hallucination'
            : 'verified',
      mapping_status: idx % 15 === 0 ? 'uncited_reference' : 'matched',
      confidence: 0.91,
      triggered_rules: [],
      mismatched_fields: idx % 10 === 0 ? ['year'] : [],
      matched_sources: [],
    }),
  );
}

function WindowedListHarness({ count }: { count: number }) {
  const [targetIdx, setTargetIdx] = useState<number>(0);
  const win = useWindowedList<HTMLDivElement>({
    count,
    estimateItemHeight: 100,
    overscan: 3,
    fallbackViewportHeight: 500,
    virtualizeThreshold: 24,
  });

  return (
    <div>
      <button
        type="button"
        data-testid="jump-to-150"
        onClick={() => {
          setTargetIdx(150);
          win.scrollToIndex(150, 'auto');
        }}
      >
        Jump 150 ({targetIdx})
      </button>
      <div
        ref={win.containerRef}
        onScroll={win.handleScroll}
        data-testid="win-container"
        data-virtualized={win.isVirtualized ? 'true' : 'false'}
        data-start={win.startIndex}
        data-end={win.endIndex}
      >
        <div style={{ paddingTop: win.topSpacerHeight, paddingBottom: win.bottomSpacerHeight }}>
          {win.visibleIndices.map((idx) => (
            <div key={idx} data-testid={`win-row-${idx}`}>
              Row {idx}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

describe('Stage B — Report Sub-Pages, Virtualization, Consistency Parity & Citation Graph', () => {
  beforeEach(async () => {
    vi.restoreAllMocks();
    await i18n.changeLanguage('en');
  });

  // =========================================================================
  // 1. Zero-Dependency Windowed List Virtualizer ([PERF-05], [SUBPAGE-13])
  // =========================================================================
  describe('useWindowedList & 206-citation DOM ceiling (<900 nodes)', () => {
    it('renders bounded window in jsdom for 206 items and scrolls cleanly to index 150', () => {
      const { rerender } = render(<WindowedListHarness count={10} />);
      expect(screen.getByTestId('win-container').getAttribute('data-virtualized')).toBe('false');
      expect(screen.getAllByTestId(/^win-row-/)).toHaveLength(10);

      rerender(<WindowedListHarness count={206} />);
      const container = screen.getByTestId('win-container');
      expect(container.getAttribute('data-virtualized')).toBe('true');
      const initialRows = screen.getAllByTestId(/^win-row-/);
      expect(initialRows.length).toBeGreaterThanOrEqual(8);
      expect(initialRows.length).toBeLessThanOrEqual(24);
      expect(screen.queryByTestId('win-row-150')).toBeNull();

      fireEvent.click(screen.getByTestId('jump-to-150'));
      expect(screen.getByTestId('win-row-150')).toBeDefined();
      expect(screen.getAllByTestId(/^win-row-/).length).toBeLessThanOrEqual(24);
    });

    it('keeps DocumentInspectorWorkspace DOM strictly under 900 nodes for a 206-citation thesis', () => {
      const heavyReport = makeReport({
        essay_id: 123,
        filename: 'CLIP_206_Refs.pdf',
        num_pages: 48,
        num_citations: 206,
        verdicts: makeManyVerdicts(206),
      });

      const { container } = renderWithProviders(
        <DocumentInspectorWorkspace essayId="123" report={heavyReport} embedded={true} />,
        { user: makeUser('teacher', 'ultra') },
      );

      expect(screen.getByTestId('inspector-stream-list').getAttribute('data-virtualized')).toBe(
        'true',
      );
      expect(screen.getByTestId('inspector-citation-list').getAttribute('data-virtualized')).toBe(
        'true',
      );

      const totalDomNodes = container.querySelectorAll('*').length;
      expect(totalDomNodes).toBeLessThan(900);
    });

    it('keeps OrphanConsistencyWorkspace DOM strictly under 900 nodes for a 206-citation thesis', () => {
      const heavyReport = makeReport({
        essay_id: 123,
        filename: 'CLIP_206_Refs.pdf',
        num_pages: 48,
        num_citations: 206,
        verdicts: makeManyVerdicts(206),
      });

      const { container } = renderWithProviders(
        <OrphanConsistencyWorkspace
          report={heavyReport}
          embedded={true}
          onSelectVerdictInCitations={vi.fn()}
        />,
        { user: makeUser('teacher', 'ultra') },
      );

      expect(screen.getByTestId('consistency-virtual-list').getAttribute('data-virtualized')).toBe(
        'true',
      );
      const totalDomNodes = container.querySelectorAll('*').length;
      expect(totalDomNodes).toBeLessThan(900);
    });
  });

  // =========================================================================
  // 2. DocumentInspectorPage ([SUBPAGE-04/05/08/13], [RESP-07/09], [A11Y-11])
  // =========================================================================
  describe('DocumentInspectorWorkspace — Body PDF highlights, <mark> offsets, Lightbox Escape, Mobile & A11y', () => {
    it('queries body pages with in-text marker/snippet and reserves full bibliography raw text for References pages ([SUBPAGE-04])', async () => {
      const fullBibRaw =
        'Do, P., Phan, T. H. V., & Gupta, B. B. (2021). Developing a BERT based triple classification model using knowledge graph embedding for question answering system. Applied Intelligence, 51, 63–80.';
      const fetchPreviewSpy = vi
        .spyOn(api, 'fetchEssayPagePreviewUrl')
        .mockResolvedValue('blob:mock-pdf-page');

      const report = makeReport({
        essay_id: 131,
        filename: 'KnowledgeGraph_Paper.pdf',
        num_pages: 25,
        num_citations: 1,
        extracted_citations: [
          {
            id: 10,
            raw_text: '(Do et al., 2021)',
            citation_type: 'in_text',
            style: 'apa',
            authors: ['Do'],
            year: '2021',
            page_num: 2,
            confidence: 0.96,
            context: 'Triple classification with knowledge graphs was explored by (Do et al., 2021) for QA.',
            citation_link: { reference_id: 'ref-0001', matched: true } as never,
          },
        ],
        references: [
          {
            id: 20,
            reference_id: 'ref-0001',
            raw_text: fullBibRaw,
            citation_type: 'reference_list',
            style: 'apa',
            authors: ['Do, P.', 'Phan, T. H. V.', 'Gupta, B. B.'],
            year: '2021',
            title: 'Developing a BERT based triple classification model',
            page_num: 24,
            cited_on_pages: [2],
            confidence: 0.99,
          },
        ],
        verdicts: [
          makeVerdict({
            citation_id: 'cit-7',
            numeric_index: 7,
            citation_raw: fullBibRaw,
            label: 'verified',
            mapping_status: 'matched',
            citation_link: { reference_id: 'ref-0001' } as never,
            features: {
              best_cited_sentence:
                'Triple classification with knowledge graphs was explored by (Do et al., 2021) for QA.',
              occurrence_alignments: [
                {
                  page: 2,
                  marker: '(Do et al., 2021)',
                  focal_sentence:
                    'Triple classification with knowledge graphs was explored by (Do et al., 2021) for QA.',
                  score: 0.85,
                  confidence: 'high',
                  is_aligned: true,
                  intent: 'background',
                  stance: 'supported',
                },
              ],
            },
          }),
        ],
      });

      // Unit check on pure helper
      const sampleInline = {
        raw: fullBibRaw,
        markerLabel: '[7]',
        inTextMarker: '(Do et al., 2021)',
        bestCitedSentence:
          'Triple classification with knowledge graphs was explored by (Do et al., 2021) for QA.',
        context:
          'Triple classification with knowledge graphs was explored by (Do et al., 2021) for QA.',
        primaryAuthorSurname: 'Do',
        citedYear: '2021',
        bodyPages: [2],
        referencePage: 24,
        occurrences: [{ page: 2, marker: '(Do et al., 2021)' }],
      };
      expect(resolvePdfHighlightQuery(sampleInline, 2, 23)).toBe('(Do et al., 2021)');
      expect(resolvePdfHighlightQuery(sampleInline, 2, 23)).not.toBe(fullBibRaw);
      expect(resolvePdfHighlightQuery(sampleInline, 24, 23)).toBe(fullBibRaw);

      renderWithProviders(
        <DocumentInspectorWorkspace essayId="131" report={report} embedded={true} />,
        { user: makeUser('teacher', 'pro') },
      );

      // Click "Page 2 · #7" in stream -> switches to PDF mode on Page 2 with in-text marker query!
      fireEvent.click(screen.getByTestId('stream-jump-pdf-0'));
      await waitFor(() =>
        expect(fetchPreviewSpy).toHaveBeenCalledWith(131, 2, '(Do et al., 2021)'),
      );
      expect(screen.getByTestId('pdf-active-highlight-banner').textContent).toContain(
        '(Do et al., 2021)',
      );
      expect(screen.getByTestId('pdf-active-highlight-banner').textContent).not.toContain(
        'Applied Intelligence, 51, 63–80',
      );

      // Open fullscreen PDF lightbox and verify Escape closes it + restores focus ([SUBPAGE-05])
      const expandBtn = await screen.findByTestId('pdf-lightbox-btn');
      expandBtn.focus();
      fireEvent.click(expandBtn);

      const lightbox = await screen.findByTestId('pdf-lightbox-modal');
      expect(lightbox.getAttribute('role')).toBe('dialog');
      expect(lightbox.getAttribute('aria-modal')).toBe('true');

      fireEvent.keyDown(document, { key: 'Escape' });
      await waitFor(() => expect(screen.queryByTestId('pdf-lightbox-modal')).toBeNull());
    });

    it('highlights exact citation tokens and NEVER mis-highlights random words like Asking or multi ([SUBPAGE-08])', () => {
      const randomWordHit = findInTextHighlightRange(
        'Asking users about multi-modal recommendations improves user satisfaction significantly.',
        {
          raw: 'Asking, Multi-Modal Recommendation Systems in Practice.',
          markerLabel: '[9]',
          inTextMarker: undefined,
          primaryAuthorSurname: undefined,
          citedYear: undefined,
        },
      );
      expect(randomWordHit).toBeNull();

      const authorYearHit = findInTextHighlightRange(
        'Recent Transformer encoders (Vaswani et al., 2017) outperform recurrent baselines.',
        {
          raw: 'Vaswani, A. et al. (2017). Attention Is All You Need.',
          markerLabel: '[1]',
          inTextMarker: undefined,
          primaryAuthorSurname: 'Vaswani',
          citedYear: '2017',
        },
      );
      expect(authorYearHit).not.toBeNull();
      expect(
        'Recent Transformer encoders (Vaswani et al., 2017) outperform recurrent baselines.'.slice(
          authorYearHit!.start,
          authorYearHit!.end,
        ),
      ).toBe('(Vaswani et al., 2017)');

      const multiBracketHit = findInTextHighlightRange(
        'Several benchmark papers [3, 7, 12] evaluate zero-shot transfer.',
        {
          raw: '[7] Radford et al. (2021). CLIP.',
          markerLabel: '[7]',
          inTextMarker: undefined,
          primaryAuthorSurname: 'Radford',
          citedYear: '2021',
        },
      );
      expect(multiBracketHit).not.toBeNull();
      expect(
        'Several benchmark papers [3, 7, 12] evaluate zero-shot transfer.'.slice(
          multiBracketHit!.start,
          multiBracketHit!.end,
        ),
      ).toBe('[3, 7, 12]');
    });

    it('provides accessible search, hides 0-count chips, uses h2 headings, mobile 2-segment switcher, and >=40px mobile PDF targets', async () => {
      vi.spyOn(api, 'fetchEssayPagePreviewUrl').mockResolvedValue('blob:mock-pdf');

      const report = makeReport({
        essay_id: 55,
        num_pages: 4,
        verdicts: [
          makeVerdict({
            citation_id: 'v-vn',
            numeric_index: 1,
            citation_raw: '[1] Lê Anh Cường (2022). Xử lý ngôn ngữ tự nhiên.',
            context: 'Nghiên cứu của [1] phân tích tiếng Việt.',
            label: 'verified',
          }),
        ],
      });

      const { container } = renderWithProviders(
        <DocumentInspectorWorkspace essayId="55" report={report} embedded={true} />,
        { user: makeUser('user', 'pro') },
      );

      // Heading hierarchy: h2 for Document View & Citation List (no h1 -> h3 skip)
      const h2Texts = Array.from(container.querySelectorAll('h2')).map((h) => h.textContent);
      expect(h2Texts).toContain('Document View');
      expect(h2Texts).toContain('Citation List');
      expect(container.querySelectorAll('h3')).toHaveLength(0);

      // 0-count filter chips hidden (only All & Verified should show, not Unverified (0))
      expect(container.textContent).not.toContain('Unverified (0)');
      expect(container.textContent).not.toContain('Source Not Found (0)');

      // Accessible Vietnamese accent-insensitive search input
      const searchInput = screen.getByTestId('inspector-search-input');
      expect(searchInput.getAttribute('aria-label')).toBeTruthy();
      fireEvent.change(searchInput, { target: { value: 'le anh cuong' } });
      expect(screen.getAllByTestId(/^page-citation-item-/)).toHaveLength(1);
      fireEvent.change(searchInput, { target: { value: 'nonexistent-xyz' } });
      expect(screen.queryAllByTestId(/^page-citation-item-/)).toHaveLength(0);
      fireEvent.change(searchInput, { target: { value: '' } });

      // Mobile 2-segment switcher (Document / Citations)
      expect(screen.getByTestId('inspector-mobile-switcher')).toBeDefined();
      const citationsMobileBtn = screen.getByTestId('mobile-pane-citations');
      fireEvent.click(citationsMobileBtn);
      expect(citationsMobileBtn.getAttribute('aria-pressed')).toBe('true');

      // Mobile PDF prev/next/zoom touch targets >= 40px on mobile
      fireEvent.click(screen.getByTestId('toggle-pdf-page-preview'));
      const prevBtn = await screen.findByTestId('pdf-prev-page-btn');
      const nextBtn = screen.getByTestId('pdf-next-page-btn');
      expect(prevBtn.className).toContain('min-h-[40px]');
      expect(prevBtn.className).toContain('min-w-[40px]');
      expect(nextBtn.className).toContain('min-h-[40px]');
    });
  });

  // =========================================================================
  // 3. OrphanDetectionPage ([SUBPAGE-01/02/10/11], [A11Y-01/11], [THEME-04])
  // =========================================================================
  describe('OrphanConsistencyWorkspace — Single-truth parity, zero false-green, semantic <button> cards', () => {
    it('matches selectReportIssueSummary counts and badges extracted in-text orphans as In-text p. X (never fake [207]) ([SUBPAGE-01])', () => {
      const report = makeReport({
        essay_id: 123,
        num_pages: 48,
        verdicts: [
          makeVerdict({
            citation_id: 'v-1',
            numeric_index: 1,
            citation_raw: '[1] Matched Paper (2020).',
            mapping_status: 'matched',
          }),
          makeVerdict({
            citation_id: 'v-2',
            numeric_index: 2,
            citation_raw: '[2] Duplicate Entry (2021). doi:10.1155/2021/8827416',
            cited_doi: '10.1155/2021/8827416',
            mapping_status: 'duplicate_reference',
          }),
          makeVerdict({
            citation_id: 'v-3',
            numeric_index: 3,
            citation_raw: '[3] Original Entry (2021). doi:10.1155/2021/8827416',
            cited_doi: '10.1155/2021/8827416',
            mapping_status: 'matched',
          }),
        ],
        extracted_citations: [
          {
            id: 901,
            raw_text: '(Noble, 2018)',
            citation_type: 'in_text',
            style: 'apa',
            authors: ['Noble'],
            year: '2018',
            page_num: 14,
            confidence: 0.9,
            mapping_status: 'missing_reference',
          } as Citation,
        ],
      });

      const summary = selectReportIssueSummary(report);
      const onSelect = vi.fn();

      const { container } = renderWithProviders(
        <OrphanConsistencyWorkspace
          report={report}
          embedded={true}
          onSelectVerdictInCitations={onSelect}
        />,
        { user: makeUser('user', 'pro') },
      );

      // KPI numbers equal selectReportIssueSummary(report) exactly
      expect(screen.getByTestId('consistency-kpi-linked').textContent).toContain(
        String(summary.linkingBreakdown.matched),
      );
      expect(screen.getByTestId('consistency-kpi-orphans').textContent).toContain(
        String(summary.linkingBreakdown.missingReference),
      );
      // KPI card 4 accurately titled "Duplicate References" when only duplicates exist ([SUBPAGE-10])
      expect(screen.getByTestId('consistency-kpi-other').textContent).toContain(
        'Duplicate References',
      );
      expect(container.textContent).toContain('Duplicates [3] (shared DOI)');

      // Honest "In-text p. 14" badge — NEVER synthetic out-of-range "[4]"!
      const markers = screen
        .getAllByTestId('consistency-entry-marker')
        .map((el) => el.textContent);
      expect(markers).toContain('In-text p. 14');
      expect(markers).not.toContain('[4]');

      // All verdict-backed interactive cards MUST be semantic <button type="button"> ([A11Y-01])
      const entryCards = screen.getAllByTestId('consistency-entry-card');
      const interactiveButtons = entryCards.filter((el) => el.tagName === 'BUTTON');
      expect(interactiveButtons.length).toBe(3); // v-1, v-2, v-3 all semantic buttons!
      for (const btn of interactiveButtons) {
        expect(btn.getAttribute('type')).toBe('button');
      }
      fireEvent.click(interactiveButtons[0]);
      expect(onSelect).toHaveBeenCalledTimes(1);

      // Light mode contrast: emerald-700 / amber-800 used (no emerald-600 / amber-600)
      expect(container.innerHTML).not.toContain('text-emerald-600');
      expect(container.innerHTML).not.toContain('text-amber-600');

      // Filter tab with 0 items shows neutral "No items match this filter" (NEVER "No Consistency Issues")
      const uncitedTab = screen.getByRole('button', { name: /Uncited/i });
      fireEvent.click(uncitedTab);
      expect(screen.getByTestId('consistency-filter-empty')).toBeDefined();
      expect(container.textContent).toContain('No items match this filter');
      expect(container.textContent).not.toContain('No Consistency Issues');
    });

    it('renders neutral "No extractable citations" (NEVER green "No Consistency Issues") on unscannable 0-citation PDF ([SUBPAGE-02])', () => {
      const scannedReport = makeReport({
        essay_id: 30,
        filename: 'kHOA HOC DU LIEU - NHOM 6.pdf',
        num_pages: 35,
        num_citations: 0,
        verdicts: [],
        references: [],
        extracted_citations: [],
        document_diagnostics: {
          is_scanned_pdf: true,
          is_unscannable: true,
          scanned_pages_count: 33,
          total_extractable_chars: 0,
          avg_chars_per_page: 0,
        },
        cis: {
          score: 0,
          is_unscannable: true,
          components: {},
          weights_used: {},
          num_citations: 0,
          num_unresolved: 0,
          disclaimer: 'Decision support only.',
        },
      });

      const { container } = renderWithProviders(
        <OrphanConsistencyWorkspace report={scannedReport} embedded={true} />,
        { user: makeUser('user', 'pro') },
      );

      expect(screen.getByTestId('consistency-unscannable-empty')).toBeDefined();
      expect(container.textContent).toContain('No extractable citations');
      expect(container.textContent).not.toContain('No Consistency Issues');
      expect(container.textContent).not.toContain('All citations are correctly linked');
    });
  });

  // =========================================================================
  // 4. CitationGraph/* & CitationGraphControls ([SUBPAGE-03/12/14], [A11Y-01/02/04], [THEME-06], [I18N-05], [REPORT-05])
  // =========================================================================
  describe('CitationGraph, InteractiveDecisionFlowBoard, EvidenceGraph & CitationGraphControls', () => {
    it('renders collision-free 3-column responsive CSS Grid, warm Solva espresso dark canvas (#11100D/#181612), zoom/fit controls, and scrolls detail card on node click', () => {
      const scrollIntoViewMock = vi.fn();
      const origScrollIntoView = HTMLElement.prototype.scrollIntoView;
      HTMLElement.prototype.scrollIntoView = scrollIntoViewMock;

      try {
        const verdict = makeVerdict({
          citation_id: 'cit-7',
          numeric_index: 7,
          citation_raw: '[7] Do, P. et al. (2021). Knowledge Graph BERT.',
          label: 'metadata_error',
          mismatched_fields: ['doi'],
          url_status: 'restricted_alive',
          matched_sources: [
            {
              source: 'crossref',
              title: 'Knowledge Graph BERT',
              authors: ['Do, P.'],
              year: '2021',
              doi: '10.1007/s10489-020-01851-9',
              matched_fields: ['title', 'authors', 'year'],
              checked_at: '2026-12-01T00:00:00Z',
            },
          ],
        });

        renderWithProviders(<InteractiveDecisionFlowBoard verdict={verdict} />, {
          user: makeUser('teacher', 'ultra'),
        });

        // Responsive 3-column CSS Grid prevents node overlap at 1280x800 & 1440x900
        const grid = screen.getByTestId('flow-responsive-grid');
        expect(grid.className).toContain(
          'md:grid-cols-[minmax(0,1fr)_minmax(220px,272px)_minmax(0,1fr)]',
        );

        // Zoom & Fit controls update stage zoom smoothly
        const stageCanvas = screen.getByTestId('flow-stage-canvas');
        expect(stageCanvas.getAttribute('data-stage-zoom')).toBe('1');
        fireEvent.click(screen.getByTestId('flow-zoom-out'));
        expect(stageCanvas.getAttribute('data-stage-zoom')).toBe('0.85');
        fireEvent.click(screen.getByTestId('flow-zoom-fit'));
        expect(stageCanvas.getAttribute('data-stage-zoom')).toBe('1');

        // Hub renders mismatched DOI ⚠ pill & Web node syncs restricted_alive status ([SUBPAGE-12])
        expect(screen.getByTestId('flow-central-hub').textContent).toContain('DOI ⚠');
        expect(screen.getByTestId('flow-sat-web').textContent).toContain('Paywalled');

        // Toggle dark view -> warm Solva espresso #11100D / #181612 (NEVER cool cyberpunk #091116 / #0D1820!)
        fireEvent.click(screen.getByTestId('flow-cinema-toggle'));
        const board = screen.getByTestId('interactive-decision-flow-board');
        expect(board.className).toContain('bg-[#11100D]');
        expect(board.className).not.toContain('bg-[#091116]');
        expect(screen.getByTestId('flow-central-hub').className).toContain('bg-[#181612]');
        expect(screen.getByTestId('flow-central-hub').className).not.toContain('bg-[#0D1820]');

        // Muted satellite maintains contrast-safe floor (never opacity-20/opacity-25)
        const openalexSat = screen.getByTestId('flow-sat-openalex');
        expect(openalexSat.className).not.toContain('opacity-20');
        expect(openalexSat.className).not.toContain('opacity-25');
        expect(openalexSat.className).toContain('text-[#DBD6CB]');

        // Clicking a satellite node triggers scrollIntoView on detail dock
        fireEvent.click(openalexSat);
        expect(scrollIntoViewMock).toHaveBeenCalled();
      } finally {
        HTMLElement.prototype.scrollIntoView = origScrollIntoView;
      }
    });

    it('renders semantic <button> reference cards & labeled search input in CitationGraphView ([A11Y-01/04]) and fixes CitationGraphControls dark contrast ([A11Y-02])', () => {
      const verdicts = [
        makeVerdict({
          citation_id: 'g-1',
          numeric_index: 1,
          citation_raw: '[1] First Paper (2022).',
          label: 'metadata_error',
        }),
        makeVerdict({
          citation_id: 'g-2',
          numeric_index: 2,
          citation_raw: '[2] Missing Source (2025).',
          label: 'suspected_hallucination',
        }),
      ];

      const onSelect = vi.fn();
      const { unmount } = renderWithProviders(
        <CitationGraphView
          verdicts={verdicts}
          onSelect={onSelect}
          onInspectDetails={vi.fn()}
        />,
        { user: makeUser('teacher', 'pro') },
      );

      // Search input has accessible aria-label ([A11Y-04])
      const searchInput = screen.getByTestId('graph-search-input');
      expect(searchInput.getAttribute('aria-label')).toBeTruthy();

      // Reference cards are semantic <button type="button"> elements ([A11Y-01])
      const card0 = screen.getByTestId('graph-ref-card-0');
      const card1 = screen.getByTestId('graph-ref-card-1');
      expect(card0.tagName).toBe('BUTTON');
      expect(card0.getAttribute('type')).toBe('button');
      expect(card1.tagName).toBe('BUTTON');
      fireEvent.click(card1);
      expect(onSelect).toHaveBeenCalledWith(verdicts[1]);
      unmount();

      // CitationGraphControls active pill uses semantic bg-primary text-primary-foreground & text-current (never text-indigo-100!)
      const { container } = renderWithProviders(
        <CitationGraphControls
          searchQuery=""
          onSearchChange={vi.fn()}
          viewMode="combined"
          onViewModeChange={vi.fn()}
          statusFilters={new Set(['matched'])}
          onToggleStatus={vi.fn()}
          labelFilters={new Set(['verified'])}
          onToggleLabel={vi.fn()}
          filteredCount={1}
          stats={{
            total: 2,
            integrityCounts: { matched: 2 },
            sourceCounts: { verified: 1, metadata_error: 1 },
            overridden: 0,
            domainExc: 0,
          }}
          hasFilters={true}
          onClearFilters={vi.fn()}
        />,
      );
      expect(container.innerHTML).not.toContain('text-indigo-100');
      expect(container.innerHTML).toContain('bg-primary text-primary-foreground');
      expect(container.innerHTML).toContain('focus-visible:ring-focus-ring');
    });

    it('renames red Check badge to Mismatch/Failed, title-cases field headings in EN/VI, and fixes Stage 2 Title & Metadata vs Context Match ([SUBPAGE-14], [I18N-05], [REPORT-05])', async () => {
      const contradictionVerdict = makeVerdict({
        citation_id: 'cit-contradiction',
        citation_raw: '[49] Accepted by SIGIR (2020).',
        label: 'suspected_hallucination',
        confidence: 0.92,
        triggered_rules: ['R-CONTENT-MISMATCH'],
        mismatched_fields: ['title', 'authors'],
        matched_sources: [],
        features: {
          title_sim_fuzzy: 1.0,
          title_sim_semantic: 1.0,
          content_alignment_score: 0.3,
          stance_label: 'contradiction_risk',
        },
      });

      const { graph: enGraph } = buildEvidenceGraph(contradictionVerdict, 'en');
      const enRulesNode = enGraph.children!.find((c) => c.id === 'rules')!;
      const enMismatchLabels = enRulesNode.children!
        .filter((c) => c.id.startsWith('mismatch-'))
        .map((c) => c.label);
      expect(enMismatchLabels).toContain('Title needs review');
      expect(enMismatchLabels).not.toContain('title needs review');

      const { graph: viGraph } = buildEvidenceGraph(contradictionVerdict, 'vi');
      const viRulesNode = viGraph.children!.find((c) => c.id === 'rules')!;
      const viMismatchLabels = viRulesNode.children!
        .filter((c) => c.id.startsWith('mismatch-'))
        .map((c) => c.label);
      expect(viMismatchLabels).toContain('Tiêu đề cần kiểm tra');
      expect(viMismatchLabels).not.toContain('tiêu đề cần kiểm tra');

      const { container } = renderWithProviders(
        <EvidenceGraph verdict={contradictionVerdict} />,
      );

      // Stage 2 separates Title & Metadata Match (100%) from Context match (30%) — NEVER mislabels 100% as "2. Content Match"
      const stage2 = screen.getByTestId('evidence-stage-2');
      expect(stage2.textContent).toContain('2. Title & Metadata Match');
      expect(stage2.textContent).toContain('100% match');
      expect(stage2.textContent).toContain('Context match: 30%');
      expect(stage2.textContent).not.toContain('2. Content Match');

      // Failed error pill uses Mismatch / Failed — NEVER confusing red "Check" badge
      const mismatchNode = screen.getByTestId('evidence-node-mismatch-0');
      expect(mismatchNode.textContent).toContain('Mismatch');
      expect(mismatchNode.textContent).not.toMatch(/\bCheck\b/);
      const verdictNode = screen.getByTestId('evidence-node-verdict');
      expect(verdictNode.textContent).toContain('Failed');
      expect(container.textContent).toContain('Title needs review');
    });
  });
});
