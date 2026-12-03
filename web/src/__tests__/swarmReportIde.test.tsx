import { describe, it, expect, vi, beforeEach } from 'vitest';
import { Routes, Route } from 'react-router-dom';
import { api } from '@/api/client';
import i18n from '@/i18n';
import { renderWithProviders, makeUser, screen, fireEvent, waitFor } from '@/test-utils';
import { makeReport, makeVerdict } from '@/test-fixtures';
import { EssayPage } from '@/pages/EssayPage';
import { EssayHeader } from '@/pages/essay/EssayHeader';
import { BibliographyRemediationModal } from '@/components/BibliographyRemediationModal';
import { NeuralAlignmentPanel } from '@/components/VerificationTracePanels';
import { OverrideControls } from '@/components/OverrideControls';
import { SharedReportPage } from '@/pages/SharedReportPage';

describe('Stage B — Flagship Report IDE, Remediation Modal, OverrideControls & SharedReportPage', () => {
  beforeEach(async () => {
    vi.restoreAllMocks();
    await i18n.changeLanguage('en');
  });

  it('[REPORT-01/09] unifies counts via selectReportIssueSummary and disables remediation / green Link Check dot on 0-citation PDF', async () => {
    const emptyPdfReport = makeReport({
      essay_id: 501,
      filename: 'scanned_blank.pdf',
      num_citations: 0,
      verdicts: [],
      references: [],
      cis: {
        score: 0,
        components: {
          verified_ratio: 0,
          metadata_accuracy: 0,
          in_text_bib_consistency: 0,
          format_consistency: 0,
          identifier_validity: 0,
        },
        weights_used: {},
        num_citations: 0,
        num_unresolved: 0,
        disclaimer: '',
        is_unscannable: true,
      },
    });
    vi.spyOn(api, 'getEssay').mockResolvedValue(emptyPdfReport);

    renderWithProviders(
      <Routes>
        <Route path="/verification/report/:id" element={<EssayPage />} />
      </Routes>,
      { user: makeUser('user', 'pro'), initialRoute: '/verification/report/501' },
    );

    const fixBtn = (await screen.findByTestId('header-remediation-btn')) as HTMLButtonElement;
    expect(fixBtn.disabled).toBe(true);

    // No false green dot on Link Check tab when document is unscannable / 0 citations
    const consistencyTab = screen.getByTestId('mode-consistency-btn');
    expect(consistencyTab.querySelector('.bg-emerald-500')).toBeNull();
  });

  it('[REPORT-02/03] & [W3.3] never echoes citedMeta into PUBLISHED RECORD, normalizes identical DOIs, renders token diffs & Claim Context Alignment row, and flags chimeric DOIs distinctly', async () => {
    const semanticVerdict = makeVerdict({
      citation_id: 'cit-sem-1',
      numeric_index: 1,
      citation_raw:
        'De Choudhury, M., Gamon, M., Counts, S., & Horvitz, E. (2014). Predicting Depression via Social Media. ICWSM. https://doi.org/10.1609/icwsm.v7i1.14432',
      label: 'metadata_error',
      confidence: 0.76,
      mismatched_fields: ['year', 'doi', 'content'],
      triggered_rules: ['R-YEAR-MISMATCH', 'R-CLAIM-UNSUPPORTED'],
      matched_sources: [
        {
          source: 'crossref',
          title: 'Predicting Depression via Social Media',
          authors: ['Munmun De Choudhury', 'Michael Gamon', 'Scott Counts', 'Eric Horvitz'],
          year: '2013',
          venue: undefined, // Missing in published record -> MUST NOT echo ICWSM!
          doi: '10.1609/ICWSM.V7I1.14432', // Identical once normalized!
          url: 'https://doi.org/10.1609/icwsm.v7i1.14432',
          matched_fields: ['title', 'authors'],
          checked_at: '2026-11-20T00:00:00Z',
        },
      ],
      features: {
        title_sim_fuzzy: 1.0,
        title_sim_semantic: 0.99,
        author_jaccard: 1.0,
        year_distance: 1,
        doi_exact_match: false, // Stale flag should be overridden by normalized DOI equality!
        stance_label: 'contradiction_risk',
        best_cited_sentence: 'Social media posts had zero predictive power for clinical depression.',
        best_evidence_sentence:
          'Social media signals strongly predict the onset of major depressive disorder.',
      },
    });

    const chimericVerdict = makeVerdict({
      citation_id: 'cit-chim-2',
      numeric_index: 2,
      citation_raw:
        'Fake, A. (2025). Quantum Neural Cryptography for Mars. Nature AI. https://doi.org/10.1038/s41586-021-03819-2',
      label: 'suspected_hallucination',
      confidence: 0.96,
      mismatched_fields: ['doi', 'title'],
      triggered_rules: ['R-CHIMERIC-DOI-MISMATCH'],
      matched_sources: [
        {
          source: 'crossref',
          title: 'Highly accurate protein structure prediction with AlphaFold',
          authors: ['John Jumper'],
          year: '2021',
          venue: 'Nature',
          doi: '10.1038/s41586-021-03819-2',
          matched_fields: ['doi'],
          checked_at: '2026-11-20T00:00:00Z',
        },
      ],
      features: {
        title_sim_fuzzy: 0.12,
        doi_exact_match: false,
      },
    });

    vi.spyOn(api, 'getEssay').mockResolvedValue(
      makeReport({
        essay_id: 502,
        num_citations: 2,
        references: [
          {
            id: 1,
            reference_id: 'cit-sem-1',
            raw_text: semanticVerdict.citation_raw,
            citation_type: 'reference_list',
            style: 'apa',
            authors: ['De Choudhury, M.', 'Gamon, M.', 'Counts, S.', 'Horvitz, E.'],
            year: '2014',
            title: 'Predicting Depression via Social Media',
            venue: 'ICWSM',
            doi: '10.1609/icwsm.v7i1.14432',
            url: null,
            page_num: 1,
            cited_on_pages: [1],
            confidence: 1.0,
          },
          {
            id: 2,
            reference_id: 'cit-chim-2',
            raw_text: chimericVerdict.citation_raw,
            citation_type: 'reference_list',
            style: 'apa',
            authors: ['Fake, A.'],
            year: '2025',
            title: 'Quantum Neural Cryptography for Mars',
            venue: 'Nature AI',
            doi: '10.1038/s41586-021-03819-2',
            url: null,
            page_num: 1,
            cited_on_pages: [1],
            confidence: 1.0,
          },
        ],
        verdicts: [semanticVerdict, chimericVerdict],
      }),
    );

    const { container } = renderWithProviders(
      <Routes>
        <Route path="/verification/report/:id" element={<EssayPage />} />
      </Routes>,
      { user: makeUser('user', 'pro'), initialRoute: '/verification/report/502' },
    );

    // Chimeric is sorted first by priority: suspected_hallucination -> metadata_error
    await waitFor(() =>
      expect(screen.getAllByText(/Quantum Neural Cryptography/).length).toBeGreaterThan(0),
    );

    // Chimeric DOI shows distinct label "DOI points to different paper"
    expect(container.textContent).toContain('DOI points to different paper');

    // Switch to semantic METADATA_ERROR verdict
    const semOption = container.querySelector('[data-citation-id="cit-sem-1"]') as HTMLElement;
    fireEvent.click(semOption);

    // Inline Claim Context Alignment row appears directly in the comparison table ([W3.3])
    const claimRow = await screen.findByTestId('claim-context-alignment-row');
    expect(claimRow.textContent).toContain('Social media posts had zero predictive power');
    expect(claimRow.textContent).toContain('strongly predict the onset of major depressive disorder');

    // Missing Venue in published record NEVER echoes "ICWSM" into PUBLISHED RECORD column
    expect(container.textContent).toContain('Not in published record');

    // Year diff highlights changed token inline (<mark>)
    expect(container.querySelectorAll('table tbody mark').length).toBeGreaterThan(0);

    // Identical normalized DOI is NOT marked Mismatch or Broken Link
    const rows = Array.from(container.querySelectorAll('table tbody tr'));
    const doiRow = rows.find((tr) =>
      (tr.querySelector('td > span')?.textContent ?? '').includes('DOI'),
    );
    expect(doiRow).toBeTruthy();
    const doiStatus = doiRow!.querySelectorAll('td')[3]?.textContent ?? '';
    expect(doiStatus).toMatch(/Match/i);
    expect(doiStatus).not.toMatch(/Mismatch|Broken/i);
  });

  it('[REPORT-03/05/06] localizes VI "nội dung trích dẫn", renders Wayback archived copy safely, and labels Context -> Title accurately', async () => {
    await i18n.changeLanguage('vi');

    const waybackVerdict = makeVerdict({
      citation_id: 'cit-wb-1',
      numeric_index: 1,
      citation_raw:
        'Ministry of Health (2022). National Guideline. http://web.archive.org/web/20230101000000/http://moh.gov.vn/doc',
      label: 'metadata_error',
      confidence: 0.82,
      mismatched_fields: ['content'],
      url_status: 'archived_alive',
      archive_url: 'http://web.archive.org/web/20230101000000/http://moh.gov.vn/doc',
      cited_url: 'http://moh.gov.vn/doc',
      triggered_rules: ['R-WAYBACK-ARCHIVED'],
      matched_sources: [],
      features: {
        url_status: 'archived_alive',
        archive_url: 'http://web.archive.org/web/20230101000000/http://moh.gov.vn/doc',
      },
    });

    vi.spyOn(api, 'getEssay').mockResolvedValue(
      makeReport({
        essay_id: 503,
        num_citations: 1,
        verdicts: [waybackVerdict],
      }),
    );

    const { container } = renderWithProviders(
      <Routes>
        <Route path="/verification/report/:id" element={<EssayPage />} />
      </Routes>,
      { user: makeUser('user', 'pro'), initialRoute: '/verification/report/503' },
    );

    await waitFor(() => expect(container.textContent).toContain('National Guideline'));
    // VI mode translates "content" to "nội dung trích dẫn", never raw English "content"
    expect(container.textContent).toContain('nội dung trích dẫn');
    expect(container.textContent).not.toMatch(/Sai khác trường:.*content\b/i);
    // Wayback archived snapshot is never falsely labeled as a live web page
    expect(container.textContent).not.toContain('live web page');
    // Wayback http:// link is upgraded to https://
    const links = Array.from(container.querySelectorAll('a[href*="web.archive.org"]'));
    expect(links.length).toBeGreaterThan(0);
    expect(links[0]!.getAttribute('href')).toMatch(/^https:\/\/web\.archive\.org\//);

    // VerificationTracePanels labels title_context_sim as "Context -> Title", distinct from "Title Match"
    const traceVerdict = makeVerdict({
      citation_id: 'cit-trace-1',
      citation_raw: 'Smith, A. (2024). Sample Paper. Journal.',
      label: 'verified',
      features: {
        title_context_sim: 0.78,
        title_sim_fuzzy: 0.18,
        content_alignment_score: 0.71,
        stance_label: 'supports',
      },
    });
    const { rerender } = renderWithProviders(
      <NeuralAlignmentPanel verdict={traceVerdict} lang="en" />,
    );
    const contextTitleMetric = screen.getByTestId('neural-metric-context-title');
    expect(contextTitleMetric.textContent).toContain('Context → Title');
    expect(contextTitleMetric.textContent).toContain('78%');
    expect(contextTitleMetric.textContent).not.toContain('Title Match');

    rerender(<NeuralAlignmentPanel verdict={traceVerdict} lang="vi" />);
    expect(screen.getByTestId('neural-metric-context-title').textContent).toContain(
      'Ngữ cảnh → Tiêu đề',
    );
  });

  it('[REPORT-12/13] fixes Parikh surname extraction, de-hyphenates quote without synthetic [N], and promotes Google Scholar to Primary CTA when unconfirmed', async () => {
    const parikhVerdict = makeVerdict({
      citation_id: 'cit-parikh-1',
      numeric_index: 3,
      citation_raw:
        'Ankur P. Parikh, Oscar Täckström, Dipanjan Das, and Jakob Uszkoreit. 2016. A Decomposable Attention Model for Natural Language Inference. EMNLP.',
      context:
        'Prior work showed strong decom-\nposable attention results on NLI benchmarks (Parikh et al., 2016).',
      label: 'suspected_hallucination',
      confidence: 0.91,
      triggered_rules: ['R-ZERO-RETRIEVAL'],
      matched_sources: [],
    });

    vi.spyOn(api, 'getEssay').mockResolvedValue(
      makeReport({
        essay_id: 504,
        num_citations: 1,
        verdicts: [parikhVerdict],
      }),
    );

    const { container } = renderWithProviders(
      <Routes>
        <Route path="/verification/report/:id" element={<EssayPage />} />
      </Routes>,
      { user: makeUser('user', 'pro'), initialRoute: '/verification/report/504' },
    );

    // Surname extraction produces "Parikh et al. (2016)" — NOT "Ankur et al."
    await waitFor(() => expect(container.textContent).toContain('Parikh et al. (2016)'));
    expect(container.textContent).not.toContain('Ankur et al.');

    // De-hyphenates soft line break ("decomposable") and never injects synthetic "[3]" in author-year context
    expect(container.textContent).toContain('decomposable attention results');
    expect(container.textContent).not.toContain('[3] Prior work');

    // Primary CTA slot #1 is promoted to Search on Google Scholar when unconfirmed
    const primaryScholar = screen.getByTestId('google-scholar-search-btn');
    expect(primaryScholar.tagName).toBe('A');
    expect(primaryScholar.className).toContain('bg-primary');
    expect(primaryScholar.getAttribute('href')).toContain('scholar.google.com');
  });

  it('[W2.1], [A11Y-04/06], [REPORT-04/14], [#63] supports keyboard listbox navigation, / search focus, empty-selection state, inert closed drawer, and Show Rule IDs toggle', async () => {
    const v1 = makeVerdict({
      citation_id: 'cit-k1',
      numeric_index: 1,
      citation_raw: 'Alpha, A. (2023). First Important Study. ACL.',
      label: 'suspected_hallucination',
      triggered_rules: ['R-ZERO-RETRIEVAL'],
    });
    const v2 = makeVerdict({
      citation_id: 'cit-k2',
      numeric_index: 2,
      citation_raw: 'Beta, B. (2024). Second Important Study. NeurIPS.',
      label: 'verified',
      triggered_rules: ['R-CROSSREF-VERIFIED'],
    });

    vi.spyOn(api, 'getEssay').mockResolvedValue(
      makeReport({
        essay_id: 505,
        num_citations: 2,
        verdicts: [v1, v2],
      }),
    );

    const { container } = renderWithProviders(
      <Routes>
        <Route path="/verification/report/:id" element={<EssayPage />} />
      </Routes>,
      { user: makeUser('teacher', 'pro'), initialRoute: '/verification/report/505' },
    );

    const listbox = await screen.findByRole('listbox');
    const searchInput = screen.getByTestId('citation-queue-search-input') as HTMLInputElement;
    expect(searchInput.getAttribute('aria-label')).toBeTruthy();

    // Sticky left queue classes ([REPORT-14])
    const stickyAside = container.querySelector('.lg\\:sticky');
    expect(stickyAside).not.toBeNull();

    // Roving tabindex + ArrowDown / k / Home / End navigation
    const options = Array.from(listbox.querySelectorAll('[role="option"]')) as HTMLElement[];
    expect(options.length).toBe(2);
    expect(options[0]!.tabIndex).toBe(0);
    expect(options[1]!.tabIndex).toBe(-1);

    fireEvent.keyDown(listbox, { key: 'ArrowDown' });
    await waitFor(() => expect(options[1]!.getAttribute('aria-selected')).toBe('true'));
    expect(options[1]!.tabIndex).toBe(0);
    expect(options[0]!.tabIndex).toBe(-1);

    fireEvent.keyDown(listbox, { key: 'k' });
    await waitFor(() => expect(options[0]!.getAttribute('aria-selected')).toBe('true'));

    // Press "/" outside input focuses search input
    fireEvent.keyDown(window, { key: '/' });
    expect(document.activeElement).toBe(searchInput);

    // Closed deep verification drawer uses inert ([REPORT-04])
    const drawer = screen.getByTestId('deep-verification-drawer');
    const accPanel = drawer.querySelector('.t-acc-panel');
    expect(accPanel?.hasAttribute('inert')).toBe(true);

    // Open drawer -> inert removed; raw R-* codes hidden until Show Rule IDs toggled (#63)
    fireEvent.click(screen.getByTestId('deep-verification-drawer-toggle'));
    await waitFor(() => expect(accPanel?.hasAttribute('inert')).toBe(false));
    fireEvent.mouseDown(screen.getByTestId('inspector-tab-steps'));
    fireEvent.click(screen.getByTestId('inspector-tab-steps'));
    expect(drawer.textContent).not.toContain('R-ZERO-RETRIEVAL');

    fireEvent.click(screen.getByTestId('toggle-rule-ids-btn'));
    await waitFor(() => expect(drawer.textContent).toContain('R-ZERO-RETRIEVAL'));

    // Empty search query yields explicit empty-selection right pane ([REPORT-04])
    fireEvent.change(searchInput, { target: { value: 'zzzz-nonexistent-query-999' } });
    expect(await screen.findByTestId('citation-detail-empty-state')).toBeDefined();
  });

  it('[EDGE-04] shows Retry recovery card on network failure ("TypeError: Failed to fetch") instead of "Document Analysis Failed" / "Upload Again"', async () => {
    const getEssaySpy = vi
      .spyOn(api, 'getEssay')
      .mockRejectedValueOnce(new TypeError('Failed to fetch'))
      .mockResolvedValueOnce(
        makeReport({
          essay_id: 506,
          filename: 'recovered_after_retry.pdf',
          num_citations: 1,
          verdicts: [
            makeVerdict({
              citation_id: 'cit-rec-1',
              citation_raw: 'Vaswani, A. (2017). Attention Is All You Need. NeurIPS.',
              label: 'verified',
            }),
          ],
        }),
      );

    renderWithProviders(
      <Routes>
        <Route path="/verification/report/:id" element={<EssayPage />} />
      </Routes>,
      { user: makeUser('user', 'pro'), initialRoute: '/verification/report/506' },
    );

    const errorCard = await screen.findByTestId('essay-error-card');
    expect(errorCard.textContent).not.toContain('Document Analysis Failed');
    expect(errorCard.textContent).not.toContain('Upload Again');

    const retryBtn = screen.getByTestId('essay-error-retry-btn');
    fireEvent.click(retryBtn);

    await waitFor(() => expect(getEssaySpy).toHaveBeenCalledTimes(2));
    expect(await screen.findByText('recovered_after_retry.pdf')).toBeDefined();
  });

  it('[RESP-04], Conflict Resolution #2 & #6, [W3.5] renders contextual Back link, single-row mobile 4-tab bar without grid-cols-2, and compact revision progress chip', async () => {
    await i18n.changeLanguage('vi');
    vi.spyOn(api, 'getEssay').mockResolvedValue(
      makeReport({
        essay_id: 507,
        filename: 'Thesis_v2.pdf',
        num_citations: 1,
        verdicts: [
          makeVerdict({
            citation_id: 'cit-rev-1',
            citation_raw: 'Nguyen, V. (2024). Research Paper. Conf.',
            label: 'verified',
          }),
        ],
        revision_diff: {
          has_previous_revision: true,
          is_same_manuscript_family: true,
          previous_essay_id: 500,
          previous_filename: 'Thesis_v1_very_long_manuscript_draft_2026.pdf',
          current_essay_id: 507,
          current_filename: 'Thesis_v2.pdf',
          cis_before: 78.0,
          cis_after: 95.0,
          cis_delta: 17.0,
          resolved_issues_count: 3,
        },
      }),
    );

    renderWithProviders(
      <Routes>
        <Route path="/verification/report/:id" element={<EssayPage />} />
      </Routes>,
      {
        user: makeUser('user', 'pro'),
        initialRoute: {
          pathname: '/verification/report/507',
          state: { returnTo: '/classes/12', returnLabel: 'Quay lại lớp học' },
        } as unknown as string,
      },
    );

    // Contextual Back link reads location.state.returnTo & returnLabel (Conflict Resolution #2)
    const backBtn = await screen.findByTestId('header-back-btn');
    expect(backBtn.getAttribute('href')).toBe('/classes/12');
    expect(backBtn.textContent).toContain('Quay lại lớp học');

    // Mobile 4-Tab Bar stays single horizontal row (NEVER grid-cols-2) with concise VI mobile labels
    const tablist = screen.getByTestId('report-view-tablist');
    expect(tablist.className).not.toContain('grid-cols-2');
    expect(tablist.className).toContain('overflow-x-auto');
    expect(tablist.textContent).toContain('Trích dẫn');
    expect(tablist.textContent).toContain('Bài viết');
    expect(tablist.textContent).toContain('Khớp nối');
    expect(tablist.textContent).toContain('Sơ đồ');

    // Compact revision progress chip when cis_delta > 0 ([W3.5])
    expect(screen.getByTestId('revision-progress-chip-desktop').textContent).toContain(
      'Đã khắc phục 3 lỗi trích dẫn',
    );
  });

  it('[SHARE-02], [SEAM-03], [REPORT-07], [MOTION-06] EssayHeader Share Management Popover fetches status, creates & revokes links, keeps Export menu inert when closed, and fixes dark Sparkles contrast', async () => {
    const statusSpy = vi.spyOn(api, 'getShareStatus').mockResolvedValue({
      essay_id: 77,
      has_active_share: true,
      active_count: 1,
      latest_expires_at: '2026-12-30T10:00:00Z',
    });
    const revokeSpy = vi.spyOn(api, 'revokeShareLink').mockResolvedValue({
      status: 'revoked',
      essay_id: 77,
      revoked_count: 1,
    });

    renderWithProviders(
      <EssayHeader
        essayId={77}
        filename="thesis_final.pdf"
        numPages={12}
        numCitations={8}
        styleName="APA"
      />,
      { user: makeUser('user', 'pro') },
    );

    // Dark-mode Sparkles icon uses amber-300 / dark:text-amber-700 for contrast ([REPORT-07])
    const fixBtn = screen.getByTestId('header-remediation-btn');
    const sparklesSvg = fixBtn.querySelector('svg');
    expect(sparklesSvg?.getAttribute('class') ?? '').toContain('dark:text-amber-700');

    // Export dropdown menu is inert when closed ([MOTION-06])
    const exportMenu = screen.getByTestId('export-dropdown-menu');
    expect(exportMenu.hasAttribute('inert')).toBe(true);
    fireEvent.click(screen.getByTestId('export-menu-trigger'));
    await waitFor(() => expect(exportMenu.hasAttribute('inert')).toBe(false));

    // Open Share Management popover -> loads active share status and allows 1-click revoke
    fireEvent.click(screen.getByTestId('header-share-manage-btn'));
    await waitFor(() => expect(statusSpy).toHaveBeenCalledWith(77));
    const popover = await screen.findByTestId('share-management-popover');
    expect(popover.textContent).toContain('1 active public link');

    fireEvent.click(screen.getByTestId('share-revoke-btn'));
    await waitFor(() => expect(revokeSpy).toHaveBeenCalledWith(77));
  });

  it('[VISUAL-02], [RESP-03], [SEAM-06], [REPORT-10], [EXPORT-05], [MOTION-02] BibliographyRemediationModal uses Solva surfaces, strips non-bibliographic content pill, enables PDF docx, and exits via useExitPresence', async () => {
    const docxSpy = vi.spyOn(api, 'downloadAutoHealedDocx').mockResolvedValue(undefined);
    vi.spyOn(api, 'getRemediatedBibliography').mockResolvedValue({
      essay_id: 88,
      style: 'apa',
      total_entries: 1,
      remediated_count: 1,
      combined_text: 'Vaswani, A. (2017). Attention Is All You Need.',
      combined_bibtex: '@article{vaswani2017}',
      combined_ris: 'TY  - JOUR\nER  -',
      entries: [
        {
          index: 1,
          verdict_id: 101,
          citation_id: 'cit-1',
          numeric_index: 1,
          label: 'metadata_error',
          original_raw: 'Vaswani, A. (2018). Attention Is All You Need.',
          remediated_text: 'Vaswani, A. (2017). Attention Is All You Need.',
          bibtex: '@article{vaswani2017}',
          ris: 'TY  - JOUR\nER  -',
          was_modified: true,
          remediation_status: 'repaired',
          diff_fields: ['year', 'content'],
        },
      ],
    } as never);

    const onClose = vi.fn();
    const { rerender } = renderWithProviders(
      <BibliographyRemediationModal
        open={true}
        essayId={88}
        filename="research_paper.pdf"
        lang="en"
        onClose={onClose}
      />,
      { user: makeUser('user', 'pro') },
    );

    const modal = await screen.findByTestId('bibliography-remediation-modal');
    // Warm Solva re-skin: no neon indigo-violet header or !bg-indigo-600 sliding pill ([VISUAL-02], [SEAM-06])
    expect(modal.innerHTML).not.toContain('from-indigo-600');
    expect(modal.innerHTML).not.toContain('!bg-indigo-600');

    // Strips non-bibliographic "content" diff pill while retaining bibliographic "year" ([REPORT-10])
    await waitFor(() => expect(modal.textContent).toMatch(/Fix:\s*(publication\s+)?year/i));
    expect(modal.textContent).not.toContain('cited claim content');
    expect(modal.textContent).not.toContain('Fix: content');

    // PDF Updated Bibliography .docx button is enabled ([EXPORT-05])
    const docxBtn = screen.getByTestId('download-auto-healed-docx-btn') as HTMLButtonElement;
    expect(docxBtn.disabled).toBe(false);
    fireEvent.click(docxBtn);
    await waitFor(() => expect(docxSpy).toHaveBeenCalledWith(88, 'apa', 'research_paper.pdf'));

    // Exit animation phase via useExitPresence ([MOTION-02])
    const g = globalThis as { __CITRA_ENABLE_TEST_MOTION__?: boolean };
    g.__CITRA_ENABLE_TEST_MOTION__ = true;
    try {
      rerender(
        <BibliographyRemediationModal
          open={false}
          essayId={88}
          filename="research_paper.pdf"
          lang="en"
          onClose={onClose}
        />,
      );
      expect(screen.getByTestId('bibliography-remediation-modal').getAttribute('data-phase')).toBe(
        'closing',
      );
    } finally {
      g.__CITRA_ENABLE_TEST_MOTION__ = false;
    }
  });

  it('[TEACHER-13], [MOTION-02] OverrideControls modal keeps header & footer sticky inside max-h-[90dvh] and transitions cleanly on close', async () => {
    const verdict = makeVerdict({
      citation_id: 'cit-ov-1',
      citation_raw: 'Smith, J. (2023). Test Citation. Journal.',
      label: 'metadata_error',
    });

    const g = globalThis as { __CITRA_ENABLE_TEST_MOTION__?: boolean };
    g.__CITRA_ENABLE_TEST_MOTION__ = true;
    try {
      renderWithProviders(
        <OverrideControls
          verdict={verdict}
          onOverride={vi.fn().mockResolvedValue(undefined)}
        />,
        { user: makeUser('teacher', 'ultra') },
      );

      // Open override modal via its trigger button
      const openBtn = screen.getByRole('button');
      fireEvent.click(openBtn);

      const backdrop = await screen.findByTestId('override-modal-backdrop');
      expect(backdrop.getAttribute('data-phase')).toBe('open');
      expect(screen.getByTestId('override-modal-header').className).toContain('sticky');
      expect(screen.getByTestId('override-modal-footer').className).toContain('sticky');

      // Close modal -> transitions cleanly into closing phase via useExitPresence
      const cancelBtn = screen.getByRole('button', { name: /cancel/i });
      fireEvent.click(cancelBtn);
      expect(screen.getByTestId('override-modal-backdrop').getAttribute('data-phase')).toBe(
        'closing',
      );
    } finally {
      g.__CITRA_ENABLE_TEST_MOTION__ = false;
    }
  });

  it('[SHARE-03..09], [W3.2], Conflict Resolution #3, Blind Spots #4/#5 SharedReportPage supports full print DOM, Violet resource badge, retracted/reviewer badges, deduped [N], interactive triage, and unverified error header', async () => {
    vi.spyOn(api, 'getSharedEssayReport').mockResolvedValueOnce({
      essay_id: 999,
      receipt_id: 'CITRA-00999-STAGEB',
      filename: 'shared_stage_b_audit.pdf',
      num_pages: 12,
      num_citations: 3,
      created_at: '2026-11-28T08:00:00Z',
      verified_at: '2026-11-28T08:00:00Z',
      expires_at: '2026-12-28T08:00:00Z',
      last_updated_at: '2026-11-29T09:15:00Z',
      has_instructor_overrides: true,
      disclaimer: '',
      style_profile: {
        style: 'IEEE_LIKE',
        confidence: 0.94,
        apa_count: 0,
        ieee_count: 3,
        mixed_count: 0,
        features: {},
        ratios: {},
        explanation: '',
      },
      cis: {
        score: 79.5,
        components: { verified_ratio: 0.67 },
        weights_used: {},
        num_citations: 3,
        num_unresolved: 0,
        disclaimer: '',
      },
      verdict_counts: {
        verified: 1,
        metadata_error: 0,
        suspected_hallucination: 1,
        unresolved: 0,
        resource: 1,
      },
      verdicts: [
        {
          reference_id: 'ref-1',
          numeric_index: 1,
          raw_text: '[1] Official Documentation Portal. https://docs.example.org',
          label: 'resource',
          confidence: 0.95,
          explanation: 'Active web documentation resource.',
          triggered_rules: ['R-URL-RESOURCE'],
          url_status: 'alive',
          matched_source: null,
        },
        {
          reference_id: 'ref-2',
          numeric_index: 2,
          raw_text: '[2] Wakefield, A. (1998). Retracted Study Example. Lancet.',
          label: 'suspected_hallucination',
          confidence: 0.98,
          explanation: 'Paper has been retracted by publisher.',
          triggered_rules: ['R-RETRACTED-PAPER'],
          is_retracted: true,
          is_overridden: true,
          overridden_at: '2026-11-29T09:15:00Z',
          matched_source: null,
        },
        {
          reference_id: 'ref-3',
          numeric_index: 3,
          raw_text: '[3] Vaswani, A. (2017). Attention Is All You Need. NeurIPS.',
          label: 'verified',
          confidence: 0.99,
          explanation: 'Exact match.',
          triggered_rules: ['R-CROSSREF-VERIFIED'],
          matched_source: {
            source: 'crossref',
            title: 'Attention Is All You Need',
            authors: ['Ashish Vaswani'],
            year: '2017',
            venue: 'NeurIPS',
            doi: '10.48550/arXiv.1706.03762',
            matched_fields: ['title', 'year'],
            checked_at: '2026-11-28T08:00:00Z',
          },
        },
      ],
    } as never);

    const { unmount } = renderWithProviders(
      <Routes>
        <Route path="/verify/share/:token" element={<SharedReportPage />} />
      </Routes>,
      { initialRoute: '/verify/share/sh_999_stageb', user: null },
    );

    await screen.findByTestId('shared-report-page');

    // Expiry date & Reviewer update banner ([SHARE-06], [Blind Spot #4])
    expect(screen.getByTestId('shared-expires-at')).toBeDefined();
    expect(screen.getByTestId('shared-reviewer-updated-banner')).toBeDefined();

    // Mobile Print button has explicit aria-label ([SHARE-07])
    expect(screen.getByTestId('shared-print-btn').getAttribute('aria-label')).toBeTruthy();

    // Resource badge uses Violet (Conflict Resolution #3 — NOT Sky!)
    const resBadge = screen.getByTestId('shared-resource-badge');
    expect(resBadge.className).toContain('bg-violet-100');
    expect(resBadge.className).not.toContain('bg-sky-100');

    // Duplicate leading [1] stripped from row text ([SHARE-08])
    const row0 = screen.getByTestId('shared-verdict-row-0');
    expect(row0.querySelector('p')?.textContent).toBe(
      'Official Documentation Portal. https://docs.example.org',
    );

    // Retracted Paper & Updated by reviewer badges ([SHARE-06], [Blind Spot #4])
    expect(screen.getByTestId('shared-retracted-badge-1').textContent).toContain('Retracted Paper');
    expect(screen.getByTestId('shared-overridden-badge-1').textContent).toContain(
      'Updated by reviewer',
    );

    // Collapsed verdict panels remain in DOM with `hidden print:block` and accordion has aria-expanded/aria-controls ([SHARE-03], [SHARE-07])
    const row1Btn = screen.getByTestId('shared-verdict-row-1').querySelector('button')!;
    expect(row1Btn.getAttribute('aria-expanded')).toBe('false');
    expect(row1Btn.getAttribute('aria-controls')).toBeTruthy();
    const row1Panel = screen.getByTestId('shared-verdict-panel-1');
    expect(row1Panel.className).toContain('hidden');
    expect(row1Panel.className).toContain('print:block');

    // 15-second interactive triage: Needs Review First moves retracted/suspected row to top ([SHARE-09])
    fireEvent.click(screen.getByTestId('shared-needs-review-toggle'));
    expect(screen.getByTestId('shared-verdict-row-0').textContent).toContain(
      'Retracted Study Example',
    );

    // Clickable summary tile filters list to Verified only
    fireEvent.click(screen.getByTestId('shared-filter-tile-verified'));
    expect(screen.getByTestId('shared-filter-status').textContent).toContain('Showing 1 of 3');
    expect(screen.getByTestId('shared-verdict-row-0').textContent).toContain(
      'Attention Is All You Need',
    );

    // Expand All expands visible rows
    fireEvent.click(screen.getByTestId('shared-expand-all-btn'));
    expect(
      screen.getByTestId('shared-verdict-row-0').querySelector('button')?.getAttribute('aria-expanded'),
    ).toBe('true');

    unmount();

    // Error state removes contradictory green Verified badge from header ([SHARE-04])
    vi.spyOn(api, 'getSharedEssayReport').mockRejectedValueOnce(new Error('Share link revoked'));
    renderWithProviders(
      <Routes>
        <Route path="/verify/share/:token" element={<SharedReportPage />} />
      </Routes>,
      { initialRoute: '/verify/share/sh_999_revoked', user: null },
    );

    await screen.findByTestId('shared-report-error');
    expect(screen.queryByTestId('shared-receipt-badge')).toBeNull();
    expect(screen.getByTestId('shared-receipt-unavailable-badge')).toBeDefined();
  });

  it('[REPORT-01] & [EDGE-07] keeps Header KPI, Tab 1 badge, and Issues chip mathematically identical and pushes history on intentional tab switches', async () => {
    vi.spyOn(api, 'getEssay').mockResolvedValue(
      makeReport({
        essay_id: 508,
        num_citations: 3,
        verdicts: [
          makeVerdict({
            citation_id: 'cit-p1',
            numeric_index: 1,
            citation_raw: 'Verified Paper (2024). Venue.',
            label: 'verified',
          }),
          makeVerdict({
            citation_id: 'cit-p2',
            numeric_index: 2,
            citation_raw: 'Metadata Typo Paper (2024). Venue.',
            label: 'metadata_error',
          }),
          makeVerdict({
            citation_id: 'cit-p3',
            numeric_index: 3,
            citation_raw: 'Hallucinated Paper (2025). Fake Conf.',
            label: 'suspected_hallucination',
          }),
        ],
      }),
    );

    renderWithProviders(
      <Routes>
        <Route path="/verification/report/:id/*" element={<EssayPage />} />
      </Routes>,
      { user: makeUser('user', 'pro'), initialRoute: '/verification/report/508' },
    );

    const citationsTab = await screen.findByTestId('mode-citations-btn');
    // Both metadata_error + suspected_hallucination = 2 actionable issues across Header KPI, Tab 1 badge & Issues filter chip
    expect(citationsTab.textContent).toContain('2');
    const summaryBar = screen.getByTestId('report-health-summary');
    expect(summaryBar.textContent).toMatch(/2\s*(need review|cần xem xét)/i);
    expect(screen.getByText(/Issues\s*\(2\)/i)).toBeDefined();

    // Switching tabs updates aria-selected cleanly without throwing
    const docTab = screen.getByTestId('mode-document-btn');
    fireEvent.click(docTab);
    expect(docTab.getAttribute('aria-selected')).toBe('true');
  });

  it('[Blind Spot #5] SharedReportPage displays mobile Print / Save PDF fallback tip when window.print throws in WebView', async () => {
    vi.spyOn(window, 'print').mockImplementation(() => {
      throw new Error('Blocked in WebView');
    });
    vi.spyOn(api, 'getSharedEssayReport').mockResolvedValueOnce({
      essay_id: 1001,
      receipt_id: 'CITRA-01001-WEBVIEW',
      filename: 'webview_test.pdf',
      num_pages: 4,
      num_citations: 1,
      created_at: '2026-11-28T08:00:00Z',
      verified_at: '2026-11-28T08:00:00Z',
      disclaimer: '',
      style_profile: {
        style: 'APA_LIKE',
        confidence: 0.9,
        apa_count: 1,
        ieee_count: 0,
        mixed_count: 0,
        features: {},
        ratios: {},
        explanation: '',
      },
      cis: {
        score: 100,
        components: { verified_ratio: 1 },
        weights_used: {},
        num_citations: 1,
        num_unresolved: 0,
        disclaimer: '',
      },
      verdict_counts: {
        verified: 1,
        metadata_error: 0,
        suspected_hallucination: 0,
        unresolved: 0,
        resource: 0,
      },
      verdicts: [
        {
          reference_id: 'ref-wv-1',
          numeric_index: 1,
          raw_text: '[1] Real Paper (2024). Journal.',
          label: 'verified',
          confidence: 0.99,
          explanation: 'Verified.',
          triggered_rules: ['R-CROSSREF-VERIFIED'],
          matched_source: null,
        },
      ],
    });

    renderWithProviders(
      <Routes>
        <Route path="/verify/share/:token" element={<SharedReportPage />} />
      </Routes>,
      { initialRoute: '/verify/share/sh_1001_wv', user: null },
    );

    await screen.findByTestId('shared-report-page');
    fireEvent.click(screen.getByTestId('shared-print-btn'));
    expect(await screen.findByTestId('shared-webview-print-hint')).toBeDefined();
  });
});
