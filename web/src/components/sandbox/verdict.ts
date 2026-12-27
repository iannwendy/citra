import type { MatchedSource, SandboxInstantVerdictItem, Verdict } from '@/api/client';
import { sanitizeReasoningForDisplay } from '@/lib/academicTaxonomy';
import { getVerdictExplanation } from '@/lib/verdictExplanation';
const VENUE_ACRONYM_MAP: ReadonlyArray<[RegExp, string]> = [
  [/\bemnlp\b/gi, 'EMNLP'],
  [/\bneurips\b/gi, 'NeurIPS'],
  [/\bnips\b/gi, 'NeurIPS'],
  [/\bnaacl\b/gi, 'NAACL'],
  [/\biclr\b/gi, 'ICLR'],
  [/\bicml\b/gi, 'ICML'],
  [/\bcvpr\b/gi, 'CVPR'],
  [/\biccv\b/gi, 'ICCV'],
  [/\beccv\b/gi, 'ECCV'],
  [/\baaai\b/gi, 'AAAI'],
  [/\bacl\b/gi, 'ACL'],
  [/\bieee\b/gi, 'IEEE'],
  [/\bsigir\b/gi, 'SIGIR'],
  [/\bkdd\b/gi, 'KDD'],
  [/\bcoling\b/gi, 'COLING'],
];

export function normalizeVenueDisplay(venue: string | null | undefined): string | null {
  if (!venue || !venue.trim()) return null;
  let normalized = venue.trim();
  for (const [pattern, replacement] of VENUE_ACRONYM_MAP) {
    normalized = normalized.replace(pattern, replacement);
  }
  return normalized;
}

export async function copyTextSafely(text: string): Promise<boolean> {
  if (!text) return false;
  if (typeof navigator !== 'undefined' && navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch {
      // Fall through to execCommand fallback (e.g. Zalo WebView / NotAllowedError)
    }
  }
  if (typeof document === 'undefined') return false;
  let textarea: HTMLTextAreaElement | null = null;
  try {
    textarea = document.createElement('textarea');
    textarea.value = text;
    textarea.setAttribute('readonly', '');
    textarea.style.position = 'fixed';
    textarea.style.top = '-9999px';
    textarea.style.left = '-9999px';
    textarea.style.opacity = '0';
    document.body.appendChild(textarea);
    textarea.focus();
    textarea.select();
    const ok = typeof document.execCommand === 'function' && document.execCommand('copy');
    return Boolean(ok);
  } catch {
    return false;
  } finally {
    if (textarea && textarea.parentNode) {
      textarea.parentNode.removeChild(textarea);
    }
  }
}

export function resolveSafeExternalSourceUrl(source: MatchedSource | null | undefined): {
  href: string;
  label: string;
} | null {
  if (!source) return null;
  const rawDoi = source.doi?.trim();
  if (rawDoi) {
    const cleanDoi = rawDoi.replace(/^https?:\/\/(?:dx\.)?doi\.org\//i, '').trim();
    if (cleanDoi && /^10\.\d{4,9}\/\S+$/i.test(cleanDoi)) {
      return {
        href: `https://doi.org/${cleanDoi}`,
        label: `doi.org/${cleanDoi}`,
      };
    }
  }
  const rawUrl = source.url?.trim();
  if (rawUrl && /^https?:\/\//i.test(rawUrl)) {
    try {
      const parsed = new URL(rawUrl);
      if (parsed.protocol === 'https:' || parsed.protocol === 'http:') {
        return {
          href: parsed.toString(),
          label: parsed.hostname.replace(/^www\./, ''),
        };
      }
    } catch {
      return null;
    }
  }
  return null;
}

export function buildFallbackApaFromSource(source: MatchedSource | null | undefined): string | null {
  if (!source?.title) return null;
  const authors = source.authors?.length
    ? source.authors.slice(0, 6).join(', ') + (source.authors.length > 6 ? ', et al.' : '')
    : null;
  const year = source.year ? `(${source.year})` : '(n.d.)';
  const venue = normalizeVenueDisplay(source.venue);
  const doiLink = resolveSafeExternalSourceUrl(source);
  const parts = [
    authors ? `${authors} ${year}.` : `${year}.`,
    `${source.title.replace(/\.$/, '')}.`,
    venue ? `${venue.replace(/\.$/, '')}.` : null,
    doiLink ? doiLink.href : null,
  ].filter(Boolean);
  return parts.join(' ');
}

export function buildFallbackBibtexFromSource(
  source: MatchedSource | null | undefined,
  idx: number,
): string | null {
  if (!source?.title) return null;
  const firstAuthor = (source.authors?.[0] || 'ref')
    .split(/[\s,]+/)[0]
    .replace(/[^a-zA-Z0-9]/g, '')
    .toLowerCase();
  const yr = String(source.year || 'nd').replace(/[^0-9a-z]/gi, '');
  const key = `${firstAuthor || 'ref'}${yr}_${idx}`;
  const lines = [
    `@article{${key},`,
    `  title = {${source.title}},`,
    source.authors?.length ? `  author = {${source.authors.join(' and ')}},` : null,
    source.year ? `  year = {${source.year}},` : null,
    source.venue ? `  journal = {${normalizeVenueDisplay(source.venue) ?? source.venue}},` : null,
    source.doi ? `  doi = {${source.doi.replace(/^https?:\/\/(?:dx\.)?doi\.org\//i, '')}},` : null,
    '}',
  ].filter(Boolean);
  return lines.join('\n');
}

export function buildFieldDiffPills(
  item: SandboxInstantVerdictItem,
  primarySource: MatchedSource | null,
  lang: 'vi' | 'en',
): string[] {
  const isVi = lang === 'vi';
  const fields = item.mismatched_fields ?? [];
  if (fields.length === 0) return [];
  const pills: string[] = [];
  const seen = new Set<string>();

  for (const rawField of fields) {
    const field = rawField.toLowerCase().trim();
    if (!field || seen.has(field)) continue;
    seen.add(field);

    if (field === 'year') {
      const citedYr = item.cited_year ? String(item.cited_year).trim() : '';
      const canonYr = primarySource?.year ? String(primarySource.year).trim() : '';
      if (citedYr && canonYr && citedYr !== canonYr) {
        pills.push(`${isVi ? 'Năm' : 'Year'}: ${citedYr} → ${canonYr}`);
      } else if (!citedYr && canonYr) {
        pills.push(`${isVi ? 'Thiếu năm' : 'Missing year'} → ${canonYr}`);
      } else {
        pills.push(isVi ? 'Lệch năm xuất bản' : 'Year mismatch');
      }
    } else if (field === 'venue' || field === 'journal') {
      const citedVenue = normalizeVenueDisplay(item.cited_venue);
      const canonVenue = normalizeVenueDisplay(primarySource?.venue);
      if (citedVenue && canonVenue && citedVenue.toLowerCase() !== canonVenue.toLowerCase()) {
        const shortCited = citedVenue.length > 26 ? `${citedVenue.slice(0, 24)}…` : citedVenue;
        const shortCanon = canonVenue.length > 26 ? `${canonVenue.slice(0, 24)}…` : canonVenue;
        pills.push(`${isVi ? 'Nơi công bố' : 'Venue'}: ${shortCited} → ${shortCanon}`);
      } else {
        pills.push(isVi ? 'Lệch nơi công bố' : 'Venue mismatch');
      }
    } else if (field === 'author' || field === 'authors') {
      const citedAuth = item.cited_authors?.[0]?.trim();
      const canonAuth = primarySource?.authors?.[0]?.trim();
      if (citedAuth && canonAuth && citedAuth.toLowerCase() !== canonAuth.toLowerCase()) {
        pills.push(`${isVi ? 'Tác giả' : 'Author'}: ${citedAuth} → ${canonAuth}`);
      } else {
        pills.push(isVi ? 'Lệch tên tác giả' : 'Author mismatch');
      }
    } else if (field === 'title') {
      const citedTitle = item.cited_title?.trim() ?? '';
      const canonTitle = primarySource?.title?.trim() ?? '';
      if (
        citedTitle &&
        canonTitle &&
        canonTitle.toLowerCase().startsWith(citedTitle.toLowerCase()) &&
        canonTitle.length > citedTitle.length + 3
      ) {
        pills.push(isVi ? 'Tiêu đề thiếu phần phụ đề' : 'Title missing subtitle');
      } else {
        pills.push(isVi ? 'Lệch tiêu đề' : 'Title mismatch');
      }
    } else if (field === 'doi') {
      pills.push(isVi ? 'Lệch mã DOI' : 'DOI mismatch');
    } else if (field === 'content') {
      pills.push(isVi ? 'Nội dung trích dẫn chưa khớp' : 'Cited claim mismatch');
    } else {
      pills.push(`${isVi ? 'Kiểm tra' : 'Check'}: ${rawField}`);
    }
  }
  return pills;
}

export function localizeMappingNote(note: string | null | undefined, lang: 'vi' | 'en'): string {
  const trimmed = (note ?? '').trim();
  if (!trimmed || lang !== 'vi') return trimmed;
  if (/^matched\b/i.test(trimmed)) return 'Khớp giữa trích dẫn trong bài và danh mục';
  if (/uncited/i.test(trimmed)) return 'Có trong danh mục nhưng chưa trích dẫn trong bài';
  if (/orphan|missing reference/i.test(trimmed)) return 'Có trong bài nhưng thiếu ở danh mục tham khảo';
  if (/year mismatch/i.test(trimmed)) return 'Lệch năm giữa trích dẫn trong bài và danh mục';
  return trimmed;
}

export type SandboxVerdictWithStance = SandboxInstantVerdictItem & {
  stance_label?: string | null;
  best_evidence_sentence?: string | null;
  abstract_context_sim?: number | null;
};

export function getStanceDisplay(stanceRaw: string | null | undefined, lang: 'vi' | 'en') {
  const key = (stanceRaw ?? '').toLowerCase().trim();
  if (!key) return null;
  const isVi = lang === 'vi';
  if (key.includes('contradict') || key.includes('refute') || key.includes('oppose')) {
    return {
      label: isVi ? 'Mâu thuẫn với bài gốc' : 'Contradicts abstract',
      className:
        'bg-red-50 text-red-700 border-red-200 dark:bg-red-950/60 dark:text-red-300 dark:border-red-800',
    };
  }
  if (key.includes('support') || key.includes('entail') || key.includes('align')) {
    return {
      label: isVi ? 'Hỗ trợ nhận định' : 'Supports claim',
      className:
        'bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-950/60 dark:text-emerald-300 dark:border-emerald-800',
    };
  }
  return {
    label: isVi ? 'Trung lập / liên quan ngữ cảnh' : 'Neutral / contextual',
    className:
      'bg-slate-100 text-slate-700 border-slate-200 dark:bg-slate-800 dark:text-slate-300 dark:border-slate-700',
  };
}

const RAW_BACKEND_METRIC_RE =
  /\b(?:author_jaccard|fuzzy_title_sim|title_sim|author_sim|year_distance|provenance\s+penalty)\b|\[Neural:|Suspected\s+AI-hallucinated/i;

export function formatSandboxExplanation(
  rawText: string | null | undefined,
  verdict: Verdict,
  lang: 'vi' | 'en',
): string {
  const sanitized = sanitizeReasoningForDisplay(rawText, lang)
    .replace(/\b(?:author_jaccard|fuzzy_title_sim|title_sim|author_sim)\s*=\s*[0-9.]+/gi, '')
    .replace(/\bprovenance\s+penalty\b[^.;]*/gi, '')
    .replace(
      /\bSuspected\s+AI-hallucinated\b/gi,
      lang === 'vi' ? 'Không tìm thấy nguồn gốc' : 'Source not found',
    )
    .replace(/\s{2,}/g, ' ')
    .trim();

  if (!sanitized || RAW_BACKEND_METRIC_RE.test(sanitized)) {
    return getVerdictExplanation(verdict, lang);
  }
  return sanitized;
}
