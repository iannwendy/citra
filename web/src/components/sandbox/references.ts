export const GUEST_MAX_CHARS = 1500;
export const GUEST_MAX_ENTRIES = 3;
export const MAX_CHARS = 50000;
export const MAX_ENTRIES = 20;
export const MAX_CLAIM = 5000;

export const CURATED_SANDBOX_EXAMPLES: ReadonlyArray<{
  id: 'classic_doi' | 'hallucination' | 'metadata_error' | 'vn_legal';
  labelEn: string;
  labelVi: string;
  descEn: string;
  descVi: string;
  text: string;
}> = [
  {
    id: 'classic_doi',
    labelEn: 'Published paper',
    labelVi: 'Bài báo có DOI',
    descEn: 'Vaswani et al. (2017) · NeurIPS',
    descVi: 'Vaswani et al. (2017) · NeurIPS',
    text: 'Vaswani, A., Shazeer, N., & Parmar, N. (2017). Attention Is All You Need. Advances in Neural Information Processing Systems (NeurIPS). https://doi.org/10.48550/arXiv.1706.03762',
  },
  {
    id: 'hallucination',
    labelEn: 'Fictional paper',
    labelVi: 'Bài báo hư cấu',
    descEn: 'Smith & Nguyen (2024) · Unregistered DOI',
    descVi: 'Smith & Nguyen (2024) · DOI không tồn tại',
    text: 'Smith, J., & Nguyen, T. (2024). Autonomous Quantum Hyper-Graph Transformers for Zero-Shot Reasoning. Journal of Imaginary AI Research. https://doi.org/10.9999/fake.hallucination.2024',
  },
  {
    id: 'metadata_error',
    labelEn: 'Incorrect publication year',
    labelVi: 'Sai năm xuất bản',
    descEn: 'Devlin et al. · BERT (2022 → 2019)',
    descVi: 'Devlin và cộng sự · BERT (2022 → 2019)',
    text: 'Devlin, J., Chang, M., Lee, K., & Toutanova, K. (2022). BERT: Pre-training of Deep Bidirectional Transformers for Language Understanding. NAACL-HLT. https://doi.org/10.18653/v1/N19-1423',
  },
  {
    id: 'vn_legal',
    labelEn: 'Vietnamese education law',
    labelVi: 'Luật Giáo dục Việt Nam',
    descEn: 'National Assembly Law No. 43/2019/QH14',
    descVi: 'Quốc hội · Luật số 43/2019/QH14',
    text: 'Quốc hội nước Cộng hòa xã hội chủ nghĩa Việt Nam (2019). Luật Giáo dục số 43/2019/QH14 ban hành ngày 14/06/2019.',
  },
];

export const DEFAULT_SAMPLE = [0, 2, 1].map((i) => CURATED_SANDBOX_EXAMPLES[i].text).join('\n\n');
export const GUEST_SAMPLE = CURATED_SANDBOX_EXAMPLES[0].text;

function estimateCitationCount(rawText: string): number {
  const trimmed = rawText.trim();
  if (!trimmed) return 0;
  // BibTeX entries
  const bibMatches = trimmed.match(/@[a-zA-Z]+\s*\{/g);
  if (bibMatches && bibMatches.length > 0) {
    return bibMatches.length;
  }
  // RIS entries
  const risMatches = trimmed.match(/^TY\s+-/gm);
  if (risMatches && risMatches.length > 0) {
    return risMatches.length;
  }

  // Count clear boundaries rather than physical lines. A DOI often wraps
  // onto its own line when a bibliography is copied from a PDF.
  const groups = trimmed.split(/\n[ \t\r]*\n+/);
  const marker = /^(?:\[\d+[a-z]?\]|\d+[.)]\s+)/i;
  const year = /\(\s*(?:18|19|20)\d{2}[a-z]?\s*\)/i;
  const doiOrUrl = /10\.\d{4,9}\/|https?:\/\/|arXiv:\d{4}\.\d{4,5}/i;
  const standalone = /^(?:https?:\/\/|(?:doi\s*:\s*)?10\.\d{4,9}\/|arXiv:)\S+$/i;
  let entries = 0;
  for (const group of groups) {
    let open = false;
    let count = 0;
    for (const line of group
      .split(/\r?\n/)
      .map((l) => l.trim())
      .filter(Boolean)) {
      if (open && standalone.test(line)) {
        open = false;
      } else if (marker.test(line) || year.test(line) || doiOrUrl.test(line)) {
        count++;
        open = !doiOrUrl.test(line);
      }
    }
    entries += Math.max(1, count);
  }
  return entries;
}

// Preserve the pasted draft. Only disambiguate lists made entirely of DOI
// lines, which the reference parser can otherwise join into one record.
function separateDoiLines(text: string) {
  const lines = text
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean);
  const doi = /^(?:(?:https?:\/\/(?:dx\.)?doi\.org\/)|doi:\s*)?10\.\d{4,9}\/\S+$/i;
  return lines.length > 1 && lines.every((line) => doi.test(line)) ? lines.join('\n\n') : text;
}

export function referenceStats(text: string, authenticated: boolean, claim = '') {
  const maxChars = authenticated ? MAX_CHARS : GUEST_MAX_CHARS;
  const submission = text.length <= maxChars * 2 ? separateDoiLines(text) : text;
  const chars = Array.from(submission.trim()).length;
  const overLength = chars > maxChars;
  const count = overLength ? null : estimateCitationCount(submission);
  const overCount = count !== null && count > (authenticated ? MAX_ENTRIES : GUEST_MAX_ENTRIES);
  const claimTooLong = authenticated && Array.from(claim.trim()).length > MAX_CLAIM;
  const invalid = overLength || (!authenticated && overCount);
  return {
    submission,
    invalid,
    claimTooLong,
    canSubmit: chars > 0 && !invalid && !claimTooLong,
    chars,
    maxChars,
    count,
    overLength,
    overCount,
  };
}
