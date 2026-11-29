/**
 * Canonical v3.91.3 story data, unified thesis manuscript citations, federated libraries,
 * cohort radar facts, OOD guardrail results, and Sentient-safe English display headlines.
 * Pure TypeScript with zero Remotion/DOM runtime side effects.
 */

export const THESIS_DOC = {
  filename: 'thesis_2026.pdf',
  healedFilename: 'thesis_2026_healed.docx',
  title: 'Automated Academic Citation Verification in Higher Education',
  author: 'Minh Anh Nguyen',
  institution: 'Ton Duc Thang University',
  totalReferences: 24,
  cisScore: 84.0,
  extractionSummary: '24 References · 12 Styles + VN Legal',
  healedSummary: {
    verified: 23,
    repaired: 1,
    removed: 1,
    auditLogIncluded: true,
    summaryLine: '23 Verified · 1 Repaired · 1 Fabricated Removed · Audit Log Included',
  },
} as const;

export type CitationEntry = {
  id: '1' | '2' | '3';
  refNumber: string;
  shortLabel: string;
  authors: string;
  year: number;
  repairedYear?: number;
  yearDiff: string;
  title: string;
  venue: string;
  repairedVenue?: string;
  doi: string;
  status: 'VERIFIED' | 'METADATA_ERROR' | 'HALLUCINATION';
  statusBadge: string;
  action: 'keep' | 'repair' | 'remove';
  actionLabel: string;
  dbConsensus: string;
  bibliographyLine: string;
  repairedBibliographyLine?: string;
  forensicReasons?: readonly string[];
  guardrailRule?: string;
  thesisSentence?: string;
  sourceAbstract?: string;
  evidenceHighlight?: string;
};

export const CITATIONS: readonly CitationEntry[] = [
  {
    id: '1',
    refNumber: '[1]',
    shortLabel: '[1] Vaswani et al. (2017)',
    authors: 'Vaswani, A., Shazeer, N., Parmar, N., Uszkoreit, J., Jones, L., Gomez, A. N., Kaiser, L., & Polosukhin, I.',
    year: 2017,
    yearDiff: '2017',
    title: 'Attention Is All You Need',
    venue: 'NeurIPS 2017',
    doi: '10.48550/arXiv.1706.03762',
    status: 'VERIFIED',
    statusBadge: 'VERIFIED',
    action: 'keep',
    actionLabel: 'Verified Source',
    dbConsensus: '15 / 15+ libraries',
    bibliographyLine:
      '[1] Vaswani, A., Shazeer, N., Parmar, N., Uszkoreit, J., Jones, L., Gomez, A. N., Kaiser, L., & Polosukhin, I. (2017). Attention Is All You Need. Advances in Neural Information Processing Systems (NeurIPS).',
  },
  {
    id: '2',
    refNumber: '[2]',
    shortLabel: '[2] Devlin et al. (2018)',
    authors: 'Devlin, J., Chang, M.-W., Lee, K., & Toutanova, K.',
    year: 2018,
    repairedYear: 2019,
    yearDiff: '2018 → 2019',
    title: 'BERT: Pre-training of Deep Bidirectional Transformers for Language Understanding',
    venue: 'arXiv draft',
    repairedVenue: 'NAACL-HLT 2019',
    doi: '10.18653/v1/N19-1423',
    status: 'METADATA_ERROR',
    statusBadge: 'YEAR DRIFT: 2018 → 2019',
    action: 'repair',
    actionLabel: 'Auto-Repair',
    dbConsensus: 'Crossref + ACL Anthology',
    bibliographyLine:
      '[2] Devlin, J., Chang, M.-W., Lee, K., & Toutanova, K. (2018). BERT: Pre-training of Deep Bidirectional Transformers for Language Understanding. arXiv draft.',
    repairedBibliographyLine:
      '[2] Devlin, J., Chang, M.-W., Lee, K., & Toutanova, K. (2019). BERT: Pre-training of Deep Bidirectional Transformers for Language Understanding. NAACL-HLT 2019. doi:10.18653/v1/N19-1423',
    forensicReasons: [
      'Year drift detected: cited 2018 vs. canonical NAACL-HLT 2019',
      'Venue updated: arXiv draft → NAACL-HLT 2019',
      'Canonical DOI confirmed via Crossref + ACL Anthology',
    ],
    thesisSentence:
      'Bidirectional pre-training enables transformer encoders to condition jointly on both left and right context across all layers [2].',
    sourceAbstract:
      'Unlike recent language representation models, BERT is designed to pre-train deep bidirectional representations from unlabeled text by jointly conditioning on both left and right context in all layers.',
    evidenceHighlight:
      'jointly conditioning on both left and right context in all layers',
  },
  {
    id: '3',
    refNumber: '[3]',
    shortLabel: '[3] Kowalski, M. (2024)',
    authors: 'Kowalski, M.',
    year: 2024,
    yearDiff: '2024',
    title: 'Quantum Hyper-Transformer for Autonomous Essay Grading',
    venue: 'Journal of Neural Education Systems',
    doi: '10.9999/fake.2024',
    status: 'HALLUCINATION',
    statusBadge: 'HALLUCINATION',
    action: 'remove',
    actionLabel: 'Remove Fabricated',
    dbConsensus: '0 / 15+ libraries',
    bibliographyLine:
      '[3] Kowalski, M. (2024). Quantum Hyper-Transformer for Autonomous Essay Grading. Journal of Neural Education Systems. doi:10.9999/fake.2024',
    forensicReasons: [
      'Fabricated DOI prefix (10.9999)',
      '0 / 15+ scholarly indexes',
      'Title & Author overlap: 0.00',
    ],
    guardrailRule: 'R-FABRICATED-DOI',
  },
] as const;

export type FederatedLibraryEntry = {
  id: string;
  name: string;
  scope: string;
  vaswaniResult: string;
  devlinResult: string;
  kowalskiResult: string;
};

export const FEDERATED_LIBRARIES: readonly FederatedLibraryEntry[] = [
  {
    id: 'acl',
    name: 'ACL Anthology (128K)',
    scope: '128,000 local indexed papers',
    vaswaniResult: 'Exact match',
    devlinResult: 'NAACL-HLT 2019 match',
    kowalskiResult: 'No match',
  },
  {
    id: 'crossref',
    name: 'Crossref',
    scope: '150M+ DOI metadata registry',
    vaswaniResult: 'DOI confirmed',
    devlinResult: 'doi:10.18653/v1/N19-1423',
    kowalskiResult: 'No match',
  },
  {
    id: 'openalex',
    name: 'OpenAlex',
    scope: '250M+ scholarly works graph',
    vaswaniResult: 'Indexed · NeurIPS 2017',
    devlinResult: 'Indexed · 2019',
    kowalskiResult: 'No match',
  },
  {
    id: 'arxiv',
    name: 'arXiv',
    scope: 'CS · Physics · Mathematics preprints',
    vaswaniResult: 'Preprint linked',
    devlinResult: 'arXiv:1810.04805 → published 2019',
    kowalskiResult: 'No match',
  },
  {
    id: 'retraction-watch',
    name: 'Retraction Watch',
    scope: 'Official retraction ledger',
    vaswaniResult: 'Clean record',
    devlinResult: 'Clean record',
    kowalskiResult: 'No match',
  },
  {
    id: 'wayback',
    name: 'Wayback Machine',
    scope: 'CDX archival link preservation',
    vaswaniResult: 'Snapshot preserved',
    devlinResult: 'Snapshot preserved',
    kowalskiResult: 'No match',
  },
] as const;

export const FIVE_STAGE_TRACE = [
  'Parse',
  'Search 15+ DBs',
  'Semantic Match',
  '68 Rules',
  'Calibrated Verdict',
] as const;

export const REMEDIATION_FORMATS = [
  'APA 7th',
  'IEEE',
  'Harvard · TDTU',
  'BibTeX',
] as const;

export type AutoHealDiff = {
  citationId: '2' | '3';
  shortLabel: string;
  action: 'repair' | 'remove';
  actionLabel: string;
  beforeText: string;
  afterText: string;
  tag: string;
};

export const AUTO_HEAL_DIFFS: readonly AutoHealDiff[] = [
  {
    citationId: '2',
    shortLabel: '[2] Devlin et al. (2018)',
    action: 'repair',
    actionLabel: 'Auto-Repair',
    beforeText: '2018 · arXiv draft',
    afterText: '2019 · NAACL-HLT · doi:10.18653/v1/N19-1423',
    tag: 'Canonical APA 7th Restored',
  },
  {
    citationId: '3',
    shortLabel: '[3] Kowalski, M. (2024)',
    action: 'remove',
    actionLabel: 'Remove Fabricated',
    beforeText: 'Quantum Hyper-Transformer for Autonomous Essay Grading · doi:10.9999/fake.2024',
    afterText: 'Removed — Fabricated Source',
    tag: 'Removed — Fabricated Source',
  },
] as const;

export const COHORT_DATA = {
  courseName: 'Đồ án Tốt nghiệp CNTT 2026',
  enrolledStudents: 42,
  submissions: 42,
  avgCis: 91.4,
  summaryLine: '42 Students · 42 Submissions · Cohort Avg CIS 91.4',
  sharedHallucination: {
    citationId: '3' as const,
    shortLabel: '[3] Kowalski, M. (2024)',
    title: 'Quantum Hyper-Transformer for Autonomous Essay Grading',
    doi: '10.9999/fake.2024',
    badge: 'SHARED ACROSS 3 SUBMISSIONS',
    studentCount: 3,
    students: ['Minh N.', 'Linh T.', 'Huy P.'] as const,
    studentsDisplay: 'Minh N. · Linh T. · Huy P.',
  },
} as const;

export type OodGuardrailCase = {
  id: string;
  category: string;
  ruleCode: string;
  samples: number;
  pureMlAcc: number;
  citraAcc: number;
};

/**
 * Real out-of-distribution guardrail stress test categories from v3.91.3
 * `data/models/neuro_symbolic_benchmark_report.json` (`ood_guardrail_stress_test`).
 */
export const OOD_GUARDRAIL_CASES: readonly OodGuardrailCase[] = [
  {
    id: 'retracted_papers',
    category: 'Retracted Papers',
    ruleCode: 'R-RETRACTED-PAPER',
    samples: 400,
    pureMlAcc: 0,
    citraAcc: 100,
  },
  {
    id: 'fake_placeholder_urls',
    category: 'Fake / Placeholder URLs',
    ruleCode: 'R-FAKE-URL',
    samples: 400,
    pureMlAcc: 0,
    citraAcc: 100,
  },
] as const;

/**
 * Canonical v3.91.3 evaluation metrics grounded 1:1 in `data/models/neuro_symbolic_benchmark_report.json`.
 */
export const CANONICAL_METRICS = {
  version: 'v3.91.3',
  totalPapers: 120000,
  heldOutTest: 18000,
  neuroSymbolicAcc: 99.67,
  oodAcc: 99.96,
  pureMlOodAcc: 57.33,
  falseAccusations: 0,
  verifiedSupport: 6480,
  symbolicRules: 68,
  plattEce: 0.0405,
  oodTotalSamples: 2400,
  localPapers: 128000,
  scholarlyLibraries: '15+',
} as const;

/**
 * All English display headlines rendered in `Sentient` (`F.display`), guarded by `isSentientSafe()`.
 */
export const HEADLINES_EN = {
  openingRedline: "Looks real. Doesn't exist.",
  brandMark: 'CITRA',
  posterTagline: 'Verify every citation. Trace every source.',
  forensicNoBlackBox: 'No black box.',
  remediationLine1: 'Every verified source repaired.',
  remediationLine2: 'Every fabricated one removed.',
  scaleHeadline: '120,000 papers audited.',
  scaleProof: '99.67% accuracy. Zero false accusations.',
  scaleSubline: '15+ scholarly libraries · 128,000 local papers · 68 formal rules',
  traceableHeadline: 'Every claim traceable.',
  closingDomain: 'citra.io.vn',
} as const satisfies Record<string, string>;
