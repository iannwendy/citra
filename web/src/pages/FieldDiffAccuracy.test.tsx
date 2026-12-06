import { describe, it, expect, vi, beforeEach } from 'vitest';
import { Routes, Route } from 'react-router-dom';
import { api } from '@/api/client';
import i18n from '@/i18n';
import { renderWithProviders, makeUser, screen, waitFor } from '@/test-utils';
import { makeReport, makeVerdict } from '@/test-fixtures';
import { EssayPage } from './EssayPage';

function getDiffRowStatusText(container: HTMLElement, fieldLabel: string): string {
  const rows = Array.from(container.querySelectorAll('table tbody tr'));
  const targetRow = rows.find((tr) => {
    const firstSpan = tr.querySelector('td > span');
    return (firstSpan?.textContent ?? '').replace(/\s+/g, ' ').trim() === fieldLabel;
  });
  expect(targetRow, `Expected row "${fieldLabel}" in diff table`).toBeTruthy();
  const cells = targetRow!.querySelectorAll('td');
  return (cells[cells.length - 1]?.textContent ?? '').replace(/\s+/g, ' ').trim();
}

describe('EssayPage Metadata Diff Table Accuracy (Regression for essay_02_mixed.pdf)', () => {
  beforeEach(async () => {
    vi.restoreAllMocks();
    await i18n.changeLanguage('en');
  });

  it('never reports 100% Match or Checked when Venue, DOI, and DOI-URL conflict on an unresolved candidate (even with stale matched_fields)', async () => {
    const rawText =
      'Smith, J. Q., & Doe, R. K. (2024). A novel framework for hallucination detection in large language models. Journal of Imaginary AI Research, 99(12), 1-25. https://doi.org/10.9999/jiar.2024.9999';
    const report = makeReport({
      essay_id: 902,
      references: [
        {
          id: 4,
          reference_id: 'ref-4',
          raw_text: rawText,
          citation_type: 'reference_list',
          style: 'apa',
          authors: ['Smith, J. Q.', 'Doe, R. K.'],
          year: '2024',
          title: 'A novel framework for hallucination detection in large language models',
          venue: 'Journal of Imaginary AI Research',
          doi: '10.9999/jiar.2024.9999',
          url: null,
          page_num: 2,
          cited_on_pages: [1],
          confidence: 1.0,
        },
      ],
      verdicts: [
        makeVerdict({
          citation_id: 'cit-mixed-4',
          citation_raw: rawText,
          label: 'unresolved',
          confidence: 0.25,
          triggered_rules: ['R-ABSTENTION-BORDER', 'R-DOI-CONFLICT'],
          mismatched_fields: [],
          matched_sources: [
            {
              source: 'openalex',
              title: 'Fine-grained Hallucination Detection and Editing for Language Models',
              authors: [
                'Abhika Mishra',
                'Akari Asai',
                'Vidhisha Balachandran',
                'Yizhong Wang',
                'Graham Neubig',
                'Yulia Tsvetkov',
                'Hannaneh Hajishirzi',
              ],
              year: '2024',
              venue: 'arXiv (Cornell University)',
              doi: '10.48550/arxiv.2401.06855',
              url: 'https://openalex.org/W4391013695',
              confidence: 0.84,
              // Even if cached DB rows had stale existence-based matched_fields:
              matched_fields: ['doi', 'title', 'authors', 'year', 'venue'],
              checked_at: '2026-11-15T00:00:00Z',
            },
          ],
          features: {
            title_sim_fuzzy: 0.783,
            title_sim_semantic: 0.839,
            author_jaccard: 0.0,
            year_distance: 0,
            doi_exact_match: false,
            source_consensus: 1,
            venue_sim: 0.0,
          },
        }),
      ],
    });
    vi.spyOn(api, 'getEssay').mockResolvedValue(report);

    const { container } = renderWithProviders(
      <Routes>
        <Route path="/verification/report/:id" element={<EssayPage />} />
      </Routes>,
      {
        user: makeUser('teacher', 'pro'),
        initialRoute: '/verification/report/902',
      },
    );

    await waitFor(() =>
      expect(
        screen.getAllByText(/Journal of Imaginary AI Research/).length,
      ).toBeGreaterThan(0),
    );

    expect(getDiffRowStatusText(container, 'Title')).toContain('84% Match');
    expect(getDiffRowStatusText(container, 'Title')).not.toContain('Sim');
    expect(getDiffRowStatusText(container, 'Authors')).toContain('Mismatch');
    expect(getDiffRowStatusText(container, 'Year')).toContain('100% Match');

    const venueStatus = getDiffRowStatusText(container, 'Venue');
    expect(venueStatus).not.toContain('100% Match');
    expect(venueStatus).toContain('Mismatch');

    const doiStatus = getDiffRowStatusText(container, 'DOI');
    expect(doiStatus).not.toContain('100% Match');
    expect(doiStatus).not.toContain('Missing');
    expect(doiStatus).toContain('Mismatch');

    const urlStatus = getDiffRowStatusText(container, 'URL / Link');
    expect(urlStatus).not.toContain('Checked');
    expect(urlStatus).not.toContain('Verified Link');
    expect(urlStatus).toMatch(/Broken Link|Mismatch/);
  });

  it('marks synthesized DOI URL as Broken Link / Diff (not Checked) on suspected_hallucination', async () => {
    const rawText =
      'Smith, J. Q., & Doe, R. K. (2024). A novel framework for hallucination detection in large language models. Journal of Imaginary AI Research, 99(12), 1-25. https://doi.org/10.9999/jiar.2024.9999';
    const report = makeReport({
      essay_id: 903,
      references: [
        {
          id: 5,
          reference_id: 'ref-fab',
          raw_text: rawText,
          citation_type: 'reference_list',
          style: 'apa',
          authors: ['Smith, J. Q.', 'Doe, R. K.'],
          year: '2024',
          title: 'A novel framework for hallucination detection in large language models',
          venue: 'Journal of Imaginary AI Research',
          doi: '10.9999/jiar.2024.9999',
          url: null,
          page_num: 2,
          cited_on_pages: [1],
          confidence: 1.0,
        },
      ],
      verdicts: [
        makeVerdict({
          citation_id: 'cit-fab-1',
          citation_raw: rawText,
          label: 'suspected_hallucination',
          confidence: 0.9,
          triggered_rules: ['R-FABRICATED-DOI'],
          mismatched_fields: ['doi'],
          matched_sources: [],
          features: {
            title_sim_fuzzy: 0.0,
            title_sim_semantic: 0.0,
            author_jaccard: 0.0,
            year_distance: 999,
            doi_exact_match: false,
            source_consensus: 0,
            venue_sim: 0.0,
          },
        }),
      ],
    });
    vi.spyOn(api, 'getEssay').mockResolvedValue(report);

    const { container } = renderWithProviders(
      <Routes>
        <Route path="/verification/report/:id" element={<EssayPage />} />
      </Routes>,
      {
        user: makeUser('teacher', 'pro'),
        initialRoute: '/verification/report/903',
      },
    );

    await waitFor(() =>
      expect(
        screen.getAllByText(/Journal of Imaginary AI Research/).length,
      ).toBeGreaterThan(0),
    );

    const urlStatus = getDiffRowStatusText(container, 'URL / Link');
    expect(urlStatus).not.toContain('Checked');
    expect(urlStatus).toMatch(/Broken Link|Mismatch/);
  });

  it('displays Preprint (not 100% Match) when a verified paper cites conference venue against retrieved arXiv record', async () => {
    const rawText =
      'Vaswani, A., et al. (2017). Attention is all you need. Advances in Neural Information Processing Systems, 30.';
    const report = makeReport({
      essay_id: 904,
      references: [
        {
          id: 1,
          reference_id: 'ref-vaswani',
          raw_text: rawText,
          citation_type: 'reference_list',
          style: 'apa',
          authors: ['Vaswani, A.'],
          year: '2017',
          title: 'Attention is all you need',
          venue: 'Advances in Neural Information Processing Systems',
          doi: null,
          url: null,
          page_num: 2,
          cited_on_pages: [1],
          confidence: 1.0,
        },
      ],
      verdicts: [
        makeVerdict({
          citation_id: 'cit-vaswani',
          citation_raw: rawText,
          label: 'verified',
          confidence: 0.92,
          triggered_rules: ['R-CONSENSUS-FULL'],
          mismatched_fields: [],
          matched_sources: [
            {
              source: 'openalex',
              title: 'Attention Is All You Need',
              authors: ['Ashish Vaswani', 'Noam Shazeer'],
              year: '2017',
              venue: 'arXiv (Cornell University)',
              doi: '10.48550/arxiv.1706.03762',
              url: 'https://openalex.org/W2626778328',
              confidence: 0.95,
              matched_fields: ['title', 'authors', 'year'],
              checked_at: '2026-11-15T00:00:00Z',
            },
          ],
          features: {
            title_sim_fuzzy: 1.0,
            title_sim_semantic: 1.0,
            author_jaccard: 1.0,
            year_distance: 0,
            doi_exact_match: false,
            source_consensus: 2,
            venue_sim: 0.0,
          },
        }),
      ],
    });
    vi.spyOn(api, 'getEssay').mockResolvedValue(report);

    const { container } = renderWithProviders(
      <Routes>
        <Route path="/verification/report/:id" element={<EssayPage />} />
      </Routes>,
      {
        user: makeUser('teacher', 'pro'),
        initialRoute: '/verification/report/904',
      },
    );

    await waitFor(() =>
      expect(
        screen.getAllByText(/Advances in Neural Information Processing Systems/).length,
      ).toBeGreaterThan(0),
    );

    const venueStatus = getDiffRowStatusText(container, 'Venue');
    expect(venueStatus).not.toContain('100% Match');
    expect(venueStatus).not.toContain('Diff');
    expect(venueStatus).not.toContain('Mismatch');
    expect(venueStatus).toContain('Preprint');
  });

  it('EvidenceGraph marks suspected_hallucination partial-overlap candidates as warning (never green success)', async () => {
    const { buildEvidenceGraph } = await import(
      '@/components/CitationGraph/EvidenceGraph'
    );
    const hallucVerdict = makeVerdict({
      citation_id: 'cit-halluc-graph',
      citation_raw:
        'Smith, J. Q., & Doe, R. K. (2024). A novel framework for hallucination detection. https://doi.org/10.9999/jiar.2024.9999',
      label: 'suspected_hallucination',
      confidence: 0.92,
      triggered_rules: ['R-NONEXISTENT-DOI', 'R-DOI-CONFLICT'],
      mismatched_fields: ['doi', 'title', 'author'],
      matched_sources: [
        {
          source: 'openalex',
          title: 'Fine-grained Hallucination Detection and Editing for Language Models',
          year: '2024',
          matched_fields: ['year'],
          checked_at: '2026-11-15T00:00:00Z',
        },
      ],
    });
    const { graph } = buildEvidenceGraph(hallucVerdict, 'en');
    const sourcesNode = graph.children!.find((c) => c.id === 'sources')!;
    expect(sourcesNode.status).not.toBe('success');
    expect(sourcesNode.status).toBe('warning');
    const oaNode = sourcesNode.children!.find((c) => c.id.startsWith('openalex'))!;
    expect(oaNode.status).toBe('warning');
  });

  it('displays resolved canonical paper on R-CHIMERIC-DOI-MISMATCH and avoids double parentheses in VI alignment summary', async () => {
    await i18n.changeLanguage('vi');
    const rawText =
      'Harrison, T., & Nguyen, L. K. (2025). Quantum-symbolic graph transformers. IEEE Transactions on Neural Pedagogy. https://doi.org/10.1038/s41586-021-03819-2';
    const report = makeReport({
      essay_id: 905,
      references: [
        {
          id: 9,
          reference_id: 'ref-chimeric',
          raw_text: rawText,
          citation_type: 'reference_list',
          style: 'apa',
          authors: ['Harrison, T.', 'Nguyen, L. K.'],
          year: '2025',
          title: 'Quantum-symbolic graph transformers',
          venue: 'IEEE Transactions on Neural Pedagogy',
          doi: '10.1038/s41586-021-03819-2',
          url: null,
          page_num: 9,
          cited_on_pages: [9],
          confidence: 0.95,
        },
      ],
      verdicts: [
        makeVerdict({
          citation_id: 'ref-chimeric',
          citation_raw: rawText,
          label: 'suspected_hallucination',
          confidence: 0.97,
          triggered_rules: ['R-CHIMERIC-DOI-MISMATCH'],
          mismatched_fields: ['title', 'authors', 'year', 'venue'],
          matched_sources: [
            {
              source: 'crossref',
              title: 'Highly accurate protein structure prediction with AlphaFold',
              authors: ['John Jumper', 'Demis Hassabis'],
              year: '2021',
              venue: 'Nature',
              doi: '10.1038/s41586-021-03819-2',
              matched_fields: ['doi'],
              checked_at: '2026-11-25T10:00:00Z',
            },
          ],
          features: {
            title_sim_fuzzy: 0.14,
            title_sim_semantic: 0.11,
            author_jaccard: 0.0,
            year_distance: 4,
            doi_exact_match: true,
            source_consensus: 1,
            venue_sim: 0.0,
            content_alignment_score: 0.88,
            content_alignment_confidence: 'high',
          },
        }),
      ],
    });
    vi.spyOn(api, 'getEssay').mockResolvedValue(report);

    const { container } = renderWithProviders(
      <Routes>
        <Route path="/verification/report/:id" element={<EssayPage />} />
      </Routes>,
      {
        user: makeUser('teacher', 'pro'),
        initialRoute: '/verification/report/905',
      },
    );

    await waitFor(() =>
      expect(
        screen.getAllByText(/Highly accurate protein structure prediction with AlphaFold/).length,
      ).toBeGreaterThan(0),
    );
    expect(container.textContent).toContain(
      'Mã DOI bạn ghi đang trỏ tới một công trình khác',
    );
    expect(container.textContent).not.toContain('(cao))');
    expect(container.textContent).not.toContain('ngữ cảnh Neural');
    expect(container.textContent).not.toContain('mức độ liên quan ngữ cảnh: 88%');
  });

  it('renders 100% Match, Verified Link, and subtle PDF line-break normalization note with raw → canonical tooltip (EN & VI, plus graceful missing raw_extracted_doi)', async () => {
    const rawText =
      '[47] R. A. Jacobs, "Methodological Issues in Studying the Brain," in The Handbook of Brain Theory and Neural Networks, 2003, doi: 10.7551/mit-press/1113.003.0008.';
    const makeRepairedReport = (opts?: {
      essayId?: number;
      sourceUrl?: string | null;
      rawExtractedDoi?: string | null;
    }) =>
      makeReport({
        essay_id: opts?.essayId ?? 906,
        references: [
          {
            id: 47,
            reference_id: 'ref-47',
            raw_text: rawText,
            citation_type: 'reference_list',
            style: 'ieee',
            authors: ['R. A. Jacobs'],
            year: '2003',
            title: 'Methodological Issues in Studying the Brain',
            venue: 'The Handbook of Brain Theory and Neural Networks',
            doi: '10.7551/mitpress/1113.003.0008',
            url: null,
            page_num: 12,
            cited_on_pages: [4],
            confidence: 0.99,
          },
        ],
        verdicts: [
          makeVerdict({
            citation_id: 'cit-47',
            citation_raw: rawText,
            cited_doi: '10.7551/mitpress/1113.003.0008',
            label: 'verified',
            confidence: 0.98,
            triggered_rules: ['R-DOI-TITLE-AUTHOR', 'R-CONSENSUS-FULL'],
            mismatched_fields: [],
            matched_sources: [
              {
                source: 'crossref',
                title: 'Methodological Issues in Studying the Brain',
                authors: ['Robert A. Jacobs'],
                year: '2003',
                venue: 'The Handbook of Brain Theory and Neural Networks',
                doi: '10.7551/mitpress/1113.003.0008',
                url: opts?.sourceUrl === undefined ? 'https://openalex.org/W2145678901' : opts.sourceUrl,
                confidence: 0.99,
                matched_fields: ['doi', 'title', 'authors', 'year', 'venue'],
                checked_at: '2026-12-06T00:00:00Z',
              },
            ],
            features: {
              title_sim_fuzzy: 1.0,
              title_sim_semantic: 1.0,
              author_jaccard: 1.0,
              year_distance: 0,
              doi_exact_match: true,
              doi_linebreak_repaired: true,
              raw_extracted_doi:
                opts && 'rawExtractedDoi' in opts
                  ? opts.rawExtractedDoi
                  : '10.7551/mit-press/1113.003.0008',
              source_consensus: 2,
              venue_sim: 1.0,
            },
          }),
        ],
      });

    // 1. EN with non-redundant OpenAlex URL -> DOI 100% Match, URL Verified Link (repaired href), subtle note + tooltip
    vi.spyOn(api, 'getEssay').mockResolvedValueOnce(makeRepairedReport());
    const { container, unmount } = renderWithProviders(
      <Routes>
        <Route path="/verification/report/:id" element={<EssayPage />} />
      </Routes>,
      {
        user: makeUser('teacher', 'pro'),
        initialRoute: '/verification/report/906',
      },
    );

    await waitFor(() =>
      expect(screen.getAllByText(/10\.7551\/mitpress\/1113\.003\.0008/).length).toBeGreaterThan(0),
    );

    expect(getDiffRowStatusText(container, 'DOI')).toContain('100% Match');
    expect(getDiffRowStatusText(container, 'URL / Link')).toContain('Verified Link');
    expect(container.textContent).not.toContain('https://doi.org/10.7551/mit-press/1113.003.0008');

    const noteEn = screen.getByTestId('doi-linebreak-normalized-note');
    expect(noteEn.textContent).toBe('PDF line-break hyphen normalized');
    expect(noteEn.getAttribute('title')).toBe(
      '10.7551/mit-press/1113.003.0008 → 10.7551/mitpress/1113.003.0008',
    );
    unmount();

    // 2. Redundant DOI URL on verified record -> URL row cleanly hidden while DOI stays 100% Match
    vi.spyOn(api, 'getEssay').mockResolvedValueOnce(
      makeRepairedReport({ essayId: 9061, sourceUrl: null }),
    );
    const { container: hiddenUrlContainer, unmount: unmountHidden } = renderWithProviders(
      <Routes>
        <Route path="/verification/report/:id" element={<EssayPage />} />
      </Routes>,
      {
        user: makeUser('teacher', 'pro'),
        initialRoute: '/verification/report/9061',
      },
    );

    await waitFor(() =>
      expect(screen.getAllByText(/10\.7551\/mitpress\/1113\.003\.0008/).length).toBeGreaterThan(0),
    );
    expect(getDiffRowStatusText(hiddenUrlContainer, 'DOI')).toContain('100% Match');
    const diffRows = Array.from(hiddenUrlContainer.querySelectorAll('table tbody tr'));
    expect(diffRows.some((r) => r.textContent?.includes('URL / Link'))).toBe(false);
    unmountHidden();

    // 3. VI localization + missing raw_extracted_doi -> localized note without "undefined →" title
    await i18n.changeLanguage('vi');
    vi.spyOn(api, 'getEssay').mockResolvedValueOnce(
      makeRepairedReport({ essayId: 9062, rawExtractedDoi: null }),
    );
    renderWithProviders(
      <Routes>
        <Route path="/verification/report/:id" element={<EssayPage />} />
      </Routes>,
      {
        user: makeUser('teacher', 'pro'),
        initialRoute: '/verification/report/9062',
      },
    );

    await waitFor(() =>
      expect(screen.getByTestId('doi-linebreak-normalized-note')).toBeTruthy(),
    );
    const noteVi = screen.getByTestId('doi-linebreak-normalized-note');
    expect(noteVi.textContent).toBe('Đã chuẩn hóa dấu gạch nối xuống dòng PDF');
    expect(noteVi.getAttribute('title')).toBeNull();
  });

  it('uses verdict.cited_doi fallback when matchedRef is missing (preventing stale parsedFallback.doi) while preserving matchedRef.doi precedence', async () => {
    const rawText =
      '[47] R. A. Jacobs, "Methodological Issues in Studying the Brain," in The Handbook of Brain Theory and Neural Networks, 2003, doi: 10.7551/mit-press/1113.003.0008.';

    // 1. Missing matchedRef (references: []) -> verdict.cited_doi wins over parsedFallback.doi
    vi.spyOn(api, 'getEssay').mockResolvedValueOnce(
      makeReport({
        essay_id: 907,
        references: [],
        verdicts: [
          makeVerdict({
            citation_id: 'cit-no-ref',
            citation_raw: rawText,
            cited_doi: '10.7551/mitpress/1113.003.0008',
            label: 'verified',
            confidence: 0.97,
            triggered_rules: ['R-DOI-TITLE-AUTHOR'],
            mismatched_fields: [],
            matched_sources: [
              {
                source: 'crossref',
                title: 'Methodological Issues in Studying the Brain',
                authors: ['Robert A. Jacobs'],
                year: '2003',
                venue: 'The Handbook of Brain Theory and Neural Networks',
                doi: '10.7551/mitpress/1113.003.0008',
                url: 'https://openalex.org/W2145678901',
                confidence: 0.99,
                matched_fields: ['doi', 'title', 'authors', 'year', 'venue'],
                checked_at: '2026-12-06T00:00:00Z',
              },
            ],
            features: {
              title_sim_fuzzy: 1.0,
              author_jaccard: 1.0,
              year_distance: 0,
              doi_exact_match: true,
              doi_linebreak_repaired: true,
              raw_extracted_doi: '10.7551/mit-press/1113.003.0008',
              source_consensus: 2,
              venue_sim: 1.0,
            },
          }),
        ],
      }),
    );

    const { container, unmount } = renderWithProviders(
      <Routes>
        <Route path="/verification/report/:id" element={<EssayPage />} />
      </Routes>,
      {
        user: makeUser('teacher', 'pro'),
        initialRoute: '/verification/report/907',
      },
    );

    await waitFor(() =>
      expect(screen.getAllByText(/10\.7551\/mitpress\/1113\.003\.0008/).length).toBeGreaterThan(0),
    );
    expect(getDiffRowStatusText(container, 'DOI')).toContain('100% Match');
    expect(getDiffRowStatusText(container, 'URL / Link')).toContain('Verified Link');
    expect(container.textContent).not.toContain('https://doi.org/10.7551/mit-press/1113.003.0008');
    unmount();

    // 2. Present matchedRef.doi still takes precedence over verdict.cited_doi
    vi.spyOn(api, 'getEssay').mockResolvedValueOnce(
      makeReport({
        essay_id: 9071,
        references: [
          {
            id: 48,
            reference_id: 'ref-precedence',
            raw_text: rawText,
            citation_type: 'reference_list',
            style: 'ieee',
            authors: ['R. A. Jacobs'],
            year: '2003',
            title: 'Methodological Issues in Studying the Brain',
            venue: 'The Handbook of Brain Theory and Neural Networks',
            doi: '10.7551/mit-press/1113.003.0008',
            url: null,
            page_num: 12,
            cited_on_pages: [4],
            confidence: 0.99,
          },
        ],
        verdicts: [
          makeVerdict({
            citation_id: 'cit-precedence',
            citation_raw: rawText,
            cited_doi: '10.7551/mitpress/1113.003.0008',
            label: 'metadata_error',
            confidence: 0.85,
            triggered_rules: ['R-DOI-CONFLICT'],
            mismatched_fields: ['doi'],
            matched_sources: [
              {
                source: 'crossref',
                title: 'Methodological Issues in Studying the Brain',
                authors: ['Robert A. Jacobs'],
                year: '2003',
                venue: 'The Handbook of Brain Theory and Neural Networks',
                doi: '10.7551/mitpress/1113.003.0008',
                confidence: 0.99,
                matched_fields: ['title', 'authors', 'year', 'venue'],
                checked_at: '2026-12-06T00:00:00Z',
              },
            ],
            features: {
              title_sim_fuzzy: 1.0,
              author_jaccard: 1.0,
              year_distance: 0,
              doi_exact_match: false,
              doi_linebreak_repaired: false,
              source_consensus: 1,
              venue_sim: 1.0,
            },
          }),
        ],
      }),
    );

    const { container: precContainer } = renderWithProviders(
      <Routes>
        <Route path="/verification/report/:id" element={<EssayPage />} />
      </Routes>,
      {
        user: makeUser('teacher', 'pro'),
        initialRoute: '/verification/report/9071',
      },
    );

    await waitFor(() =>
      expect(screen.getAllByText(/Methodological Issues in Studying the Brain/).length).toBeGreaterThan(0),
    );
    expect(getDiffRowStatusText(precContainer, 'DOI')).toContain('Mismatch');
  });

  it('still flags genuine inline ASCII hyphen DOI mismatch as Mismatch and Broken Link without normalization note', async () => {
    const rawText =
      '[47] R. A. Jacobs, "Methodological Issues in Studying the Brain," in The Handbook of Brain Theory and Neural Networks, 2003, doi: 10.7551/mit-press/1113.003.0008.';
    vi.spyOn(api, 'getEssay').mockResolvedValueOnce(
      makeReport({
        essay_id: 908,
        references: [
          {
            id: 49,
            reference_id: 'ref-inline-typo',
            raw_text: rawText,
            citation_type: 'reference_list',
            style: 'ieee',
            authors: ['R. A. Jacobs'],
            year: '2003',
            title: 'Methodological Issues in Studying the Brain',
            venue: 'The Handbook of Brain Theory and Neural Networks',
            doi: '10.7551/mit-press/1113.003.0008',
            url: null,
            page_num: 12,
            cited_on_pages: [4],
            confidence: 0.99,
          },
        ],
        verdicts: [
          makeVerdict({
            citation_id: 'cit-inline-typo',
            citation_raw: rawText,
            cited_doi: '10.7551/mit-press/1113.003.0008',
            label: 'metadata_error',
            confidence: 0.85,
            triggered_rules: ['R-DOI-CONFLICT'],
            mismatched_fields: ['doi'],
            matched_sources: [
              {
                source: 'crossref',
                title: 'Methodological Issues in Studying the Brain',
                authors: ['Robert A. Jacobs'],
                year: '2003',
                venue: 'The Handbook of Brain Theory and Neural Networks',
                doi: '10.7551/mitpress/1113.003.0008',
                confidence: 0.99,
                matched_fields: ['title', 'authors', 'year', 'venue'],
                checked_at: '2026-12-06T00:00:00Z',
              },
            ],
            features: {
              title_sim_fuzzy: 1.0,
              author_jaccard: 1.0,
              year_distance: 0,
              doi_exact_match: false,
              doi_linebreak_repaired: false,
              source_consensus: 1,
              venue_sim: 1.0,
            },
          }),
        ],
      }),
    );

    const { container } = renderWithProviders(
      <Routes>
        <Route path="/verification/report/:id" element={<EssayPage />} />
      </Routes>,
      {
        user: makeUser('teacher', 'pro'),
        initialRoute: '/verification/report/908',
      },
    );

    await waitFor(() =>
      expect(screen.getAllByText(/Methodological Issues in Studying the Brain/).length).toBeGreaterThan(0),
    );

    expect(getDiffRowStatusText(container, 'DOI')).toContain('Mismatch');
    expect(getDiffRowStatusText(container, 'URL / Link')).toContain('Broken Link');
    expect(screen.queryByTestId('doi-linebreak-normalized-note')).toBeNull();
  });

  it('strips bare trailing ", doi:" from venue cleanly via stripUrlAccessBoilerplate', async () => {
    const rawText =
      '[47] R. A. Jacobs, "Methodological Issues," in The Handbook of Brain Theory and Neural Networks, 2003, doi: 10.7551/mitpress/1113.003.0008.';
    vi.spyOn(api, 'getEssay').mockResolvedValueOnce(
      makeReport({
        essay_id: 909,
        references: [
          {
            id: 50,
            reference_id: 'ref-venue-doi',
            raw_text: rawText,
            citation_type: 'reference_list',
            style: 'ieee',
            authors: ['R. A. Jacobs'],
            year: '2003',
            title: 'Methodological Issues',
            venue: 'The Handbook of Brain Theory and Neural Networks, doi:',
            doi: '10.7551/mitpress/1113.003.0008',
            url: null,
            page_num: 12,
            cited_on_pages: [4],
            confidence: 0.99,
          },
        ],
        verdicts: [
          makeVerdict({
            citation_id: 'cit-venue-doi',
            citation_raw: rawText,
            label: 'verified',
            confidence: 0.98,
            triggered_rules: ['R-DOI-TITLE-AUTHOR'],
            mismatched_fields: [],
            matched_sources: [
              {
                source: 'crossref',
                title: 'Methodological Issues',
                authors: ['Robert A. Jacobs'],
                year: '2003',
                venue: 'The Handbook of Brain Theory and Neural Networks',
                doi: '10.7551/mitpress/1113.003.0008',
                confidence: 0.99,
                matched_fields: ['doi', 'title', 'authors', 'year', 'venue'],
                checked_at: '2026-12-06T00:00:00Z',
              },
            ],
            features: {
              title_sim_fuzzy: 1.0,
              author_jaccard: 1.0,
              year_distance: 0,
              doi_exact_match: true,
              source_consensus: 2,
              venue_sim: 1.0,
            },
          }),
        ],
      }),
    );

    const { container } = renderWithProviders(
      <Routes>
        <Route path="/verification/report/:id" element={<EssayPage />} />
      </Routes>,
      {
        user: makeUser('teacher', 'pro'),
        initialRoute: '/verification/report/909',
      },
    );

    await waitFor(() =>
      expect(
        screen.getAllByText(/The Handbook of Brain Theory and Neural Networks/).length,
      ).toBeGreaterThan(0),
    );

    const rows = Array.from(container.querySelectorAll('table tbody tr'));
    const venueRow = rows.find(
      (tr) => (tr.querySelector('td > span')?.textContent ?? '').trim() === 'Venue',
    );
    expect(venueRow).toBeTruthy();
    const citedVenueCellText = (venueRow!.querySelectorAll('td')[1]?.textContent ?? '').trim();
    expect(citedVenueCellText).toContain('The Handbook of Brain Theory and Neural Networks');
    expect(citedVenueCellText).not.toMatch(/,\s*doi\s*:?/i);
    expect(getDiffRowStatusText(container, 'Venue')).toContain('100% Match');
  });

  it('normalizes Unicode dashes and soft-hyphens in DOI to match ASCII "-" DOI', async () => {
    const rawText =
      '[17] J. Doe, "Graph Algorithms," Springer Handbook, 2010, doi: 10.1007/978\u20100\u2011387\u201209823\u20134\u221245\u00ad\u200b.';
    vi.spyOn(api, 'getEssay').mockResolvedValueOnce(
      makeReport({
        essay_id: 910,
        references: [
          {
            id: 17,
            reference_id: 'ref-unicode-dash',
            raw_text: rawText,
            citation_type: 'reference_list',
            style: 'ieee',
            authors: ['J. Doe'],
            year: '2010',
            title: 'Graph Algorithms',
            venue: 'Springer Handbook',
            doi: '10.1007/978\u20100\u2011387\u201209823\u20134\u221245\u00ad\u200b',
            url: null,
            page_num: 10,
            cited_on_pages: [2],
            confidence: 0.99,
          },
        ],
        verdicts: [
          makeVerdict({
            citation_id: 'cit-unicode-dash',
            citation_raw: rawText,
            label: 'verified',
            confidence: 0.98,
            triggered_rules: ['R-DOI-TITLE-AUTHOR'],
            mismatched_fields: [],
            matched_sources: [
              {
                source: 'crossref',
                title: 'Graph Algorithms',
                authors: ['Jane Doe'],
                year: '2010',
                venue: 'Springer Handbook',
                doi: '10.1007/978-0-387-09823-4-45',
                confidence: 0.99,
                matched_fields: ['doi', 'title', 'authors', 'year', 'venue'],
                checked_at: '2026-12-06T00:00:00Z',
              },
            ],
            features: {
              title_sim_fuzzy: 1.0,
              author_jaccard: 1.0,
              year_distance: 0,
              doi_exact_match: false,
              source_consensus: 2,
              venue_sim: 1.0,
            },
          }),
        ],
      }),
    );

    const { container } = renderWithProviders(
      <Routes>
        <Route path="/verification/report/:id" element={<EssayPage />} />
      </Routes>,
      {
        user: makeUser('teacher', 'pro'),
        initialRoute: '/verification/report/910',
      },
    );

    await waitFor(() =>
      expect(screen.getAllByText(/Graph Algorithms/).length).toBeGreaterThan(0),
    );
    expect(getDiffRowStatusText(container, 'DOI')).toContain('100% Match');
  });
});
