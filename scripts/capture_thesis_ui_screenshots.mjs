#!/usr/bin/env node
/**
 * Deterministic Playwright screenshot generator for the bilingual CITRA thesis UI figures:
 *   - FinalReport_TDTU/picture/figures/05-verification-report.png
 *   - FinalReport_TDTU/picture/figures/07-logic-trace.png
 *   - FinalReport_TDTU_VN/picture/figures/05-verification-report.png
 *   - FinalReport_TDTU_VN/picture/figures/07-logic-trace.png
 *
 * Serves the built React SPA (`web/dist`) via `vite preview` and intercepts `/api/*`
 * with the exact seeded `SE_Capstone_Citation_Integrity_2026.pdf` fixture (CIS = 75.08;
 * 3 verified, 1 metadata_error, 1 suspected_hallucination, 1 resource, 0 unresolved;
 * 1 uncited verified entry [6] Chow 1970).
 */
import { spawn } from 'node:child_process';
import { createRequire } from 'node:module';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const REPO_ROOT = path.resolve(__dirname, '..');
const WEB_DIR = path.join(REPO_ROOT, 'web');

const require = createRequire(path.join(WEB_DIR, 'package.json'));
const { chromium } = require('playwright');

const PORT = 4179;
const BASE_URL = `http://127.0.0.1:${PORT}`;

const DEMO_TEACHER = {
  id: 2,
  email: 'instructor@tdtu.edu.vn',
  username: 'instructor',
  full_name: 'Dr. Nguyen Minh',
  role: 'teacher',
  plan: 'pro',
  is_active: true,
  email_verified: true,
  quota_limit: 500,
  quota_used: 12,
  created_at: '2026-09-01T08:00:00Z',
};

export const SEEDED_CAPSTONE_REPORT = {
  essay_id: 901,
  filename: 'SE_Capstone_Citation_Integrity_2026.pdf',
  status: 'completed',
  created_at: '2026-12-20T09:00:00Z',
  num_pages: 16,
  num_citations: 6,
  num_references: 6,
  detected_style: 'APA_LIKE',
  style_profile: {
    style: 'APA_LIKE',
    confidence: 0.94,
    apa_count: 5,
    ieee_count: 0,
    mixed_count: 0,
    features: { author_year_ratio: 1.0 },
    ratios: { apa: 1.0 },
    explanation: 'Detected APA-like author-year citation style.',
  },
  linking_summary: {
    matched: 5,
    missing_reference: 0,
    uncited_reference: 1,
    in_text_mismatch: 0,
    duplicate_reference: 0,
    ambiguous_mapping: 0,
    style_inconsistent: 0,
    unresolved: 0,
  },
  cis: {
    score: 75.08,
    components: {
      existence: 83.33,
      metadata: 80.0,
      alignment: 86.0,
      linking: 83.33,
      format: 94.0,
    },
    weights_used: {
      existence: 0.35,
      metadata: 0.25,
      alignment: 0.25,
      linking: 0.1,
      format: 0.05,
    },
    num_citations: 6,
    num_unresolved: 0,
    disclaimer:
      'CITRA assists human citation review — it does not conclude academic misconduct. Final judgment always rests with instructors and reviewers.',
  },
  disclaimer:
    'CITRA assists human citation review — it does not conclude academic misconduct. Final judgment always rests with instructors and reviewers.',
  extracted_citations: [
    {
      id: 'occ-1',
      raw_text: '(Vaswani et al., 2017)',
      context: 'Modern neural architectures rely on self-attention (Vaswani et al., 2017).',
      page_num: 6,
      reference_id: 'ref-0001',
    },
    {
      id: 'occ-2',
      raw_text: 'Harrison & Nguyen (2025)',
      context:
        'Recent studies claim that Harrison & Nguyen (2025) achieved 99.9% zero-shot rubric grading accuracy without external retrieval.',
      page_num: 9,
      reference_id: 'ref-0002',
    },
    {
      id: 'occ-3',
      raw_text: '(Devlin et al., 2021)',
      context:
        'Mô hình biểu diễn ngữ cảnh hai chiều giúp cải thiện đáng kể bài toán suy luận ngôn ngữ tự nhiên (Devlin et al., 2021).',
      page_num: 5,
      reference_id: 'ref-0003',
    },
    {
      id: 'occ-4',
      raw_text: '(Lopez, 2009)',
      context: 'Bibliographic TEI-XML parsing leverages GROBID (Lopez, 2009).',
      page_num: 6,
      reference_id: 'ref-0004',
    },
    {
      id: 'occ-5',
      raw_text: '(Crossref, 2024)',
      context: 'DOI provenance resolution queries the Crossref REST API (Crossref, 2024).',
      page_num: 11,
      reference_id: 'ref-0005',
    },
  ],
  references: [
    {
      id: 1,
      reference_id: 'ref-0001',
      raw_text:
        'Vaswani, A., Shazeer, N., Parmar, N., Uszkoreit, J., Jones, L., Gomez, A. N., Kaiser, L., & Polosukhin, I. (2017). Attention is all you need. Advances in Neural Information Processing Systems (NeurIPS), 30, 5998-6008.',
      citation_type: 'reference_list',
      style: 'apa',
      authors: ['Vaswani, A.', 'Shazeer, N.', 'Parmar, N.', 'Uszkoreit, J.'],
      year: '2017',
      title: 'Attention is all you need',
      venue: 'Advances in Neural Information Processing Systems (NeurIPS)',
      doi: null,
      url: 'https://arxiv.org/abs/1706.03762',
      page_num: 6,
      cited_on_pages: [6],
      confidence: 0.99,
    },
    {
      id: 2,
      reference_id: 'ref-0002',
      raw_text:
        'Harrison, T., & Nguyen, L. K. (2025). Quantum-symbolic graph transformers for zero-shot academic grading. IEEE Transactions on Neural Pedagogy. https://doi.org/10.1038/s41586-021-03819-2',
      citation_type: 'reference_list',
      style: 'apa',
      authors: ['Harrison, T.', 'Nguyen, L. K.'],
      year: '2025',
      title: 'Quantum-symbolic graph transformers for zero-shot academic grading',
      venue: 'IEEE Transactions on Neural Pedagogy',
      doi: '10.1038/s41586-021-03819-2',
      url: 'https://doi.org/10.1038/s41586-021-03819-2',
      page_num: 9,
      cited_on_pages: [9],
      confidence: 0.96,
    },
    {
      id: 3,
      reference_id: 'ref-0003',
      raw_text:
        'Devlin, J., Chang, M.-W., Lee, K., & Toutanova, K. (2021). BERT: Pre-training of deep bidirectional transformers for language understanding. Proceedings of NAACL-HLT, 4171-4186. https://doi.org/10.18653/v1/N19-1423',
      citation_type: 'reference_list',
      style: 'apa',
      authors: ['Devlin, J.', 'Chang, M.-W.', 'Lee, K.', 'Toutanova, K.'],
      year: '2021',
      title: 'BERT: Pre-training of deep bidirectional transformers for language understanding',
      venue: 'Proceedings of NAACL-HLT',
      doi: '10.18653/v1/N19-1423',
      url: 'https://doi.org/10.18653/v1/N19-1423',
      page_num: 5,
      cited_on_pages: [5],
      confidence: 0.98,
    },
    {
      id: 4,
      reference_id: 'ref-0004',
      raw_text:
        'Lopez, P. (2009). GROBID: Combining automatic bibliographic data recognition and term extraction for scholarship publications. ECDL 2009, LNCS 5714, 473-474.',
      citation_type: 'reference_list',
      style: 'apa',
      authors: ['Lopez, P.'],
      year: '2009',
      title:
        'GROBID: Combining automatic bibliographic data recognition and term extraction for scholarship publications',
      venue: 'ECDL 2009',
      doi: '10.1007/978-3-642-04346-8_62',
      url: 'https://doi.org/10.1007/978-3-642-04346-8_62',
      page_num: 6,
      cited_on_pages: [6],
      confidence: 0.99,
    },
    {
      id: 5,
      reference_id: 'ref-0005',
      raw_text:
        'Crossref (2024). Crossref Unified Resource API Documentation. https://api.crossref.org/swagger-ui/index.html',
      citation_type: 'reference_list',
      style: 'apa',
      authors: ['Crossref'],
      year: '2024',
      title: 'Crossref Unified Resource API Documentation',
      venue: 'Crossref',
      doi: null,
      url: 'https://api.crossref.org/swagger-ui/index.html',
      page_num: 11,
      cited_on_pages: [11],
      confidence: 0.95,
    },
    {
      id: 6,
      reference_id: 'ref-0006',
      raw_text:
        'Chow, C. K. (1970). On optimum recognition error and reject tradeoff. IEEE Transactions on Information Theory, 16(1), 41-46.',
      citation_type: 'reference_list',
      style: 'apa',
      authors: ['Chow, C. K.'],
      year: '1970',
      title: 'On optimum recognition error and reject tradeoff',
      venue: 'IEEE Transactions on Information Theory',
      doi: '10.1109/TIT.1970.1054406',
      url: 'https://doi.org/10.1109/TIT.1970.1054406',
      page_num: 16,
      cited_on_pages: [],
      confidence: 0.99,
    },
  ],
  verdicts: [
    {
      id: 101,
      citation_id: 'ref-0001',
      citation_raw:
        'Vaswani, A., Shazeer, N., Parmar, N., Uszkoreit, J., Jones, L., Gomez, A. N., Kaiser, L., & Polosukhin, I. (2017). Attention is all you need. Advances in Neural Information Processing Systems (NeurIPS), 30, 5998-6008.',
      context: 'Modern neural architectures rely on self-attention (Vaswani et al., 2017).',
      mapping_status: 'matched',
      mapping_confidence: 0.99,
      citation_links: [{ reference_id: 'ref-0001', status: 'matched', page_num: 6 }],
      label: 'verified',
      confidence: 0.98,
      reasoning: 'Verified against ACL Anthology / local SQLite FTS5 and OpenAlex.',
      triggered_rules: ['R-KNOWN-PAPER', 'R-EXACT-TITLE-MATCH'],
      mismatched_fields: [],
      matched_sources: [
        {
          source: 'openalex',
          title: 'Attention is all you need',
          authors: ['Ashish Vaswani', 'Noam Shazeer', 'Niki Parmar', 'Jakob Uszkoreit'],
          year: '2017',
          venue: 'Advances in Neural Information Processing Systems',
          url: 'https://arxiv.org/abs/1706.03762',
          confidence: 0.99,
          matched_fields: ['title', 'authors', 'year', 'venue'],
          checked_at: '2026-12-20T09:00:00Z',
        },
      ],
      features: {
        title_sim_fuzzy: 1.0,
        title_sim_semantic: 1.0,
        author_jaccard: 1.0,
        year_distance: 0,
        doi_exact_match: false,
        source_consensus: 3,
        venue_sim: 0.95,
        content_alignment_score: 0.89,
      },
      is_overridden: false,
    },
    {
      id: 102,
      citation_id: 'ref-0002',
      citation_raw:
        'Harrison, T., & Nguyen, L. K. (2025). Quantum-symbolic graph transformers for zero-shot academic grading. IEEE Transactions on Neural Pedagogy. https://doi.org/10.1038/s41586-021-03819-2',
      context:
        'Recent studies claim that Harrison & Nguyen (2025) achieved 99.9% zero-shot rubric grading accuracy without external retrieval.',
      mapping_status: 'matched',
      mapping_confidence: 0.96,
      citation_links: [{ reference_id: 'ref-0002', status: 'matched', page_num: 9 }],
      label: 'suspected_hallucination',
      confidence: 0.97,
      reasoning:
        'The cited DOI points to a different published work: "Highly accurate protein structure prediction with AlphaFold" (John Jumper, 2021). Please verify the DOI against your original source.',
      triggered_rules: ['R-CHIMERIC-DOI-MISMATCH'],
      mismatched_fields: ['title', 'authors', 'year', 'venue', 'doi'],
      cited_doi: '10.1038/s41586-021-03819-2',
      link_validation: {
        url: 'https://doi.org/10.1038/s41586-021-03819-2',
        status: 'alive',
        http_status: 200,
        final_url: 'https://www.nature.com/articles/s41586-021-03819-2',
      },
      matched_sources: [
        {
          source: 'crossref',
          title: 'Highly accurate protein structure prediction with AlphaFold',
          authors: ['John Jumper', 'Richard Evans', 'Alexander Pritzel', 'Demis Hassabis'],
          year: '2021',
          venue: 'Nature',
          doi: '10.1038/s41586-021-03819-2',
          url: 'https://doi.org/10.1038/s41586-021-03819-2',
          confidence: 0.97,
          matched_fields: ['doi'],
          checked_at: '2026-12-20T09:00:00Z',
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
        content_alignment_score: 0.12,
      },
      is_overridden: false,
    },
    {
      id: 103,
      citation_id: 'ref-0003',
      citation_raw:
        'Devlin, J., Chang, M.-W., Lee, K., & Toutanova, K. (2021). BERT: Pre-training of deep bidirectional transformers for language understanding. Proceedings of NAACL-HLT, 4171-4186. https://doi.org/10.18653/v1/N19-1423',
      context:
        'Mô hình biểu diễn ngữ cảnh hai chiều giúp cải thiện đáng kể bài toán suy luận ngôn ngữ tự nhiên (Devlin et al., 2021).',
      mapping_status: 'matched',
      mapping_confidence: 0.98,
      citation_links: [{ reference_id: 'ref-0003', status: 'matched', page_num: 5 }],
      label: 'metadata_error',
      confidence: 0.95,
      reasoning:
        'Verified paper via Crossref/ACL Anthology DOI 10.18653/v1/N19-1423, but publication year differs (cited 2021 vs published 2019).',
      triggered_rules: ['R-YEAR-MISMATCH', 'R-CROSS-LINGUAL-ALIGNMENT'],
      mismatched_fields: ['year'],
      cited_doi: '10.18653/v1/N19-1423',
      matched_sources: [
        {
          source: 'crossref',
          title: 'BERT: Pre-training of Deep Bidirectional Transformers for Language Understanding',
          authors: ['Jacob Devlin', 'Ming-Wei Chang', 'Kenton Lee', 'Kristina Toutanova'],
          year: '2019',
          venue: 'Proceedings of the 2019 Conference of the North American Chapter of the Association for Computational Linguistics (NAACL-HLT)',
          doi: '10.18653/v1/N19-1423',
          url: 'https://doi.org/10.18653/v1/N19-1423',
          confidence: 0.99,
          matched_fields: ['title', 'authors', 'venue', 'doi'],
          checked_at: '2026-12-20T09:00:00Z',
        },
      ],
      features: {
        title_sim_fuzzy: 1.0,
        title_sim_semantic: 1.0,
        author_jaccard: 1.0,
        year_distance: 2,
        doi_exact_match: true,
        source_consensus: 3,
        venue_sim: 0.94,
        content_alignment_score: 0.86,
        abstract_context_sim: 0.86,
        best_evidence_score: 0.86,
        citation_intent: 'background',
        stance_label: 'neutral',
        context_source: 'in_text_citation',
        cross_lingual_detected: true,
        cross_lingual_alignment: true,
        cross_lingual_bridged_concepts: [
          'biểu diễn ngữ cảnh hai chiều ↔ deep bidirectional representations',
          'suy luận ngôn ngữ tự nhiên ↔ natural language inference',
        ],
        best_cited_sentence:
          'Mô hình biểu diễn ngữ cảnh hai chiều giúp cải thiện đáng kể bài toán suy luận ngôn ngữ tự nhiên (Devlin et al., 2021).',
        best_evidence_sentence:
          'BERT is designed to pre-train deep bidirectional representations from unlabeled text by jointly conditioning on both left and right context in all layers.',
      },
      is_overridden: false,
    },
    {
      id: 104,
      citation_id: 'ref-0004',
      citation_raw:
        'Lopez, P. (2009). GROBID: Combining automatic bibliographic data recognition and term extraction for scholarship publications. ECDL 2009, LNCS 5714, 473-474.',
      context: 'Bibliographic TEI-XML parsing leverages GROBID (Lopez, 2009).',
      mapping_status: 'matched',
      mapping_confidence: 0.99,
      citation_links: [{ reference_id: 'ref-0004', status: 'matched', page_num: 6 }],
      label: 'verified',
      confidence: 0.98,
      reasoning: 'Exact Crossref & DBLP match.',
      triggered_rules: ['R-DOI-EXACT-MATCH'],
      mismatched_fields: [],
      matched_sources: [
        {
          source: 'crossref',
          title:
            'GROBID: Combining automatic bibliographic data recognition and term extraction for scholarship publications',
          authors: ['Patrice Lopez'],
          year: '2009',
          venue: 'ECDL 2009',
          doi: '10.1007/978-3-642-04346-8_62',
          confidence: 0.99,
          matched_fields: ['title', 'authors', 'year', 'doi'],
          checked_at: '2026-12-20T09:00:00Z',
        },
      ],
      features: {
        title_sim_fuzzy: 1.0,
        title_sim_semantic: 1.0,
        author_jaccard: 1.0,
        year_distance: 0,
        doi_exact_match: true,
        source_consensus: 2,
        venue_sim: 0.95,
      },
      is_overridden: false,
    },
    {
      id: 105,
      citation_id: 'ref-0005',
      citation_raw:
        'Crossref (2024). Crossref Unified Resource API Documentation. https://api.crossref.org/swagger-ui/index.html',
      context: 'DOI provenance resolution queries the Crossref REST API (Crossref, 2024).',
      mapping_status: 'matched',
      mapping_confidence: 0.95,
      citation_links: [{ reference_id: 'ref-0005', status: 'matched', page_num: 11 }],
      label: 'resource',
      confidence: 0.94,
      reasoning: 'Verified live technical documentation resource.',
      triggered_rules: ['R-WEB-RESOURCE-ALIVE'],
      mismatched_fields: [],
      link_validation: {
        url: 'https://api.crossref.org/swagger-ui/index.html',
        status: 'alive',
        http_status: 200,
        final_url: 'https://api.crossref.org/swagger-ui/index.html',
      },
      matched_sources: [],
      features: {
        title_sim_fuzzy: 0.0,
        title_sim_semantic: 0.0,
        author_jaccard: 0.0,
        year_distance: 0,
        doi_exact_match: false,
        source_consensus: 1,
        venue_sim: 0.0,
      },
      is_overridden: false,
    },
    {
      id: 106,
      citation_id: 'ref-0006',
      citation_raw:
        'Chow, C. K. (1970). On optimum recognition error and reject tradeoff. IEEE Transactions on Information Theory, 16(1), 41-46.',
      context: '',
      mapping_status: 'uncited_reference',
      mapping_confidence: 1.0,
      citation_links: [],
      label: 'verified',
      confidence: 0.98,
      reasoning: 'Verified via Crossref DOI, but not cited in body text.',
      triggered_rules: ['R-DOI-EXACT-MATCH'],
      mismatched_fields: [],
      matched_sources: [
        {
          source: 'crossref',
          title: 'On optimum recognition error and reject tradeoff',
          authors: ['C. K. Chow'],
          year: '1970',
          venue: 'IEEE Transactions on Information Theory',
          doi: '10.1109/TIT.1970.1054406',
          confidence: 0.99,
          matched_fields: ['title', 'authors', 'year', 'venue', 'doi'],
          checked_at: '2026-12-20T09:00:00Z',
        },
      ],
      features: {
        title_sim_fuzzy: 1.0,
        title_sim_semantic: 1.0,
        author_jaccard: 1.0,
        year_distance: 0,
        doi_exact_match: true,
        source_consensus: 2,
        venue_sim: 1.0,
      },
      is_overridden: false,
    },
  ],
};

async function waitForServer(url, timeoutMs = 15000) {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    try {
      const res = await fetch(url);
      if (res.ok) return;
    } catch {
      // retry
    }
    await new Promise((r) => setTimeout(r, 200));
  }
  throw new Error(`Preview server did not start within ${timeoutMs}ms`);
}

const ONLY_05 = process.argv.includes('--only-05');

async function attachMockApi(page) {
  await page.route('**/api/**', async (route) => {
    const url = route.request().url();
    const pathname = new URL(url).pathname;
    const json = (data, status = 200) =>
      route.fulfill({
        status,
        contentType: 'application/json',
        body: JSON.stringify(data),
      });

    if (pathname === '/api/auth/me') return json(DEMO_TEACHER);
    if (pathname === '/api/essays/901' || pathname === '/api/essays/901/report') {
      return json(SEEDED_CAPSTONE_REPORT);
    }
    if (pathname === '/api/essays/901/status') {
      return json({ essay_id: 901, status: 'completed', progress: 100 });
    }
    if (pathname === '/api/essays/901/share') {
      return json({ is_shared: false, share_url: null, expires_at: null });
    }
    if (pathname === '/api/essays/901/revisions') {
      return json({ revisions: [], diff: null });
    }
    if (pathname === '/api/health') {
      return json({ status: 'ok', version: '3.100.1' });
    }
    if (pathname.startsWith('/api/notifications')) {
      return json({ items: [], unread_count: 0 });
    }
    return json({});
  });
}

async function initAuthContext(browser, { width, height, deviceScaleFactor, lang }) {
  const context = await browser.newContext({
    viewport: { width, height },
    deviceScaleFactor,
    locale: lang === 'vi' ? 'vi-VN' : 'en-US',
  });

  await context.addInitScript(({ lng }) => {
    window.localStorage.setItem('token', 'demo-teacher-token');
    window.localStorage.setItem('language', lng);
    window.localStorage.setItem('i18nextLng', lng);
    window.localStorage.setItem('theme', 'light');
    window.localStorage.setItem('citra_tutorial_dismissed', '1');
    window.localStorage.setItem('citra_onboarding_seen', '1');
  }, { lng: lang });

  return context;
}

async function captureLocale(browser, lang, outDir) {
  // ---- Screenshot 05: Print-legible desktop workspace (viewport=1280 keeps native xl: 4-col table;
  // container framed tightly to 1140 CSS px @ 3x DPR => ~3480 px (~570 DPI on A4) with H/W <= 0.98 and >=5.5–6.5 pt printed text!) ----
  const ctx05 = await initAuthContext(browser, {
    width: 1280,
    height: 1500,
    deviceScaleFactor: 3,
    lang,
  });
  const page05 = await ctx05.newPage();
  await attachMockApi(page05);
  await page05.goto(`${BASE_URL}/verification/report/901`, { waitUntil: 'networkidle' });
  await page05.waitForSelector('[data-testid="report-cis-score-value"]', { timeout: 15000 });
  await page05.waitForTimeout(800);

  await page05.addStyleTag({
    content: `
      aside, footer, nav[aria-label*="sidebar" i], [data-testid="app-sidebar"], [data-testid="mobile-header"] { display: none !important; }
      header.sticky, [data-testid="top-navbar"] { display: none !important; }
      [data-testid*="tutorial"], [role="dialog"], .fixed { display: none !important; }
      body, html { overflow: visible !important; height: auto !important; min-height: 0 !important; background: #FAF9F5 !important; }
      main { margin-left: 0 !important; padding: 8px 8px 8px 8px !important; max-width: 100% !important; min-height: 0 !important; height: auto !important; }
      main > div { max-width: 1110px !important; width: 1110px !important; margin: 0 !important; padding: 0 !important; min-height: 0 !important; height: auto !important; }
      main > div > div { padding-left: 0 !important; padding-right: 0 !important; max-width: 100% !important; }
      main > div * { min-height: 0; }
      /* Keep document filename completely untruncated in top header */
      main > div h1,
      main > div header .truncate,
      main > div > div:first-child .truncate {
        max-width: none !important;
        overflow: visible !important;
        text-overflow: clip !important;
        white-space: nowrap !important;
      }
      /* Compact vertical rhythm on top bars and notice */
      main > div .space-y-4 > * + * { margin-top: 6px !important; }
      main > div .space-y-5 > * + * { margin-top: 6px !important; }
      main > div .space-y-6 > * + * { margin-top: 6px !important; }
      main > div > div > div:nth-child(1) { padding-top: 7px !important; padding-bottom: 7px !important; }
      main > div > div > div:nth-child(2) { padding-top: 7px !important; padding-bottom: 7px !important; }
      main > div > div > div:nth-child(3) { padding-top: 5px !important; padding-bottom: 5px !important; }
      /* Re-proportion 2-column split cleanly (324px left queue + 786px right comparison pane) */
      div:has(> [data-testid="citation-queue-pane"]) {
        display: grid !important;
        grid-template-columns: 324px minmax(0, 1fr) !important;
        align-items: stretch !important;
      }
      [data-testid="citation-queue-pane"] {
        grid-column: 1 / 2 !important;
        position: static !important;
        max-height: none !important;
        overflow: visible !important;
      }
      [data-testid="citation-queue-pane"] > div > div:first-child {
        padding: 7px 8px !important;
      }
      [data-testid="citation-queue-pane"] > div > div:first-child > div:first-child {
        gap: 5px !important;
      }
      [data-testid="citation-queue-pane"] > div > div:first-child > div:first-child svg {
        left: 7px !important;
      }
      [data-testid="citation-queue-search-input"] {
        font-size: 10.2px !important;
        padding-left: 22px !important;
        padding-right: 3px !important;
        padding-top: 4px !important;
        padding-bottom: 4px !important;
      }
      [data-testid="citation-queue-pane"] > div > div:first-child button {
        padding: 2.5px 6.5px !important;
        font-size: 11.5px !important;
      }
      [data-testid="citation-queue-pane"] > div > div:last-child {
        max-height: none !important;
        overflow: visible !important;
        padding: 6px 8px 8px 8px !important;
      }
      .citra-cq-citations-right {
        grid-column: 2 / 3 !important;
      }
      .citra-cq-citations-right > div {
        padding: 10px 14px !important;
        gap: 8px !important;
      }
      /* Compact left citation queue cards with legible >=5.5 pt printed text */
      [data-testid="citation-queue-pane"] button { padding-top: 4.5px !important; padding-bottom: 4.5px !important; }
      [data-testid="citation-queue-pane"] .space-y-2 > * + * { margin-top: 4px !important; }
      [data-testid="citation-queue-pane"] .space-y-3 > * + * { margin-top: 5px !important; }
      [data-testid="citation-queue-pane"] .space-y-4 > * + * { margin-top: 6px !important; }
      [data-testid="citation-queue-pane"] .text-xs { font-size: 13px !important; line-height: 1.24 !important; }
      [data-testid="citation-queue-pane"] .text-\\[11px\\], [data-testid="citation-queue-pane"] .text-\\[10\\.5px\\] { font-size: 12px !important; line-height: 1.20 !important; }
      /* Right pane typography: crisp >=5.5–6.5 pt printed text on A4 (15.5 cm) with ZERO horizontal clipping & unbroken DOI */
      .citra-cq-citations-right h2,
      .citra-cq-citations-right h3 { font-size: 16.5px !important; line-height: 1.22 !important; }
      .citra-cq-citations-right .text-sm { font-size: 14px !important; line-height: 1.30 !important; }
      .citra-cq-citations-right .p-4,
      .citra-cq-citations-right .sm\\:p-4,
      .citra-cq-citations-right .p-3\\.5 { padding: 8px 11px !important; }
      table { width: 100% !important; table-layout: fixed !important; }
      table thead tr { font-size: 13px !important; }
      table tbody { font-size: 14.5px !important; line-height: 1.26 !important; }
      table tbody tr:nth-child(5) td:nth-child(2),
      table tbody tr:nth-child(5) td:nth-child(3),
      table tbody tr:nth-child(6) td:nth-child(2),
      table tbody tr:nth-child(6) td:nth-child(3),
      table tbody .font-mono { font-size: 12.2px !important; line-height: 1.25 !important; }
      table tbody tr:nth-child(5) td:nth-child(2),
      table tbody tr:nth-child(5) td:nth-child(3) { white-space: nowrap !important; }
      table th, table td { padding: 5.5px 6px !important; overflow-wrap: break-word !important; word-break: normal !important; }
      table th:first-child { width: 74px !important; }
      table th:nth-child(2) { width: 218px !important; }
      table th:nth-child(3) { width: auto !important; }
      table th:last-child { width: 210px !important; min-width: 206px !important; }
      table td:last-child { white-space: nowrap !important; padding-left: 4px !important; padding-right: 6px !important; }
      table td:last-child span { font-size: 12.4px !important; padding-left: 5px !important; padding-right: 5px !important; white-space: nowrap !important; }
    `,
  });
  await page05.waitForTimeout(350);

  // Ensure Ref [2] Harrison & Nguyen is selected
  const ref2Btn = page05.locator('button').filter({ hasText: 'Harrison & Nguyen' }).first();
  if (await ref2Btn.isVisible()) {
    await ref2Btn.click();
    await page05.waitForTimeout(350);
  }

  // Measure tight content bounding box from actual visible workspace cards (zero dead margins!)
  const metrics05 = await page05.evaluate(() => {
    const root = document.querySelector('main > div');
    if (!root) return null;
    const queuePane = root.querySelector('[data-testid="citation-queue-pane"]');
    const detailPane = root.querySelector('.citra-cq-citations-right');
    const workspaceCard = queuePane?.parentElement?.parentElement || queuePane?.parentElement;
    const cisEl = root.querySelector('[data-testid="report-cis-score-value"]');
    const topCard = root.querySelector('h1')?.closest('.rounded-2xl, .rounded-xl') || root.firstElementChild;
    const wRect = workspaceCard ? workspaceCard.getBoundingClientRect() : root.getBoundingClientRect();
    const tRect = topCard ? topCard.getBoundingClientRect() : root.getBoundingClientRect();
    const leftX = Math.min(wRect.left, tRect.left);
    const rightX = Math.max(wRect.right, tRect.right);
    const topY = Math.min(wRect.top, tRect.top);
    const bottomY = Math.max(
      wRect.bottom,
      queuePane ? queuePane.getBoundingClientRect().bottom : 0,
      detailPane ? detailPane.getBoundingClientRect().bottom : 0,
    );
    const pad = 8;
    const clip = {
      x: Math.max(0, Math.floor(leftX - pad)),
      y: Math.max(0, Math.floor(topY - pad)),
      width: Math.ceil(rightX - leftX + pad * 2),
      height: Math.ceil(bottomY - topY + pad * 2),
    };
    const scalePtPerCssPx = 439.37 / clip.width; // 15.5 cm A4 \textwidth in pt
    const td = root.querySelector('table tbody td:nth-child(2)');
    const th = root.querySelector('table thead th');
    const pill = root.querySelector('table tbody td:last-child span');
    const tbl = root.querySelector('table');
    const tblWrap = tbl?.parentElement;
    const h1 = root.querySelector('h1');
    const doiRow = root.querySelector('table tbody tr:nth-child(5)');
    const doiC2 = doiRow?.querySelector('td:nth-child(2)');
    const doiC3 = doiRow?.querySelector('td:nth-child(3)');
    const searchInput = root.querySelector('[data-testid="citation-queue-search-input"]');
    let placeholderFits = null;
    if (searchInput) {
      const cs = getComputedStyle(searchInput);
      const canvas = document.createElement('canvas');
      const ctx = canvas.getContext('2d');
      ctx.font = `${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`;
      const textW = ctx.measureText(searchInput.placeholder || '').width;
      const availW = searchInput.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight);
      placeholderFits = { textW: Math.round(textW), availW: Math.round(availW), ok: textW <= availW };
    }
    return {
      clip,
      aspectHW: +(clip.height / clip.width).toFixed(3),
      twoColSplit:
        queuePane && detailPane
          ? Math.abs(queuePane.getBoundingClientRect().top - detailPane.getBoundingClientRect().top) < 8
          : false,
      filenameTruncated: h1 ? h1.scrollWidth > h1.clientWidth + 1 : null,
      placeholderFits,
      doiHeights: {
        c2: doiC2 ? Math.round(doiC2.getBoundingClientRect().height) : null,
        c3: doiC3 ? Math.round(doiC3.getBoundingClientRect().height) : null,
        c2Overflow: doiC2 ? Math.round(doiC2.scrollWidth - doiC2.clientWidth) : null,
        c3Overflow: doiC3 ? Math.round(doiC3.scrollWidth - doiC3.clientWidth) : null,
      },
      leftW: queuePane ? Math.round(queuePane.getBoundingClientRect().width) : null,
      rightW: detailPane ? Math.round(detailPane.getBoundingClientRect().width) : null,
      tableWidth: tbl ? Math.round(tbl.getBoundingClientRect().width) : null,
      tableOverflowPx: tbl && tblWrap ? Math.round(tbl.scrollWidth - tblWrap.clientWidth) : -1,
      leftH: queuePane ? Math.round(queuePane.getBoundingClientRect().height) : null,
      rightH: detailPane ? Math.round(detailPane.getBoundingClientRect().height) : null,
      printedPt: {
        tableCell: td ? +(parseFloat(getComputedStyle(td).fontSize) * scalePtPerCssPx).toFixed(2) : null,
        tableHeader: th ? +(parseFloat(getComputedStyle(th).fontSize) * scalePtPerCssPx).toFixed(2) : null,
        statusPill: pill ? +(parseFloat(getComputedStyle(pill).fontSize) * scalePtPerCssPx).toFixed(2) : null,
        cisScore: cisEl ? +(parseFloat(getComputedStyle(cisEl).fontSize) * scalePtPerCssPx).toFixed(2) : null,
      },
    };
  });

  console.log(`[${lang.toUpperCase()}] 05-verification-report metrics:`, JSON.stringify(metrics05));
  await page05.screenshot({
    path: path.join(outDir, '05-verification-report.png'),
    clip: metrics05.clip,
  });
  await ctx05.close();

  if (ONLY_05) return;

  // ---- Screenshot 07: Instructor Review bar + expanded Tier-3 drawer + Original Reference card (unchanged framing) ----
  const context = await initAuthContext(browser, {
    width: 1540,
    height: 1360,
    deviceScaleFactor: 2,
    lang,
  });
  const page = await context.newPage();
  await attachMockApi(page);
  await page.goto(`${BASE_URL}/verification/report/901`, { waitUntil: 'networkidle' });
  await page.waitForSelector('[data-testid="report-cis-score-value"]', { timeout: 15000 });
  await page.waitForTimeout(800);

  await page.addStyleTag({
    content: `
      aside, footer, nav[aria-label*="sidebar" i], [data-testid="app-sidebar"], [data-testid="mobile-header"] { display: none !important; }
      header.sticky, [data-testid="top-navbar"] { display: none !important; }
      [data-testid*="tutorial"], [role="dialog"], .fixed { display: none !important; }
      main { margin-left: 0 !important; padding: 18px 20px 22px 20px !important; max-width: 100% !important; min-height: auto !important; }
      main > div { max-width: 1500px !important; }
      body, html { overflow: visible !important; height: auto !important; }
    `,
  });
  await page.waitForTimeout(300);

  // Select Ref [3] Devlin et al. (2021) using exact button locator
  const ref3Btn = page.locator('button').filter({ hasText: 'Devlin et al.' }).first();
  await ref3Btn.click();
  await page.waitForTimeout(450);

  // Verify the detail pane actually switched to BERT / Devlin
  await page.locator('h2, h3').filter({ hasText: /BERT:/i }).first().waitFor({ state: 'visible', timeout: 8000 });

  // Expand Tier-3 View Verification Details drawer
  const expandBtn = page.getByRole('button', {
    name: /Xem chi tiết đối chiếu nguồn|View Verification Details/i,
  });
  await expandBtn.first().scrollIntoViewIfNeeded();
  await expandBtn.first().click();
  await page.waitForTimeout(400);

  // Click Tab 3: Content Match / Đối chiếu nội dung (Radix TabsTrigger)
  const contentMatchTab = page.locator('[data-testid="inspector-tab-content"]').first();
  await contentMatchTab.waitFor({ state: 'visible', timeout: 10000 });
  await contentMatchTab.click();
  await page.waitForTimeout(450);

  // Capture Screenshot 07: Instructor Review bar + expanded Tier-3 drawer + Original Reference card
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.setViewportSize({ width: 1540, height: 2200 });
  await page.waitForTimeout(300);

  const clipBox = await page.evaluate(() => {
    const instructorBar = Array.from(document.querySelectorAll('div')).find(
      (el) =>
        el.textContent &&
        (el.textContent.includes('Instructor Review:') || el.textContent.includes('Dành cho Giảng viên')) &&
        el.getBoundingClientRect().height > 36 &&
        el.getBoundingClientRect().height < 130 &&
        el.getBoundingClientRect().width > 500 &&
        el.getBoundingClientRect().width < 1200,
    );
    const neural = document.querySelector('[data-testid="neural-alignment-panel"]');
    const origRef = Array.from(document.querySelectorAll('div')).find(
      (el) =>
        el.textContent &&
        (el.textContent.includes('Original Reference in Essay') ||
          el.textContent.includes('Trích dẫn gốc trong bài') ||
          el.textContent.includes('Nội dung trích dẫn trích từ bài')) &&
        el.getBoundingClientRect().height > 40 &&
        el.getBoundingClientRect().height < 190 &&
        el.getBoundingClientRect().width > 500 &&
        el.getBoundingClientRect().width < 1200,
    );
    if (!neural) return null;
    const nRect = neural.getBoundingClientRect();
    const drawerOuter = neural.closest('.rounded-2xl, .rounded-xl')?.parentElement?.closest('.rounded-2xl, .rounded-xl') || neural;
    const dRect = drawerOuter.getBoundingClientRect();
    const topRect = instructorBar ? instructorBar.getBoundingClientRect() : dRect;
    const botRect = origRef ? origRef.getBoundingClientRect() : dRect;
    const x = Math.max(0, Math.min(topRect.left, dRect.left, nRect.left) - 20);
    const y = Math.max(0, topRect.top - 18);
    const right = Math.max(topRect.right, dRect.right, nRect.right, botRect.right) + 20;
    const bottom = Math.max(dRect.bottom, nRect.bottom, botRect.bottom) + 20;
    return { x, y, width: right - x, height: bottom - y };
  });

  if (clipBox && clipBox.height > 200) {
    await page.screenshot({
      path: path.join(outDir, '07-logic-trace.png'),
      clip: clipBox,
    });
  } else {
    await page.locator('[data-testid="neural-alignment-panel"]').first().screenshot({
      path: path.join(outDir, '07-logic-trace.png'),
    });
  }

  await context.close();
}

async function main() {
  const preview = spawn('npx', ['vite', 'preview', '--port', String(PORT), '--strictPort', '--host', '127.0.0.1'], {
    cwd: WEB_DIR,
    stdio: 'pipe',
  });

  try {
    await waitForServer(BASE_URL);
    const browser = await chromium.launch({
      headless: true,
      args: ['--disable-features=Translate,OmniboxEverywhere'],
    });
    try {
      await captureLocale(browser, 'en', path.join(REPO_ROOT, 'FinalReport_TDTU', 'picture', 'figures'));
      await captureLocale(browser, 'vi', path.join(REPO_ROOT, 'FinalReport_TDTU_VN', 'picture', 'figures'));
      console.log('Captured all 4 thesis UI screenshots successfully.');
    } finally {
      await browser.close();
    }
  } finally {
    preview.kill('SIGTERM');
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
