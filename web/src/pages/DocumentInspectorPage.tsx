import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useParams, Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import {
  api,
  type AnalysisReport,
  type Verdict,
  type Citation,
  type CitationMappingStatus,
} from '@/api/client';
import { useModalA11y } from '@/hooks/useModalA11y';
import { useWindowedList } from '@/hooks/useWindowedList';
import { matchesVietnameseSearch } from '@/lib/reportSelectors';
import { VerdictBadge } from '@/components/VerdictBadge';
import { MappingStatusBadge } from '@/components/MappingStatusBadge';
import { DecisionSupportBanner } from '@/components/DecisionSupportBanner';
import {
  getCitationMarkerLabel,
  getFieldDisplayName,
  getRuleDisplayName,
  getVerdictExplanation,
  isUrlResource,
} from '@/lib/verdictExplanation';
import {
  formatCisScore,
  formatCitationStyleLabel,
  formatIntentLabel,
  formatStanceLabel,
  formatUserError,
  getVerdictDisplay,
  normalizeVerdictKey,
  sanitizeReasoningForDisplay,
} from '@/lib/academicTaxonomy';
import { isDocxFilename } from '@/lib/fileKind';
import { useEssayPolling } from '@/hooks/useEssayPolling';
import { EssayHeader } from './essay/EssayHeader';
import { EssayActionBar } from './essay/EssayActionBar';
import { DirectionalStageSlide, useSlidingPill } from '@/components/ui/transitions';
import {
  Loader2,
  AlertCircle,
  FileText,
  Quote,
  AlertTriangle,
  ExternalLink,
  BookOpen,
  CheckCircle,
  XCircle,
  Link2,
  Filter,
  Sparkles,
  Eye,
  ChevronLeft,
  ChevronRight,
  ZoomIn,
  ZoomOut,
  Maximize2,
  X,
  ArrowLeft,
  Search,
} from 'lucide-react';
import { Card } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Progress } from '@/components/ui/progress';

/* ============================================================
   SourceLogic — Document Inspector Page (L4)
   Inline Context Stream & Page Preview
   ============================================================ */

function filterValidBridgedConcepts(concepts?: string[] | null): string[] {
  if (!concepts || concepts.length === 0) return [];
  return concepts.filter((item) => {
    const trimmed = item.trim();
    if (!trimmed) return false;
    const parts = trimmed.split(/\s*(?:↔|<->|->|→|=)\s*/);
    if (parts.length === 2) {
      const left = parts[0].trim().toLowerCase();
      const right = parts[1].trim().toLowerCase();
      if (left && right && left === right) return false;
    }
    return true;
  });
}

const GENERIC_NON_AUTHOR_WORDS = new Set([
  'asking',
  'multi',
  'recommendation',
  'recommendations',
  'using',
  'based',
  'model',
  'models',
  'study',
  'studies',
  'learning',
  'deep',
  'neural',
  'network',
  'networks',
  'analysis',
  'review',
  'survey',
  'approach',
  'method',
  'methods',
  'system',
  'systems',
  'data',
  'from',
  'with',
  'towards',
  'toward',
  'improving',
  'evaluating',
  'evaluation',
  'understanding',
  'predicting',
  'prediction',
  'classification',
  'detection',
  'framework',
  'algorithm',
  'attention',
  'language',
  'large',
  'paper',
  'report',
  'table',
  'figure',
  'section',
  'chapter',
  'luật',
  'nghị',
  'định',
  'thông',
  'quyết',
  'quốc',
  'chính',
  'nghiên',
  'phương',
  'pháp',
  'tổng',
  'quan',
  'ứng',
  'dụng',
]);

function escapeRegExp(input: string): string {
  return input.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

function extractSurnameFromAuthor(author: string): string | undefined {
  const cleaned = author
    .replace(/^\s*(?:\[\s*\d+[a-z]?\s*\]|\d+[.)])\s*/i, '')
    .replace(/\bet\s+al\.?/gi, '')
    .trim();
  if (!cleaned) return undefined;
  // "Vaswani, A." -> "Vaswani"
  if (cleaned.includes(',')) {
    const first = cleaned.split(',')[0].trim();
    const parts = first.split(/\s+/).filter(Boolean);
    const candidate = parts[parts.length - 1] || first;
    if (candidate.length >= 2 && !GENERIC_NON_AUTHOR_WORDS.has(candidate.toLowerCase())) {
      return candidate;
    }
  }
  const tokens = cleaned
    .split(/\s+/)
    .map((t) => t.replace(/[.,;:()]+$/g, ''))
    .filter((t) => t.length >= 2 && !/^[A-ZÀ-Ỹ]\.?$/.test(t));
  if (tokens.length === 0) return undefined;
  // Prefer last token for "Ashish Vaswani" or first token if single surname
  const candidate = tokens[tokens.length - 1];
  if (GENERIC_NON_AUTHOR_WORDS.has(candidate.toLowerCase())) return undefined;
  return candidate;
}

function extractPrimaryAuthorAndYear(
  verdict: Verdict,
  matchedRef?: Citation,
): { surname?: string; year?: string } {
  const explicitYear = String(verdict.cited_year ?? matchedRef?.year ?? '').trim();
  const yearMatch =
    /^(?:19|20)\d{2}[a-z]?$/.test(explicitYear)
      ? explicitYear
      : (verdict.citation_raw.match(/\(\s*((?:19|20)\d{2}[a-z]?)\s*\)/)?.[1] ??
        verdict.citation_raw.match(/\b((?:19|20)\d{2})\b/)?.[1]);

  const rawAuthorCandidates = [
    verdict.cited_authors?.[0],
    matchedRef?.authors?.[0],
    verdict.matched_sources?.[0]?.authors?.[0],
  ].filter((a): a is string => Boolean(a && a.trim()));

  for (const cand of rawAuthorCandidates) {
    const surname = extractSurnameFromAuthor(cand);
    if (surname) return { surname, year: yearMatch };
  }

  // Fallback: extract author prefix ONLY before explicit (YYYY) in APA-style raw text
  const stripped = verdict.citation_raw
    .replace(/^\s*(?:\[\s*\d+[a-z]?\s*\]|\d+[.)])\s*/i, '')
    .trim();
  const apaPrefix = stripped.match(/^([A-ZÀ-Ỹ][^()]{1,60}?)\s*\((?:19|20)\d{2}[a-z]?\)/);
  if (apaPrefix) {
    const firstAuthorChunk = apaPrefix[1].split(/\s*(?:&|and|;)\s*/i)[0]?.trim() || '';
    const surname = extractSurnameFromAuthor(firstAuthorChunk);
    if (surname) return { surname, year: yearMatch };
  }

  return { surname: undefined, year: yearMatch };
}

export interface CitationOccurrence {
  page: number;
  marker?: string;
  sentence?: string;
}

export interface InlineCitation {
  id: string;
  raw: string;
  refNum: number;
  subIndex?: string;
  markerLabel: string;
  inTextMarker?: string;
  bestCitedSentence?: string;
  primaryAuthorSurname?: string;
  citedYear?: string;
  bodyPages: number[];
  referencePage?: number;
  occurrences: CitationOccurrence[];
  label: string;
  mapping_status: CitationMappingStatus;
  page: number;
  line: string;
  context?: string;
  alignmentScore?: number;
  citationIntent?: string;
  stanceLabel?: string;
  evidenceSentence?: string;
  contextSource?: string;
  isCrossLingual?: boolean;
  crossLingualSim?: number;
}

function isWordBoundaryAround(text: string, start: number, end: number): boolean {
  const prev = start > 0 ? text[start - 1] : '';
  const next = end < text.length ? text[end] : '';
  const isWordChar = (ch: string) => /[A-Za-z0-9À-ỹ_]/.test(ch);
  const startsWord = isWordChar(text[start] ?? '');
  const endsWord = isWordChar(text[end - 1] ?? '');
  if (startsWord && prev && isWordChar(prev)) return false;
  if (endsWord && next && isWordChar(next)) return false;
  return true;
}

/**
 * Finds an exact, word-boundary-safe highlight span inside an in-text context passage.
 * Never falls back to unanchored substring matching on arbitrary words like "multi" or "Asking".
 */
export function findInTextHighlightRange(
  context: string,
  citation: Pick<
    InlineCitation,
    'raw' | 'markerLabel' | 'inTextMarker' | 'primaryAuthorSurname' | 'citedYear'
  >,
): { start: number; end: number } | null {
  if (!context) return null;
  const lowerContext = context.toLowerCase();

  // 1. Exact explicit in-text marker (e.g. "(Vaswani et al., 2017)" or "[7]")
  if (
    citation.inTextMarker &&
    citation.inTextMarker.trim().length >= 2 &&
    citation.inTextMarker.trim().length <= 80 &&
    citation.inTextMarker.trim().toLowerCase() !== citation.raw.trim().toLowerCase()
  ) {
    const needle = citation.inTextMarker.trim();
    const needleLow = needle.toLowerCase();
    let searchFrom = 0;
    while (searchFrom < lowerContext.length) {
      const idx = lowerContext.indexOf(needleLow, searchFrom);
      if (idx === -1) break;
      const end = idx + needle.length;
      if (isWordBoundaryAround(context, idx, end)) {
        return { start: idx, end };
      }
      searchFrom = idx + 1;
    }
  }

  // 2. Exact bracket numeric citation [N] / [14a] or multi-citation bracket like [3, 7]
  const rawMarker = citation.markerLabel?.trim();
  if (rawMarker && rawMarker !== '[?]') {
    const bracketDigits = rawMarker.match(/^\[(\d+[a-z]?)\]$/i);
    if (bracketDigits) {
      const directIdx = lowerContext.indexOf(rawMarker.toLowerCase());
      if (directIdx !== -1) {
        return { start: directIdx, end: directIdx + rawMarker.length };
      }
      const token = escapeRegExp(bracketDigits[1]);
      const multiBracketRe = new RegExp(
        `\\[\\s*(?:\\d+[a-z]?\\s*[,;–-]\\s*)*${token}(?:\\s*[,;–-]\\s*\\d+[a-z]?)*\\s*\\]`,
        'i',
      );
      const multiMatch = context.match(multiBracketRe);
      if (multiMatch && multiMatch.index !== undefined) {
        return { start: multiMatch.index, end: multiMatch.index + multiMatch[0].length };
      }
    }
  }

  // 3. Author–Year parenthetical or narrative citation anchored to Surname + Year
  const surname = citation.primaryAuthorSurname?.trim();
  const year = citation.citedYear?.trim();
  if (
    surname &&
    surname.length >= 2 &&
    !GENERIC_NON_AUTHOR_WORDS.has(surname.toLowerCase())
  ) {
    const escSurname = escapeRegExp(surname);
    if (year) {
      const escYear = escapeRegExp(year);
      // Parenthetical: (Do et al., 2021) or (Smith, 2020; Do et al., 2021)
      const parenRe = new RegExp(
        `\\([^()]*\\b${escSurname}\\b[^()]*\\b${escYear}[a-z]?\\b[^()]*\\)`,
        'i',
      );
      const parenMatch = context.match(parenRe);
      if (parenMatch && parenMatch.index !== undefined) {
        return { start: parenMatch.index, end: parenMatch.index + parenMatch[0].length };
      }

      // Narrative: Vaswani et al. (2017) or Smith and Jones (2020)
      const narrativeRe = new RegExp(
        `\\b${escSurname}\\b(?:\\s+(?:et\\s+al\\.?|(?:&|and|và)\\s+[A-ZÀ-Ỹ][A-Za-zÀ-ỹ'-]+))?\\s*\\(\\s*${escYear}[a-z]?\\s*\\)`,
        'i',
      );
      const narrativeMatch = context.match(narrativeRe);
      if (narrativeMatch && narrativeMatch.index !== undefined) {
        return {
          start: narrativeMatch.index,
          end: narrativeMatch.index + narrativeMatch[0].length,
        };
      }
    }

    // Narrative surname explicitly accompanied by "et al." or possessive "'s" (e.g., "Salah et al.'s")
    const etAlRe = new RegExp(
      `\\b${escSurname}\\b(?:\\s+et\\s+al\\.?(?:'s|’s)?)`,
      'i',
    );
    const etAlMatch = context.match(etAlRe);
    if (etAlMatch && etAlMatch.index !== undefined) {
      return { start: etAlMatch.index, end: etAlMatch.index + etAlMatch[0].length };
    }
  }

  // 4. Short explicit raw citation text (only when short in-text marker <= 48 chars)
  const trimmedRaw = citation.raw.trim();
  if (trimmedRaw.length >= 3 && trimmedRaw.length <= 48) {
    const rawIdx = lowerContext.indexOf(trimmedRaw.toLowerCase());
    if (rawIdx !== -1 && isWordBoundaryAround(context, rawIdx, rawIdx + trimmedRaw.length)) {
      return { start: rawIdx, end: rawIdx + trimmedRaw.length };
    }
  }

  return null;
}

function extractCompactSentenceSnippet(sentence: string, anchor?: string): string {
  const normalized = sentence.replace(/\s+/g, ' ').trim();
  if (normalized.length <= 64) return normalized;
  if (anchor && anchor.trim().length >= 2) {
    const idx = normalized.toLowerCase().indexOf(anchor.trim().toLowerCase());
    if (idx !== -1) {
      const start = Math.max(0, idx - 20);
      const end = Math.min(normalized.length, start + 64);
      return normalized.slice(start, end).trim();
    }
  }
  return normalized.slice(0, 64).trim();
}

/**
 * Resolves the exact highlight query string for `/api/essays/:id/page-preview/:page`.
 *
 * - On **body pages**: NEVER sends full bibliography `citation.raw` when an in-text marker,
 *   `best_cited_sentence`, `occurrence_alignments` snippet, `(Author, Year)`, or `[N]` exists!
 * - On **References pages**: sends `citation.raw` so the bibliography entry itself highlights.
 */
export function resolvePdfHighlightQuery(
  citation: Pick<
    InlineCitation,
    | 'raw'
    | 'markerLabel'
    | 'inTextMarker'
    | 'bestCitedSentence'
    | 'context'
    | 'primaryAuthorSurname'
    | 'citedYear'
    | 'bodyPages'
    | 'referencePage'
    | 'occurrences'
  >,
  targetPage: number,
  referenceStartPage?: number,
): string {
  const isBodyPageMatch = citation.bodyPages.includes(targetPage);
  const isReferencePage =
    !isBodyPageMatch &&
    ((citation.referencePage != null && targetPage === citation.referencePage) ||
      (referenceStartPage != null && targetPage >= referenceStartPage));

  if (isReferencePage) {
    return citation.raw || '';
  }

  // 1. Page-specific occurrence marker or focal sentence
  const pageOcc = citation.occurrences.find((occ) => occ.page === targetPage);
  if (
    pageOcc?.marker &&
    pageOcc.marker.trim().length >= 2 &&
    pageOcc.marker.trim().length <= 90 &&
    pageOcc.marker.trim() !== citation.raw.trim()
  ) {
    return pageOcc.marker.trim();
  }
  if (pageOcc?.sentence && pageOcc.sentence.trim().length >= 6) {
    return extractCompactSentenceSnippet(
      pageOcc.sentence,
      pageOcc.marker || citation.inTextMarker || citation.markerLabel,
    );
  }

  // 2. General in-text marker (e.g., "(Do et al., 2021)" or "[7]")
  if (
    citation.inTextMarker &&
    citation.inTextMarker.trim().length >= 2 &&
    citation.inTextMarker.trim().length <= 90 &&
    citation.inTextMarker.trim() !== citation.raw.trim()
  ) {
    return citation.inTextMarker.trim();
  }

  // 3. Best cited sentence / surrounding context snippet from the body text
  const bodySentence = citation.bestCitedSentence || citation.context;
  if (
    bodySentence &&
    bodySentence.trim().length >= 6 &&
    bodySentence.trim() !== citation.raw.trim()
  ) {
    return extractCompactSentenceSnippet(bodySentence, citation.markerLabel);
  }

  // 4. Author–Year in-text pattern when parsed
  if (citation.primaryAuthorSurname && citation.citedYear) {
    return `${citation.primaryAuthorSurname}, ${citation.citedYear}`;
  }

  // 5. Numeric bracket marker [N] / [14a] when citation uses explicit numeric numbering
  if (
    citation.markerLabel &&
    /^\[\d+[a-z]?\]$/i.test(citation.markerLabel) &&
    /^\s*\[\s*\d+[a-z]?\s*\]/i.test(citation.raw)
  ) {
    return citation.markerLabel;
  }

  // 6. Final fallback (e.g., uncited bibliography entry with no body occurrences)
  return citation.raw || '';
}

function ContextWithHighlight({
  context,
  citation,
  onClickHighlight,
}: {
  context: string;
  citation: InlineCitation;
  onClickHighlight?: () => void;
}) {
  if (!context) return null;
  const isFlaggedRed =
    citation.label === 'suspected_hallucination' || citation.label === 'metadata_error';
  const markClass = isFlaggedRed
    ? 'bg-red-100/80 dark:bg-red-950/70 text-red-800 dark:text-red-300 font-bold rounded px-1 py-0.5 cursor-pointer hover:underline'
    : 'bg-amber-200/80 dark:bg-amber-900/60 text-slate-900 dark:text-amber-100 rounded px-1 py-0.5 font-medium cursor-pointer hover:underline';

  const range = findInTextHighlightRange(context, citation);

  if (!range) {
    return (
      <span className={isFlaggedRed ? 'text-red-700 dark:text-red-400 font-medium' : undefined}>
        {context}
      </span>
    );
  }
  const before = context.slice(0, range.start);
  const match = context.slice(range.start, range.end);
  const after = context.slice(range.end);
  return (
    <>
      {before}
      {onClickHighlight ? (
        <button
          type="button"
          onClick={onClickHighlight}
          className="inline p-0 border-0 bg-transparent font-inherit text-inherit align-baseline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring rounded"
        >
          <mark className={markClass}>{match}</mark>
        </button>
      ) : (
        <mark className={markClass}>{match}</mark>
      )}
      {after}
    </>
  );
}

function buildInlineCitations(
  verdicts: Verdict[],
  extractedCitations?: Citation[],
  references?: Citation[],
): InlineCitation[] {
  const pageByRaw = new Map<string, number>();
  for (const c of extractedCitations ?? []) {
    if (c.raw_text && c.page_num && c.page_num > 0 && !pageByRaw.has(c.raw_text.trim())) {
      pageByRaw.set(c.raw_text.trim(), c.page_num);
    }
  }
  const refs = references ?? [];
  const inTextList = (extractedCitations ?? []).filter(
    (c) => c.citation_type !== 'reference_list',
  );

  const items = verdicts.map((v, vIdx) => {
    const refId =
      v.citation_link?.reference_id ?? v.citation_links?.[0]?.reference_id;
    const markerLabel = getCitationMarkerLabel(v, vIdx);
    const markerDigitsMatch = markerLabel.match(/^\[(\d+)([a-z]?)\]$/i);
    const resolvedRefNum =
      v.numeric_index ??
      v.features?.numeric_index ??
      (markerDigitsMatch ? parseInt(markerDigitsMatch[1], 10) : vIdx + 1);
    const resolvedSubIndex =
      (v.sub_index || v.features?.sub_index || markerDigitsMatch?.[2] || '').trim();
    let matchedRef: Citation | undefined;
    if (refId) {
      matchedRef = refs.find((r) => r.reference_id === refId);
      if (!matchedRef) {
        const idxNum = parseInt(refId.replace(/^ref-/, ''), 10);
        if (!Number.isNaN(idxNum) && idxNum >= 1 && idxNum <= refs.length) {
          matchedRef = refs[idxNum - 1];
        }
      }
    }
    if (!matchedRef) {
      matchedRef = refs.find(
        (r) =>
          r.raw_text.trim() === v.citation_raw.trim() ||
          (r.title &&
            v.citation_raw.toLowerCase().includes(r.title.toLowerCase().slice(0, 35))),
      );
    }

    const matchedInTextEntries = inTextList.filter(
      (c) =>
        (refId &&
          (c.citation_link?.reference_id === refId ||
            c.citation_links?.some((l) => l.reference_id === refId))) ||
        c.raw_text.trim() === v.citation_raw.trim() ||
        (v.context && c.context && c.context.trim() === v.context.trim()) ||
        (matchedRef?.authors?.[0] &&
          c.raw_text
            .toLowerCase()
            .includes(matchedRef.authors[0].split(',')[0].toLowerCase())),
    );
    const matchedInText = matchedInTextEntries[0];

    const occurrences: CitationOccurrence[] = [];
    for (const oa of v.features?.occurrence_alignments ?? []) {
      if (oa.page && oa.page > 0) {
        occurrences.push({
          page: oa.page,
          marker: oa.marker?.trim() || undefined,
          sentence: oa.focal_sentence?.trim() || undefined,
        });
      }
    }
    for (const c of matchedInTextEntries) {
      if (c.page_num && c.page_num > 0) {
        const alreadyOnPage = occurrences.some((o) => o.page === c.page_num);
        if (!alreadyOnPage) {
          occurrences.push({
            page: c.page_num,
            marker: c.raw_text?.trim() || undefined,
            sentence: c.context?.trim() || undefined,
          });
        }
      }
    }

    const bodyPagesSet = new Set<number>();
    const rawPage = pageByRaw.get(v.citation_raw.trim());
    if (rawPage && rawPage > 0) bodyPagesSet.add(rawPage);
    if (matchedInText?.page_num && matchedInText.page_num > 0) {
      bodyPagesSet.add(matchedInText.page_num);
    }
    for (const p of matchedRef?.cited_on_pages ?? []) {
      if (p && p > 0) bodyPagesSet.add(p);
    }
    for (const occ of occurrences) {
      if (occ.page > 0) bodyPagesSet.add(occ.page);
    }
    const bodyPages = Array.from(bodyPagesSet).sort((a, b) => a - b);

    const referencePage =
      matchedRef?.page_num && matchedRef.page_num > 0 ? matchedRef.page_num : undefined;

    const resolvedPage = bodyPages[0] || referencePage || 1;

    const { surname: primaryAuthorSurname, year: citedYear } =
      extractPrimaryAuthorAndYear(v, matchedRef);

    const explicitInTextMarker =
      occurrences.find((o) => o.marker && o.marker.length <= 90)?.marker ||
      (matchedInText?.raw_text &&
      matchedInText.raw_text.trim().length <= 90 &&
      matchedInText.raw_text.trim() !== v.citation_raw.trim()
        ? matchedInText.raw_text.trim()
        : undefined);

    const bestCitedSentence =
      v.features?.best_cited_sentence?.trim() ||
      occurrences.find((o) => o.sentence)?.sentence ||
      v.context?.trim() ||
      matchedInText?.context?.trim() ||
      undefined;

    return {
      id: v.citation_id,
      raw: v.citation_raw,
      refNum: resolvedRefNum,
      subIndex: resolvedSubIndex || undefined,
      markerLabel,
      inTextMarker: explicitInTextMarker,
      bestCitedSentence,
      primaryAuthorSurname,
      citedYear,
      bodyPages,
      referencePage,
      occurrences,
      label: isUrlResource(v) ? 'resource' : normalizeVerdictKey(v.label),
      mapping_status: v.mapping_status,
      page: resolvedPage,
      line: v.citation_raw,
      context: bestCitedSentence,
      alignmentScore: v.features?.content_alignment_score,
      citationIntent: v.features?.citation_intent || undefined,
      stanceLabel: v.features?.stance_label || undefined,
      evidenceSentence: v.features?.best_evidence_sentence || undefined,
      contextSource: v.features?.context_source || undefined,
      isCrossLingual:
        Boolean(v.features?.cross_lingual_detected) ||
        Boolean(v.features?.cross_lingual_title_detected) ||
        (v.features?.cross_lingual_title_sim ?? 0) >= 0.5 ||
        (v.triggered_rules ?? []).some(
          (r) => r === 'R-CROSS-LINGUAL-ALIGNMENT' || r === 'R-CROSS-LINGUAL-TITLE-MATCH',
        ),
      crossLingualSim:
        v.features &&
        (v.features.title_sim_fuzzy !== undefined ||
          v.features.title_sim_semantic !== undefined ||
          v.features.cross_lingual_title_sim !== undefined)
          ? Math.max(
              v.features.title_sim_fuzzy ?? 0,
              v.features.title_sim_semantic ?? 0,
              v.features.cross_lingual_title_sim ?? 0,
            )
          : undefined,
    };
  });

  return items.sort((a, b) => {
    const aIsResource = a.label === 'resource' ? 1 : 0;
    const bIsResource = b.label === 'resource' ? 1 : 0;
    if (aIsResource !== bIsResource) return aIsResource - bIsResource;
    if (a.refNum !== b.refNum) return a.refNum - b.refNum;
    return (a.subIndex || '').localeCompare(b.subIndex || '');
  });
}

function getInlineStatusBadge(
  label: string,
  lang: 'vi' | 'en',
): {
  bg: string;
  text: string;
  label: string;
  icon: React.ReactNode;
} {
  const norm = normalizeVerdictKey(label);
  const display = getVerdictDisplay(norm, lang);
  switch (norm) {
    case 'verified':
      return {
        bg: 'bg-emerald-100/90 dark:bg-emerald-950/80 text-emerald-800 dark:text-emerald-300 border border-emerald-200/80 dark:border-emerald-800/80',
        text: 'text-emerald-700 dark:text-emerald-300',
        label: display.label,
        icon: <CheckCircle className="h-3 w-3" />,
      };
    case 'metadata_error':
      return {
        bg: 'bg-amber-100/90 dark:bg-amber-950/80 text-amber-800 dark:text-amber-300 border border-amber-200/80 dark:border-amber-800/80',
        text: 'text-amber-800 dark:text-amber-300',
        label: display.label,
        icon: <AlertTriangle className="h-3 w-3" />,
      };
    case 'suspected_hallucination':
      return {
        bg: 'bg-red-100/90 dark:bg-red-950/80 text-red-800 dark:text-red-300 border border-red-200/80 dark:border-red-800/80',
        text: 'text-red-700 dark:text-red-300',
        label: display.label,
        icon: <XCircle className="h-3 w-3" />,
      };
    case 'resource':
      return {
        bg: 'bg-violet-100/90 dark:bg-violet-950/80 text-violet-800 dark:text-violet-300 border border-violet-200/80 dark:border-violet-800/80',
        text: 'text-violet-700 dark:text-violet-300',
        label: display.label,
        icon: <Link2 className="h-3 w-3" />,
      };
    default:
      return {
        bg: 'bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border border-slate-200 dark:border-slate-700',
        text: 'text-slate-700 dark:text-slate-300',
        label: display.label,
        icon: <AlertTriangle className="h-3 w-3" />,
      };
  }
}

function formatCompactInlineChipLabel(citation: InlineCitation): string {
  if (citation.primaryAuthorSurname && citation.citedYear) {
    return `${citation.markerLabel} ${citation.primaryAuthorSurname} (${citation.citedYear})`;
  }
  const stripped = citation.raw
    .replace(/^\s*(?:\[\s*\d+[a-z]?\s*\]|\([a-z]\))\s*/i, '')
    .trim();
  const shortText = stripped.length > 38 ? `${stripped.slice(0, 36).trim()}…` : stripped;
  return `${citation.markerLabel} ${shortText}`;
}

function InlineCitationMarker({
  citation,
  onClick,
}: {
  citation: InlineCitation;
  onClick?: () => void;
}) {
  const { i18n } = useTranslation();
  const lang: 'vi' | 'en' = i18n.language?.startsWith('vi') ? 'vi' : 'en';
  const status = getInlineStatusBadge(citation.label, lang);

  return (
    <button
      type="button"
      onClick={onClick}
      className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded-md text-[11px] font-medium transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring ${status.bg} hover:opacity-90`}
      title={`${status.label}: ${citation.raw}`}
    >
      <span className="shrink-0">{status.icon}</span>
      <span className="max-w-[220px] truncate">{formatCompactInlineChipLabel(citation)}</span>
    </button>
  );
}

function PdfLightboxModal({
  previewUrl,
  previewPage,
  totalPages,
  previewZoom,
  onChangePage,
  onToggleZoom,
  onClose,
  lang,
}: {
  previewUrl: string;
  previewPage: number;
  totalPages: number;
  previewZoom: 100 | 150;
  onChangePage: (nextPage: number) => void;
  onToggleZoom: () => void;
  onClose: () => void;
  lang: 'vi' | 'en';
}) {
  const { t } = useTranslation();
  const { dialogProps, titleId } = useModalA11y<HTMLDivElement>(true, onClose);

  return createPortal(
    <div
      className="fixed inset-0 z-[110] bg-slate-950/85 backdrop-blur-sm flex flex-col p-4"
      onClick={onClose}
    >
      <div
        {...dialogProps}
        data-testid="pdf-lightbox-modal"
        className="flex flex-col flex-1 min-h-0 outline-none"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex flex-wrap items-center justify-between gap-2 text-white pb-3">
          <div className="flex items-center gap-2">
            <h2 id={titleId} className="text-sm font-semibold">
              {t('inspector.pageOf', {
                current: previewPage,
                total: totalPages,
              })}
            </h2>
            <div className="flex items-center gap-1 ml-2">
              <button
                type="button"
                disabled={previewPage <= 1}
                onClick={() => onChangePage(Math.max(1, previewPage - 1))}
                aria-label={t('inspector.prevPageAria')}
                className="inline-flex items-center justify-center min-h-[40px] min-w-[40px] sm:min-h-[32px] sm:min-w-[32px] rounded-lg bg-white/10 hover:bg-white/20 disabled:opacity-40 text-white transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white"
              >
                <ChevronLeft className="h-4 w-4" />
              </button>
              <button
                type="button"
                disabled={previewPage >= totalPages}
                onClick={() => onChangePage(Math.min(totalPages, previewPage + 1))}
                aria-label={t('inspector.nextPageAria')}
                className="inline-flex items-center justify-center min-h-[40px] min-w-[40px] sm:min-h-[32px] sm:min-w-[32px] rounded-lg bg-white/10 hover:bg-white/20 disabled:opacity-40 text-white transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white"
              >
                <ChevronRight className="h-4 w-4" />
              </button>
              <button
                type="button"
                onClick={onToggleZoom}
                aria-label={lang === 'vi' ? 'Thu phóng trang xem trước' : 'Toggle preview zoom'}
                className="inline-flex items-center justify-center gap-1 min-h-[40px] sm:min-h-[32px] px-2.5 rounded-lg bg-white/10 hover:bg-white/20 text-xs font-mono font-semibold text-white transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white"
              >
                {previewZoom === 100 ? (
                  <ZoomIn className="h-3.5 w-3.5" />
                ) : (
                  <ZoomOut className="h-3.5 w-3.5" />
                )}
                <span>{previewZoom}%</span>
              </button>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="inline-flex items-center justify-center gap-1.5 min-h-[40px] sm:min-h-[32px] px-3 py-1.5 rounded-lg bg-white/15 hover:bg-white/25 text-xs font-semibold cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white"
          >
            <X className="h-4 w-4" />
            <span>{lang === 'vi' ? 'Đóng' : 'Close'}</span>
          </button>
        </div>
        <div
          className="flex-1 overflow-auto flex items-start justify-center"
          onClick={onClose}
        >
          <img
            src={previewUrl}
            alt={t('inspector.pageOf', {
              current: previewPage,
              total: totalPages,
            })}
            onClick={(e) => e.stopPropagation()}
            style={{
              width: previewZoom === 150 ? '135%' : '100%',
              maxWidth: previewZoom === 150 ? 'none' : '56rem',
            }}
            className="h-auto rounded-xl bg-white shadow-2xl"
          />
        </div>
      </div>
    </div>,
    document.body,
  );
}

function CitationPopup({
  essayId,
  citation,
  verdict,
  onSelectVerdictInCitations,
  onClose,
}: {
  essayId: string;
  citation: InlineCitation;
  verdict: Verdict | null;
  onSelectVerdictInCitations?: (citationId: string) => void;
  onClose: () => void;
}) {
  const { t, i18n } = useTranslation();
  const lang: 'vi' | 'en' = i18n.language?.startsWith('vi') ? 'vi' : 'en';
  const status = getInlineStatusBadge(citation.label, lang);
  const { dialogProps, titleId } = useModalA11y<HTMLDivElement>(true, onClose);

  return createPortal(
    <div
      className="fixed inset-0 bg-slate-950/60 backdrop-blur-sm z-[100] flex items-center justify-center p-4"
      onClick={onClose}
    >
      <div
        {...dialogProps}
        className="w-full max-w-lg max-h-[90dvh] flex flex-col bg-white dark:bg-slate-900 rounded-2xl border border-slate-200 dark:border-slate-800 shadow-2xl overflow-hidden animate-in fade-in zoom-in-95 duration-150 outline-none"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between px-5 py-3.5 bg-slate-50/90 dark:bg-slate-900/90 border-b border-slate-200/80 dark:border-slate-800">
          <div className="flex items-center gap-2.5">
            <Quote className="h-3.5 w-3.5 text-indigo-600 dark:text-indigo-400" />
            <span className="text-xs font-semibold text-slate-700 dark:text-slate-200">
              {lang === 'vi' ? 'Trình xem trích dẫn' : 'Citation Inspector'}
            </span>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg text-slate-500 hover:text-slate-700 dark:hover:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring"
            aria-label={t('inspector.closeModalAria')}
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className={`px-6 py-3.5 border-b border-slate-200/60 dark:border-slate-800 ${status.bg}`}>
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2.5">
              {status.icon}
              <div>
                <h2 id={titleId} className={`text-sm font-semibold ${status.text}`}>
                  {t('inspector.citationDetail')}
                </h2>
                <p className={`text-xs font-mono ${status.text} opacity-85`}>{status.label}</p>
              </div>
            </div>
            <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-white/60 dark:bg-slate-900/60 text-slate-700 dark:text-slate-300">
              {citation.markerLabel}
            </span>
          </div>
        </div>

        <div className="p-4 sm:p-6 space-y-4 overflow-y-auto">
          <div className="min-w-0 flex-1">
            <label className="text-[11px] font-mono font-semibold text-slate-500 dark:text-slate-400 uppercase tracking-wider">
              {t('inspector.inTextCitation')}
            </label>
            <p className="mt-1.5 text-sm text-slate-900 dark:text-slate-100 font-medium font-serif p-3 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200/80 dark:border-slate-700/70">
              {citation.raw}
            </p>
          </div>

          <div className="flex flex-wrap gap-4">
            <div>
              <label className="text-[11px] font-mono font-semibold text-slate-500 dark:text-slate-400 uppercase tracking-wider">
                {t('inspector.verification')}
              </label>
              <div className="mt-1.5">
                <VerdictBadge
                  verdict={citation.label}
                  triggeredRules={verdict?.triggered_rules}
                  size="sm"
                />
              </div>
            </div>
            <div>
              <label className="text-[11px] font-mono font-semibold text-slate-500 dark:text-slate-400 uppercase tracking-wider">
                {t('inspector.mapping')}
              </label>
              <div className="mt-1.5">
                <MappingStatusBadge status={citation.mapping_status} size="sm" />
              </div>
            </div>
            {(() => {
              const rawSt = verdict?.url_status ?? verdict?.features?.url_status;
              const archiveUrl = verdict?.archive_url ?? verdict?.features?.archive_url;
              const isWrongPage = (verdict?.triggered_rules ?? []).includes(
                'R-URL-CONTENT-MISMATCH',
              );
              const isWayback =
                rawSt === 'archived_alive' ||
                Boolean(archiveUrl) ||
                (verdict?.triggered_rules ?? []).includes('R-WAYBACK-ARCHIVED');
              const st =
                isWayback && rawSt !== 'alive' && rawSt !== 'restricted_alive'
                  ? 'archived_alive'
                  : rawSt === 'alive' ||
                      rawSt === 'restricted_alive' ||
                      rawSt === 'dead_link' ||
                      rawSt === 'fake_domain'
                    ? rawSt
                    : null;
              if (!st && !isWrongPage) return null;
              const isOk = !isWrongPage && (st === 'alive' || st === 'restricted_alive');
              const isArchived = isWrongPage || st === 'archived_alive';
              return (
                <div>
                  <label className="text-[11px] font-semibold text-slate-500 dark:text-slate-400 uppercase tracking-wider">
                    {t('inspector.linkStatus')}
                  </label>
                  <div className="mt-1.5">
                    <span
                      className={`inline-flex items-center px-2.5 py-0.5 rounded-md text-xs font-semibold border ${
                        isOk
                          ? 'bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-950/70 dark:text-emerald-300 dark:border-emerald-800'
                          : isArchived
                            ? 'bg-amber-50 text-amber-800 border-amber-300 dark:bg-amber-950/70 dark:text-amber-300 dark:border-amber-800'
                            : 'bg-red-50 text-red-700 border-red-200 dark:bg-red-950/70 dark:text-red-300 dark:border-red-800'
                      }`}
                    >
                      {isWrongPage
                        ? lang === 'vi'
                          ? '⚠ Trang web không khớp tiêu đề'
                          : '⚠ Page does not match title'
                        : st === 'alive'
                          ? lang === 'vi'
                            ? '✓ Liên kết hoạt động'
                            : '✓ Link active'
                          : st === 'restricted_alive'
                            ? lang === 'vi'
                              ? '🔒 Yêu cầu đăng nhập / trả phí'
                              : '🔒 Paywalled / login required'
                            : st === 'archived_alive'
                              ? lang === 'vi'
                                ? '🏛️ Bản lưu Wayback'
                                : '🏛️ Wayback archived'
                              : st === 'dead_link'
                                ? lang === 'vi'
                                  ? '✕ Đường dẫn không mở được'
                                  : '✕ Broken link'
                                : lang === 'vi'
                                  ? '✕ Đường dẫn không hợp lệ'
                                  : '✕ Invalid URL'}
                    </span>
                  </div>
                </div>
              );
            })()}
          </div>

          {verdict && (
            <>
              <div>
                <label className="text-[11px] font-semibold text-slate-500 dark:text-slate-400 uppercase tracking-wider">
                  {t('inspector.whatWeFound')}
                </label>
                <p className="mt-1 text-sm text-slate-700 dark:text-slate-300 leading-relaxed">
                  {sanitizeReasoningForDisplay(getVerdictExplanation(verdict, lang), lang)}
                </p>
              </div>

              {verdict.label !== 'suspected_hallucination' &&
                verdict.label !== 'unresolved' && (
                  <div>
                    <label className="text-[11px] font-semibold text-slate-500 dark:text-slate-400 uppercase tracking-wider">
                      {verdict.label === 'metadata_error'
                        ? lang === 'vi'
                          ? 'Độ khớp đối chiếu'
                          : 'Match Certainty'
                        : t('inspector.confidence')}
                    </label>
                    <div className="mt-2 flex items-center gap-3">
                      <Progress
                        value={verdict.confidence * 100}
                        className="flex-1 h-2"
                        indicatorClassName={
                          verdict.label === 'metadata_error'
                            ? 'bg-amber-500 dark:bg-amber-400'
                            : verdict.confidence >= 0.8
                              ? 'bg-emerald-500'
                              : verdict.confidence >= 0.5
                                ? 'bg-amber-500'
                                : 'bg-red-500'
                        }
                      />
                      <span className="text-xs font-mono tabular-nums font-semibold text-slate-700 dark:text-slate-300">
                        {(verdict.confidence * 100).toFixed(0)}%
                      </span>
                    </div>
                  </div>
                )}

              {(() => {
                const f = verdict.features as
                  | (NonNullable<Verdict['features']> & {
                      cross_lingual_bridged_concepts?: string[];
                      cross_lingual_alignment?: boolean | number;
                    })
                  | undefined;
                if (!f) return null;
                const hasAnyTitleSim =
                  f.title_sim_fuzzy !== undefined ||
                  f.title_sim_semantic !== undefined ||
                  f.cross_lingual_title_sim !== undefined;
                const bestTitleSim = hasAnyTitleSim
                  ? Math.max(
                      f.title_sim_fuzzy ?? 0,
                      f.title_sim_semantic ?? 0,
                      f.cross_lingual_title_sim ?? 0,
                    )
                  : 0;
                const bridgedConcepts = filterValidBridgedConcepts(
                  f.cross_lingual_bridged_concepts?.length
                    ? f.cross_lingual_bridged_concepts
                    : f.bridged_concepts,
                );
                const isCrossLingual =
                  bridgedConcepts.length > 0 ||
                  Boolean(f.cross_lingual_detected) ||
                  Boolean(f.cross_lingual_alignment) ||
                  Boolean(f.cross_lingual_title_detected) ||
                  (f.cross_lingual_title_sim ?? 0) >= 0.5 ||
                  (verdict.triggered_rules ?? []).some(
                    (r) =>
                      r === 'R-CROSS-LINGUAL-ALIGNMENT' ||
                      r === 'R-CROSS-LINGUAL-TITLE-MATCH',
                  );
                const alignScore = f.content_alignment_score ?? 0;
                if (
                  alignScore <= 0 &&
                  !f.best_evidence_sentence &&
                  !isCrossLingual
                ) {
                  return null;
                }
                const displayScore =
                  alignScore > 0 ? alignScore : bestTitleSim;
                return (
                  <div className="rounded-xl border border-indigo-200/80 dark:border-indigo-900/70 bg-indigo-50/40 dark:bg-indigo-950/25 p-3.5 space-y-2.5">
                    <div className="flex items-center justify-between gap-2 flex-wrap">
                      <span className="inline-flex items-center gap-1.5 text-[11px] font-bold text-indigo-900 dark:text-indigo-200 uppercase tracking-wider">
                        <FileText className="h-3.5 w-3.5 text-indigo-600 dark:text-indigo-400" />
                        {t('inspector.neuralSemanticMatch')}
                      </span>
                      <div className="flex items-center gap-1.5 flex-wrap">
                        {f.citation_intent && (
                          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-semibold bg-indigo-100/90 text-indigo-700 dark:bg-indigo-900/80 dark:text-indigo-300">
                            <Sparkles className="h-2.5 w-2.5" />
                            {formatIntentLabel(f.citation_intent, lang)}
                          </span>
                        )}
                        {f.stance_label && (
                          <span className="inline-flex items-center px-2 py-0.5 rounded text-[10px] font-semibold bg-emerald-100/80 text-emerald-700 dark:bg-emerald-900/70 dark:text-emerald-300">
                            {formatStanceLabel(f.stance_label, lang)}
                          </span>
                        )}
                        {isCrossLingual && (
                          <span
                            data-testid="inspector-cross-lingual-pill"
                            className="inline-flex items-center px-2 py-0.5 rounded text-[10px] font-semibold bg-teal-100/80 text-teal-800 dark:bg-teal-900/70 dark:text-teal-300"
                          >
                            {lang === 'vi' ? 'Khớp bản gốc tiếng Anh' : 'VI ↔ EN Match'}
                            {bestTitleSim > 0 ? ` · ${Math.round(bestTitleSim * 100)}%` : ''}
                          </span>
                        )}
                        {displayScore > 0 && (
                          <span className="text-[11px] font-mono tabular-nums font-bold text-indigo-700 dark:text-indigo-300">
                            {Math.round(displayScore * 100)}%
                          </span>
                        )}
                      </div>
                    </div>

                    {bridgedConcepts.length > 0 && (
                      <div className="flex flex-wrap gap-1">
                        {bridgedConcepts.slice(0, 5).map((bc, bIdx) => (
                          <span
                            key={`${bc}-${bIdx}`}
                            className="inline-flex items-center px-1.5 py-0.5 rounded bg-teal-50 dark:bg-teal-950/60 border border-teal-200/80 dark:border-teal-800 text-[10px] font-medium text-teal-800 dark:text-teal-300"
                          >
                            {bc}
                          </span>
                        ))}
                      </div>
                    )}

                    {f.best_evidence_sentence && (
                      <div className="rounded-lg bg-white/90 dark:bg-slate-900/90 border border-slate-200/80 dark:border-slate-800 p-2.5">
                        <span className="block text-[10px] font-semibold uppercase tracking-wider text-emerald-700 dark:text-emerald-400 mb-1">
                          {t('inspector.matchedAbstractEvidence')}
                        </span>
                        <p className="text-xs font-serif text-slate-700 dark:text-slate-300 leading-relaxed">
                          “{f.best_evidence_sentence}”
                        </p>
                      </div>
                    )}
                  </div>
                );
              })()}

              {verdict.mismatched_fields.length > 0 && (
                <div>
                  <label className="text-[11px] font-semibold text-slate-500 dark:text-slate-400 uppercase tracking-wider">
                    {t('inspector.mismatchedFields')}
                  </label>
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {verdict.mismatched_fields.map((field) => (
                      <Badge
                        key={field}
                        variant="metadata_error"
                        className="px-2 py-0.5 rounded text-xs"
                      >
                        {getFieldDisplayName(field, lang).replace(/^the\s+/i, '')}
                      </Badge>
                    ))}
                  </div>
                </div>
              )}

              {verdict.triggered_rules.length > 0 && (
                <div>
                  <label className="text-[11px] font-semibold text-slate-500 dark:text-slate-400 uppercase tracking-wider">
                    {lang === 'vi' ? 'Tiêu chí kiểm tra' : 'Verification Checks'}
                  </label>
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {verdict.triggered_rules.map((rule) => (
                      <Badge
                        key={rule}
                        variant="outline"
                        className="px-2.5 py-0.5 bg-indigo-50/70 dark:bg-indigo-950/60 text-indigo-800 dark:text-indigo-200 border-indigo-200 dark:border-indigo-800 rounded text-xs font-medium"
                      >
                        {getRuleDisplayName(rule, lang)}
                      </Badge>
                    ))}
                  </div>
                </div>
              )}
            </>
          )}

          <div className="pt-4 border-t border-slate-200 dark:border-slate-800 flex items-center justify-between">
            {onSelectVerdictInCitations ? (
              <button
                type="button"
                onClick={() => {
                  onSelectVerdictInCitations(citation.id);
                  onClose();
                }}
                className="inline-flex items-center gap-1.5 text-xs font-semibold text-indigo-600 dark:text-indigo-400 hover:underline cursor-pointer"
              >
                <ExternalLink className="h-3.5 w-3.5" />
                {t('inspector.viewFullReport')}
              </button>
            ) : (
              <Link
                to={`/verification/report/${essayId}?citation=${encodeURIComponent(citation.id)}`}
                className="inline-flex items-center gap-1.5 text-xs font-semibold text-indigo-600 dark:text-indigo-400 hover:underline"
              >
                <ExternalLink className="h-3.5 w-3.5" />
                {t('inspector.viewFullReport')}
              </Link>
            )}
            <button
              type="button"
              onClick={onClose}
              className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 hover:bg-slate-200 dark:hover:bg-slate-700 transition-colors cursor-pointer"
            >
              {t('inspector.close')}
            </button>
          </div>
        </div>
      </div>
    </div>,
    document.body,
  );
}

export function DocumentInspectorWorkspace({
  essayId,
  report,
  embedded = false,
  onSelectVerdictInCitations,
}: {
  essayId: string;
  report: AnalysisReport;
  embedded?: boolean;
  onSelectVerdictInCitations?: (citationId: string) => void;
}) {
  const { t, i18n } = useTranslation();
  const lang: 'vi' | 'en' = i18n.language?.startsWith('vi') ? 'vi' : 'en';
  const isDocx = isDocxFilename(report.filename);

  const [activeCitationId, setActiveCitationId] = useState<string | null>(null);
  const [selectedCitation, setSelectedCitation] = useState<InlineCitation | null>(null);
  const [selectedVerdict, setSelectedVerdict] = useState<Verdict | null>(null);
  const [filterLabel, setFilterLabel] = useState<string>('all');
  const [searchQuery, setSearchQuery] = useState<string>('');
  const [docViewMode, setDocViewMode] = useState<'stream' | 'pdf'>('stream');
  const [mobilePane, setMobilePane] = useState<'document' | 'citations'>('document');
  const [previewPage, setPreviewPage] = useState<number>(1);
  const [previewHighlight, setPreviewHighlight] = useState<string>('');
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [previewLoading, setPreviewLoading] = useState<boolean>(false);
  const [previewZoom, setPreviewZoom] = useState<100 | 150>(100);
  const [lightboxOpen, setLightboxOpen] = useState<boolean>(false);

  const streamItemNodesRef = useRef<Map<string, HTMLElement>>(new Map());
  const listItemNodesRef = useRef<Map<string, HTMLElement>>(new Map());

  const numericId = essayId ? parseInt(essayId, 10) : report.essay_id;
  const totalPages = Math.max(1, report.num_pages || 1);
  const { containerRef: viewModePillRef, pillStyle: viewModePill } =
    useSlidingPill<HTMLDivElement>(`${docViewMode}-${i18n.language}`);

  const inlineCitations = useMemo(
    () =>
      buildInlineCitations(
        report.verdicts,
        report.extracted_citations,
        report.references,
      ),
    [report.verdicts, report.extracted_citations, report.references],
  );

  const referenceStartPage = useMemo(() => {
    const pages = (report.references ?? [])
      .map((r) => r.page_num)
      .filter((p): p is number => typeof p === 'number' && p > 0);
    return pages.length > 0 ? Math.min(...pages) : undefined;
  }, [report.references]);

  // Single-definition buckets: NEVER merge resource into verified (BUG-02)
  const filteredCitations = useMemo(() => {
    return inlineCitations.filter((c) => {
      if (filterLabel !== 'all' && c.label !== filterLabel) return false;
      if (searchQuery.trim()) {
        const matchRaw = matchesVietnameseSearch(c.raw, searchQuery);
        const matchContext = matchesVietnameseSearch(c.context, searchQuery);
        const matchMarker = matchesVietnameseSearch(c.markerLabel, searchQuery);
        const matchInText = matchesVietnameseSearch(c.inTextMarker, searchQuery);
        if (!matchRaw && !matchContext && !matchMarker && !matchInText) {
          return false;
        }
      }
      return true;
    });
  }, [inlineCitations, filterLabel, searchQuery]);

  const activeCitation = useMemo(
    () => inlineCitations.find((c) => c.id === activeCitationId) ?? null,
    [inlineCitations, activeCitationId],
  );

  const resetKey = `${filterLabel}|${searchQuery}`;

  const streamWindow = useWindowedList<HTMLDivElement>({
    count: filteredCitations.length,
    estimateItemHeight: 118,
    overscan: 4,
    fallbackViewportHeight: 540,
    virtualizeThreshold: 24,
    resetKey,
  });

  const listWindow = useWindowedList<HTMLDivElement>({
    count: filteredCitations.length,
    estimateItemHeight: 108,
    overscan: 4,
    fallbackViewportHeight: 540,
    virtualizeThreshold: 24,
    resetKey,
  });

  const syncStreamToCitation = useCallback(
    (citationId: string, filteredIdx: number) => {
      streamWindow.scrollToIndex(filteredIdx, 'smooth');
      const node = streamItemNodesRef.current.get(citationId);
      if (node && typeof node.scrollIntoView === 'function') {
        node.scrollIntoView({ behavior: 'smooth', block: 'center' });
      }
    },
    [streamWindow],
  );

  const syncListToCitation = useCallback(
    (citationId: string, filteredIdx: number) => {
      listWindow.scrollToIndex(filteredIdx, 'smooth');
      const node = listItemNodesRef.current.get(citationId);
      if (node && typeof node.scrollIntoView === 'function') {
        node.scrollIntoView({ behavior: 'smooth', block: 'center' });
      }
    },
    [listWindow],
  );

  const handleChangePreviewPage = useCallback(
    (nextPage: number) => {
      const clamped = Math.max(1, Math.min(totalPages, nextPage));
      setPreviewPage(clamped);
      if (activeCitation) {
        setPreviewHighlight(
          resolvePdfHighlightQuery(activeCitation, clamped, referenceStartPage),
        );
      }
    },
    [totalPages, activeCitation, referenceStartPage],
  );

  useEffect(() => {
    if (selectedCitation) {
      const verdict = report.verdicts.find(
        (v) => v.citation_id === selectedCitation.id,
      );
      setSelectedVerdict(verdict || null);
      setActiveCitationId(selectedCitation.id);
      const targetPage = selectedCitation.page > 0 ? selectedCitation.page : 1;
      setPreviewPage(targetPage);
      setPreviewHighlight(
        resolvePdfHighlightQuery(selectedCitation, targetPage, referenceStartPage),
      );
    }
  }, [selectedCitation, report, referenceStartPage]);

  useEffect(() => {
    if (docViewMode !== 'pdf' || !numericId || Number.isNaN(numericId)) return;
    let active = true;
    let currentObjUrl: string | null = null;
    setPreviewLoading(true);
    api
      .fetchEssayPagePreviewUrl(numericId, previewPage, previewHighlight || undefined)
      .then((url) => {
        if (active) {
          currentObjUrl = url;
          setPreviewUrl(url);
        } else if (typeof window.URL?.revokeObjectURL === 'function') {
          window.URL.revokeObjectURL(url);
        }
      })
      .catch(() => {
        if (active) setPreviewUrl(null);
      })
      .finally(() => {
        if (active) setPreviewLoading(false);
      });
    return () => {
      active = false;
      if (currentObjUrl && typeof window.URL?.revokeObjectURL === 'function') {
        window.URL.revokeObjectURL(currentObjUrl);
      }
    };
  }, [docViewMode, numericId, previewPage, previewHighlight]);

  const statusCounts = useMemo(
    () => ({
      verified: inlineCitations.filter((c) => c.label === 'verified').length,
      metadata_error: inlineCitations.filter((c) => c.label === 'metadata_error').length,
      suspected_hallucination: inlineCitations.filter(
        (c) => c.label === 'suspected_hallucination',
      ).length,
      unresolved: inlineCitations.filter((c) => c.label === 'unresolved').length,
      ...(inlineCitations.some((c) => c.label === 'resource')
        ? { resource: inlineCitations.filter((c) => c.label === 'resource').length }
        : {}),
    }),
    [inlineCitations],
  );

  const visibleStatusEntries = useMemo(
    () =>
      Object.entries(statusCounts).filter(
        ([label, count]) => count > 0 || filterLabel === label,
      ),
    [statusCounts, filterLabel],
  );

  const statusLabelByKey: Record<string, string> = {
    verified: getVerdictDisplay('verified', lang).label,
    metadata_error: getVerdictDisplay('metadata_error', lang).label,
    suspected_hallucination: getVerdictDisplay('suspected_hallucination', lang).label,
    unresolved: getVerdictDisplay('unresolved', lang).label,
    resource: getVerdictDisplay('resource', lang).label,
  };

  return (
    <div
      className={`${embedded ? 'space-y-4' : 'space-y-6'} scroll-mt-16`}
      style={{ scrollPaddingTop: '4rem' }}
    >
      {!embedded && (
        <div
          className={`grid grid-cols-2 ${'resource' in statusCounts ? 'sm:grid-cols-5' : 'sm:grid-cols-4'} gap-4`}
        >
          <Card className="p-4 rounded-2xl bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 shadow-sm">
            <div className="flex items-center justify-between mb-1.5">
              <div className="flex items-center gap-2">
                <div className="w-3 h-1 rounded-full bg-emerald-500" />
                <span className="text-xs font-medium text-emerald-700 dark:text-emerald-400">
                  {statusLabelByKey.verified}
                </span>
              </div>
            </div>
            <p className="text-2xl font-bold font-mono tabular-nums text-emerald-700 dark:text-emerald-400">
              {statusCounts.verified}
            </p>
          </Card>

          <Card className="p-4 rounded-2xl bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 shadow-sm">
            <div className="flex items-center justify-between mb-1.5">
              <div className="flex items-center gap-2">
                <div className="w-3 h-1 rounded-full bg-amber-500" />
                <span className="text-xs font-medium text-amber-800 dark:text-amber-400">
                  {statusLabelByKey.metadata_error}
                </span>
              </div>
            </div>
            <p className="text-2xl font-bold font-mono tabular-nums text-amber-800 dark:text-amber-400">
              {statusCounts.metadata_error}
            </p>
          </Card>

          <Card className="p-4 rounded-2xl bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 shadow-sm">
            <div className="flex items-center justify-between mb-1.5">
              <div className="flex items-center gap-2">
                <div className="w-3 h-1 rounded-full bg-red-500" />
                <span className="text-xs font-medium text-red-700 dark:text-red-400">
                  {statusLabelByKey.suspected_hallucination}
                </span>
              </div>
            </div>
            <p className="text-2xl font-bold font-mono tabular-nums text-red-700 dark:text-red-400">
              {statusCounts.suspected_hallucination}
            </p>
          </Card>

          <Card className="p-4 rounded-2xl bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 shadow-sm">
            <div className="flex items-center justify-between mb-1.5">
              <div className="flex items-center gap-2">
                <div className="w-3 h-1 rounded-full bg-slate-400" />
                <span className="text-xs font-medium text-slate-700 dark:text-slate-300">
                  {statusLabelByKey.unresolved}
                </span>
              </div>
            </div>
            <p className="text-2xl font-bold font-mono tabular-nums text-slate-700 dark:text-slate-200">
              {statusCounts.unresolved}
            </p>
          </Card>

          {'resource' in statusCounts && (
            <Card className="p-4 rounded-2xl bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 shadow-sm">
              <div className="flex items-center justify-between mb-1.5">
                <div className="flex items-center gap-2">
                  <div className="w-3 h-1 rounded-full bg-violet-500" />
                  <span className="text-xs font-medium text-violet-700 dark:text-violet-400">
                    {statusLabelByKey.resource}
                  </span>
                </div>
              </div>
              <p className="text-2xl font-bold font-mono tabular-nums text-violet-700 dark:text-violet-400">
                {statusCounts.resource}
              </p>
            </Card>
          )}
        </div>
      )}

      {/* Main Document Context Container */}
      <div className="rounded-2xl border border-slate-200/90 dark:border-slate-800 bg-white dark:bg-slate-900 shadow-sm overflow-hidden">
        {/* Top Search & Filter Bar */}
        <div className="flex flex-col gap-3 px-4 py-3 bg-slate-50/90 dark:bg-slate-900/90 border-b border-slate-200/80 dark:border-slate-800">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2 text-xs font-medium text-slate-600 dark:text-slate-300">
              <BookOpen className="h-4 w-4 text-indigo-600 dark:text-indigo-400 shrink-0" />
              <span>
                {embedded
                  ? t('inspector.summaryBar', {
                      pages: report.num_pages,
                      citations: inlineCitations.length,
                    })
                  : lang === 'vi'
                    ? 'Trích dẫn trong ngữ cảnh văn bản'
                    : 'Inline Citations in Context'}
              </span>
            </div>

            {/* Instant Search Input ([SUBPAGE-13]) */}
            <div className="relative w-full sm:w-72">
              <Search
                className="h-3.5 w-3.5 text-slate-500 dark:text-slate-400 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
                aria-hidden="true"
              />
              <input
                type="search"
                data-testid="inspector-search-input"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                aria-label={
                  lang === 'vi'
                    ? 'Tìm kiếm trích dẫn trong tài liệu'
                    : 'Search citations in document'
                }
                placeholder={
                  lang === 'vi'
                    ? 'Tìm tác giả, đoạn văn, [#]...'
                    : 'Search author, passage, [#]...'
                }
                className="w-full h-9 pl-8 pr-8 rounded-xl text-xs bg-white dark:bg-slate-950 border border-slate-300 dark:border-slate-700 text-slate-900 dark:text-slate-100 placeholder:text-slate-500 dark:placeholder:text-slate-400 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring"
              />
              {searchQuery && (
                <button
                  type="button"
                  onClick={() => setSearchQuery('')}
                  aria-label={lang === 'vi' ? 'Xóa tìm kiếm' : 'Clear search'}
                  className="absolute right-2 top-1/2 -translate-y-1/2 p-1 rounded text-slate-500 hover:text-slate-800 dark:text-slate-400 dark:hover:text-slate-100 cursor-pointer"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              )}
            </div>
          </div>

          {/* Filter controls — hide 0-count chips consistently ([SUBPAGE-14]) */}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-1.5">
              <Filter className="h-3.5 w-3.5 text-slate-500 dark:text-slate-400 mr-1" aria-hidden="true" />
              <button
                type="button"
                aria-pressed={filterLabel === 'all'}
                onClick={() => setFilterLabel('all')}
                className={`px-2.5 py-1 rounded-full text-xs font-semibold transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring ${
                  filterLabel === 'all'
                    ? 'bg-slate-900 text-white dark:bg-white dark:text-slate-900 shadow-sm'
                    : 'bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 hover:border-slate-300'
                }`}
              >
                {t('inspector.filterAll')} ({inlineCitations.length})
              </button>
              {visibleStatusEntries.map(([label, count]) => (
                <button
                  key={label}
                  type="button"
                  aria-pressed={filterLabel === label}
                  onClick={() => setFilterLabel(label)}
                  className={`px-2.5 py-1 rounded-full text-xs font-semibold transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring ${
                    filterLabel === label
                      ? 'bg-slate-900 text-white dark:bg-white dark:text-slate-900 shadow-sm'
                      : 'bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 hover:border-slate-300'
                  }`}
                >
                  {statusLabelByKey[label] ?? label.replace(/_/g, ' ')} ({count})
                </button>
              ))}
            </div>

            {/* Mobile (< lg) Clean 2-Segment Switcher — Document / Citations (no sticky mini-PDF strip, per #68) */}
            <div
              data-testid="inspector-mobile-switcher"
              role="group"
              aria-label={lang === 'vi' ? 'Chuyển khung xem trên di động' : 'Switch mobile pane'}
              className="lg:hidden inline-flex items-center p-0.5 rounded-xl bg-slate-200/80 dark:bg-slate-800 border border-slate-300/80 dark:border-slate-700 w-full sm:w-auto"
            >
              <button
                type="button"
                data-testid="mobile-pane-document"
                aria-pressed={mobilePane === 'document'}
                onClick={() => setMobilePane('document')}
                className={`flex-1 sm:flex-initial min-h-[40px] px-3.5 py-1.5 rounded-lg text-xs font-semibold transition-colors cursor-pointer ${
                  mobilePane === 'document'
                    ? 'bg-white dark:bg-slate-900 text-slate-900 dark:text-white shadow-sm'
                    : 'text-slate-600 dark:text-slate-300'
                }`}
              >
                {lang === 'vi' ? 'Tài liệu' : 'Document'}
              </button>
              <button
                type="button"
                data-testid="mobile-pane-citations"
                aria-pressed={mobilePane === 'citations'}
                onClick={() => setMobilePane('citations')}
                className={`flex-1 sm:flex-initial min-h-[40px] px-3.5 py-1.5 rounded-lg text-xs font-semibold transition-colors cursor-pointer ${
                  mobilePane === 'citations'
                    ? 'bg-white dark:bg-slate-900 text-slate-900 dark:text-white shadow-sm'
                    : 'text-slate-600 dark:text-slate-300'
                }`}
              >
                {lang === 'vi'
                  ? `Trích dẫn (${filteredCitations.length})`
                  : `Citations (${filteredCitations.length})`}
              </button>
            </div>
          </div>
        </div>

        {/* Dual-Pane Document & Citation List View */}
        <div className="grid grid-cols-1 lg:grid-cols-12 divide-y lg:divide-y-0 lg:divide-x divide-slate-200/80 dark:divide-slate-800">
          {/* Document panel */}
          <div
            className={`citra-cq-doc-left lg:col-span-7 min-w-0 p-4 sm:p-6 scroll-mt-16 ${
              mobilePane === 'document' ? 'block' : 'hidden lg:block'
            }`}
          >
            <div className="flex flex-wrap items-center justify-between gap-2 mb-3 pb-3 border-b border-slate-100 dark:border-slate-800/80">
              <div className="flex items-center gap-2">
                <FileText className="h-4 w-4 text-indigo-600 dark:text-indigo-400" />
                <h2 className="font-sans text-base font-semibold text-slate-900 dark:text-slate-100">
                  {t('inspector.documentView')}
                </h2>
              </div>

              <div className="flex items-center gap-2">
                <div
                  ref={viewModePillRef}
                  role="group"
                  aria-label={t('inspector.previewModeAria')}
                  className="t-tabs relative inline-flex items-center p-0.5 rounded-lg bg-slate-100 dark:bg-slate-800 border border-slate-200/80 dark:border-slate-700"
                >
                  <span
                    aria-hidden="true"
                    style={{
                      width: `${viewModePill.width}px`,
                      height: `${viewModePill.height}px`,
                      transform: `translate3d(${viewModePill.left}px, ${viewModePill.top}px, 0)`,
                      opacity: viewModePill.ready ? 1 : 0,
                      transition: viewModePill.animate ? undefined : 'none',
                    }}
                    className="t-tabs-pill rounded-md bg-white dark:bg-slate-900 shadow-sm"
                  />
                  <button
                    type="button"
                    data-testid="toggle-stream-view"
                    data-pill-active={docViewMode === 'stream' ? 'true' : 'false'}
                    aria-pressed={docViewMode === 'stream'}
                    onClick={() => setDocViewMode('stream')}
                    className={`t-tab px-2.5 py-1.5 sm:py-1 rounded-md text-[11px] font-semibold transition-colors cursor-pointer ${
                      docViewMode === 'stream'
                        ? viewModePill.ready
                          ? 'text-indigo-600 dark:text-indigo-400'
                          : 'bg-white dark:bg-slate-900 text-indigo-600 dark:text-indigo-400 shadow-sm'
                        : 'text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white'
                    }`}
                  >
                    {lang === 'vi' ? 'Đoạn văn trích dẫn' : 'In-Text Citations'}
                  </button>
                  <button
                    type="button"
                    data-testid="toggle-pdf-page-preview"
                    data-pill-active={docViewMode === 'pdf' ? 'true' : 'false'}
                    aria-pressed={docViewMode === 'pdf'}
                    onClick={() => setDocViewMode('pdf')}
                    className={`t-tab inline-flex items-center gap-1 px-2.5 py-1.5 sm:py-1 rounded-md text-[11px] font-semibold transition-colors cursor-pointer ${
                      docViewMode === 'pdf'
                        ? viewModePill.ready
                          ? 'text-indigo-600 dark:text-indigo-400'
                          : 'bg-white dark:bg-slate-900 text-indigo-600 dark:text-indigo-400 shadow-sm'
                        : 'text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white'
                    }`}
                  >
                    <Eye className="h-3 w-3 text-indigo-500" />
                    <span>
                      {isDocx
                        ? lang === 'vi'
                          ? 'Xem trước trang tài liệu'
                          : 'Document Page Preview'
                        : t('inspector.pdfPagePreview')}
                    </span>
                  </button>
                </div>
              </div>
            </div>

            {/* Color-Coded Highlight Legend (BUG-45) */}
            <div
              data-testid="inspector-highlight-legend"
              className="flex flex-wrap items-center gap-x-3.5 gap-y-1 text-[11px] text-slate-600 dark:text-slate-400 mb-3 px-1"
            >
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-full bg-emerald-500 inline-block" />
                {statusLabelByKey.verified}
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-full bg-amber-500 inline-block" />
                {statusLabelByKey.metadata_error}
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-full bg-red-500 inline-block" />
                {statusLabelByKey.suspected_hallucination}
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-full bg-violet-500 inline-block" />
                {statusLabelByKey.resource}
              </span>
            </div>

            <DirectionalStageSlide
              stageKey={docViewMode === 'stream' ? 0 : 1}
              distancePx={12}
            >
              {docViewMode === 'pdf' ? (
                <div className="space-y-3" data-testid="pdf-page-preview-pane">
                  {/* Page Switcher, Zoom & Lightbox Controls with Mobile Touch Targets ([RESP-09]) */}
                  <div className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200/80 dark:border-slate-800">
                    <div className="flex items-center gap-1.5 sm:gap-2">
                      <button
                        type="button"
                        data-testid="pdf-prev-page-btn"
                        disabled={previewPage <= 1}
                        onClick={() => handleChangePreviewPage(previewPage - 1)}
                        className="inline-flex items-center justify-center min-h-[40px] min-w-[40px] sm:min-h-[32px] sm:min-w-[32px] p-1 rounded-md bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 disabled:opacity-40 hover:border-indigo-400 transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring"
                        aria-label={t('inspector.prevPageAria')}
                      >
                        <ChevronLeft className="h-4 w-4 sm:h-3.5 sm:w-3.5" />
                      </button>
                      <span className="text-xs font-mono font-semibold text-slate-700 dark:text-slate-200 px-1">
                        {t('inspector.pageOf', {
                          current: previewPage,
                          total: totalPages,
                        })}
                      </span>
                      <button
                        type="button"
                        data-testid="pdf-next-page-btn"
                        disabled={previewPage >= totalPages}
                        onClick={() => handleChangePreviewPage(previewPage + 1)}
                        className="inline-flex items-center justify-center min-h-[40px] min-w-[40px] sm:min-h-[32px] sm:min-w-[32px] p-1 rounded-md bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 disabled:opacity-40 hover:border-indigo-400 transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring"
                        aria-label={t('inspector.nextPageAria')}
                      >
                        <ChevronRight className="h-4 w-4 sm:h-3.5 sm:w-3.5" />
                      </button>

                      {/* Zoom Toggle 100% / 150% + Lightbox Fullscreen */}
                      <button
                        type="button"
                        data-testid="pdf-zoom-toggle"
                        onClick={() => setPreviewZoom((z) => (z === 100 ? 150 : 100))}
                        className="inline-flex items-center justify-center gap-1 min-h-[40px] min-w-[40px] sm:min-h-[32px] sm:min-w-[32px] px-2.5 sm:px-2 py-1 rounded-md text-[11px] font-mono font-semibold bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 hover:border-indigo-400 transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring"
                        title={lang === 'vi' ? 'Thu phóng trang xem trước' : 'Toggle preview zoom'}
                      >
                        {previewZoom === 100 ? (
                          <ZoomIn className="h-3.5 w-3.5 sm:h-3 sm:w-3" />
                        ) : (
                          <ZoomOut className="h-3.5 w-3.5 sm:h-3 sm:w-3" />
                        )}
                        <span>{previewZoom}%</span>
                      </button>
                      {previewUrl && (
                        <button
                          type="button"
                          data-testid="pdf-lightbox-btn"
                          onClick={() => setLightboxOpen(true)}
                          className="inline-flex items-center justify-center gap-1 min-h-[40px] min-w-[40px] sm:min-h-[32px] sm:min-w-[32px] px-2.5 sm:px-2 py-1 rounded-md text-[11px] font-semibold bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 hover:border-indigo-400 transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring"
                          aria-label={lang === 'vi' ? 'Xem toàn màn hình' : 'Open fullscreen preview'}
                        >
                          <Maximize2 className="h-3.5 w-3.5 sm:h-3 sm:w-3" />
                          <span className="hidden sm:inline">
                            {lang === 'vi' ? 'Phóng to' : 'Expand'}
                          </span>
                        </button>
                      )}
                    </div>

                    {previewHighlight ? (
                      <div
                        data-testid="pdf-active-highlight-banner"
                        className="flex items-center gap-1.5 text-[11px] font-mono text-indigo-700 dark:text-indigo-300 bg-indigo-50/90 dark:bg-indigo-950/70 px-2.5 py-1 rounded-lg border border-indigo-200/80 dark:border-indigo-800 max-w-xs truncate"
                      >
                        <Sparkles className="h-3 w-3 shrink-0 text-amber-500" />
                        <span className="truncate">
                          {t('inspector.highlightPrefix', { text: previewHighlight })}
                        </span>
                      </div>
                    ) : (
                      <span className="text-[11px] text-slate-500 dark:text-slate-400">
                        <span className="lg:hidden">
                          {lang === 'vi'
                            ? 'Chuyển sang tab Trích dẫn để đánh dấu trên trang'
                            : 'Switch to Citations to highlight on page'}
                        </span>
                        <span className="hidden lg:inline">
                          {lang === 'vi'
                            ? 'Chọn trích dẫn bên phải để đánh dấu trên trang'
                            : 'Select a citation on the right to highlight on page'}
                        </span>
                      </span>
                    )}
                  </div>

                  {/* Rendered Page Image */}
                  <div className="relative rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-100/70 dark:bg-slate-950 min-h-[480px] max-h-[560px] overflow-auto flex items-start justify-center p-3">
                    {previewLoading ? (
                      <div className="flex flex-col items-center justify-center py-24 gap-2">
                        <Loader2 className="h-7 w-7 animate-spin text-indigo-600 dark:text-indigo-400" />
                        <span className="text-xs text-slate-500">
                          {lang === 'vi'
                            ? `Đang tải trang ${previewPage} và đánh dấu trích dẫn...`
                            : `Loading page ${previewPage} and highlighting citations...`}
                        </span>
                      </div>
                    ) : previewUrl ? (
                      <img
                        src={previewUrl}
                        alt={t('inspector.pageOf', {
                          current: previewPage,
                          total: totalPages,
                        })}
                        data-testid="pdf-page-preview-img"
                        style={{
                          width: previewZoom === 150 ? '150%' : '100%',
                          maxWidth: previewZoom === 150 ? 'none' : '100%',
                        }}
                        className="h-auto rounded-lg shadow-md border border-slate-200/90 dark:border-slate-800 bg-white transition-all"
                      />
                    ) : (
                      <div className="py-20 text-center text-xs text-slate-500">
                        {t('inspector.unableToRenderPreview')}
                      </div>
                    )}
                  </div>

                  {lightboxOpen && previewUrl && (
                    <PdfLightboxModal
                      previewUrl={previewUrl}
                      previewPage={previewPage}
                      totalPages={totalPages}
                      previewZoom={previewZoom}
                      onChangePage={handleChangePreviewPage}
                      onToggleZoom={() => setPreviewZoom((z) => (z === 100 ? 150 : 100))}
                      onClose={() => setLightboxOpen(false)}
                      lang={lang}
                    />
                  )}
                </div>
              ) : (
                <div className="prose prose-slate dark:prose-invert max-w-none">
                  <div
                    ref={streamWindow.containerRef}
                    onScroll={streamWindow.handleScroll}
                    data-testid="inspector-stream-list"
                    data-virtualized={streamWindow.isVirtualized ? 'true' : 'false'}
                    className="text-sm leading-relaxed max-h-[540px] overflow-y-auto pr-2"
                  >
                    {filteredCitations.length === 0 ? (
                      <p className="text-slate-500 dark:text-slate-400 italic py-8 text-center text-xs">
                        {t('inspector.noCitationsMatchFilter')}
                      </p>
                    ) : (
                      <div
                        className="space-y-4"
                        style={{
                          paddingTop: streamWindow.topSpacerHeight,
                          paddingBottom: streamWindow.bottomSpacerHeight,
                        }}
                      >
                        {streamWindow.visibleIndices.map((idx) => {
                          const citation = filteredCitations[idx];
                          const isFlaggedRed =
                            citation.label === 'suspected_hallucination' ||
                            citation.label === 'metadata_error';
                          const isActive = activeCitationId === citation.id;
                          const jumpToPageLabel =
                            lang === 'vi'
                              ? 'Nhấn để xem vị trí trích dẫn trên trang tài liệu'
                              : 'Click to jump to this citation on the document page';
                          return (
                            <div
                              key={citation.id}
                              ref={(el) => {
                                if (el) streamItemNodesRef.current.set(citation.id, el);
                                else streamItemNodesRef.current.delete(citation.id);
                              }}
                              data-testid={`stream-citation-card-${idx}`}
                              data-verdict-label={citation.label}
                              data-active={isActive ? 'true' : 'false'}
                              className={`group relative rounded-xl p-3.5 border transition-colors ${
                                isActive
                                  ? 'bg-indigo-50/70 dark:bg-indigo-950/35 border-indigo-400 dark:border-indigo-600 ring-1 ring-indigo-400/40'
                                  : 'bg-slate-50/60 dark:bg-slate-800/30 border-slate-200/70 dark:border-slate-800 hover:border-slate-300 dark:hover:border-slate-700'
                              }`}
                            >
                              <div className="flex items-start gap-3">
                                <button
                                  type="button"
                                  data-testid={`stream-jump-pdf-${idx}`}
                                  onClick={() => {
                                    const targetPage = citation.page || 1;
                                    setActiveCitationId(citation.id);
                                    setPreviewPage(targetPage);
                                    setPreviewHighlight(
                                      resolvePdfHighlightQuery(
                                        citation,
                                        targetPage,
                                        referenceStartPage,
                                      ),
                                    );
                                    setDocViewMode('pdf');
                                    syncListToCitation(citation.id, idx);
                                  }}
                                  aria-label={jumpToPageLabel}
                                  title={embedded ? undefined : jumpToPageLabel}
                                  className={`text-[11px] font-semibold tabular-nums hover:underline shrink-0 pt-0.5 select-none cursor-pointer whitespace-nowrap focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring rounded ${
                                    isFlaggedRed
                                      ? 'text-red-700 dark:text-red-400'
                                      : 'text-indigo-700 dark:text-indigo-400'
                                  }`}
                                >
                                  {(() => {
                                    const inner = citation.markerLabel.replace(/^\[|\]$/g, '');
                                    return lang === 'vi'
                                      ? `Trang ${citation.page} · #${inner}`
                                      : `Page ${citation.page} · #${inner}`;
                                  })()}
                                </button>
                                <div className="flex-1 min-w-0 space-y-2">
                                  <p className="m-0 text-slate-700 dark:text-slate-300 font-serif leading-relaxed break-words [overflow-wrap:anywhere]">
                                    {citation.context ? (
                                      <ContextWithHighlight
                                        context={citation.context}
                                        citation={citation}
                                        onClickHighlight={() => {
                                          setActiveCitationId(citation.id);
                                          syncListToCitation(citation.id, idx);
                                        }}
                                      />
                                    ) : (
                                      <span className="text-slate-500 dark:text-slate-400 italic font-sans text-xs">
                                        {lang === 'vi'
                                          ? 'Chưa tìm thấy câu văn chứa trích dẫn này trong phần nội dung.'
                                          : 'No surrounding sentence found in the body text.'}
                                      </span>
                                    )}
                                  </p>
                                  <div className="flex items-center gap-2 flex-wrap">
                                    <InlineCitationMarker
                                      citation={citation}
                                      onClick={() => {
                                        setActiveCitationId(citation.id);
                                        setSelectedCitation(citation);
                                        syncListToCitation(citation.id, idx);
                                      }}
                                    />
                                  </div>
                                </div>
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </div>
                </div>
              )}
            </DirectionalStageSlide>
          </div>

          {/* Citation list panel */}
          <div
            className={`citra-cq-doc-right lg:col-span-5 min-w-0 p-4 sm:p-6 bg-slate-50/30 dark:bg-slate-900/40 scroll-mt-16 ${
              mobilePane === 'citations' ? 'block' : 'hidden lg:block'
            }`}
          >
            <div className="flex items-center justify-between mb-4 pb-3 border-b border-slate-100 dark:border-slate-800/80">
              <div className="flex items-center gap-2">
                <Quote className="h-4 w-4 text-indigo-600 dark:text-indigo-400" />
                <h2 className="font-sans text-base font-semibold text-slate-900 dark:text-slate-100">
                  {t('inspector.citationList')}
                </h2>
              </div>
              <span className="text-xs font-mono text-slate-600 dark:text-slate-400">
                {t('inspector.citationsCount', { count: filteredCitations.length })}
              </span>
            </div>

            <div
              ref={listWindow.containerRef}
              onScroll={listWindow.handleScroll}
              data-testid="inspector-citation-list"
              data-virtualized={listWindow.isVirtualized ? 'true' : 'false'}
              className="max-h-[540px] overflow-y-auto pr-1"
            >
              {filteredCitations.length === 0 ? (
                <p className="text-slate-500 dark:text-slate-400 italic py-8 text-center text-xs">
                  {t('inspector.noCitationsMatchFilter')}
                </p>
              ) : (
                <div
                  className="space-y-2.5"
                  style={{
                    paddingTop: listWindow.topSpacerHeight,
                    paddingBottom: listWindow.bottomSpacerHeight,
                  }}
                >
                  {listWindow.visibleIndices.map((index) => {
                    const citation = filteredCitations[index];
                    const status = getInlineStatusBadge(citation.label, lang);
                    const isFlaggedRed =
                      citation.label === 'suspected_hallucination' ||
                      citation.label === 'metadata_error';
                    const isSelected =
                      activeCitationId === citation.id ||
                      selectedCitation?.id === citation.id;
                    return (
                      <button
                        key={citation.id}
                        ref={(el) => {
                          if (el) listItemNodesRef.current.set(citation.id, el);
                          else listItemNodesRef.current.delete(citation.id);
                        }}
                        type="button"
                        data-testid={`page-citation-item-${index}`}
                        data-verdict-label={citation.label}
                        data-selected={isSelected ? 'true' : 'false'}
                        onClick={() => {
                          const targetPage = citation.page || 1;
                          setActiveCitationId(citation.id);
                          setPreviewPage(targetPage);
                          setPreviewHighlight(
                            resolvePdfHighlightQuery(
                              citation,
                              targetPage,
                              referenceStartPage,
                            ),
                          );
                          if (docViewMode === 'pdf') {
                            setMobilePane('document');
                          } else {
                            syncStreamToCitation(citation.id, index);
                            setSelectedCitation(citation);
                          }
                        }}
                        className={`w-full text-left p-3.5 rounded-xl border transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring ${
                          isSelected
                            ? 'bg-indigo-50/90 dark:bg-indigo-950/60 border-indigo-400 dark:border-indigo-600 shadow-sm'
                            : 'bg-white dark:bg-slate-900 border-slate-200/80 dark:border-slate-800 hover:border-indigo-300 dark:hover:border-indigo-700'
                        }`}
                      >
                        <div className="flex items-start gap-3">
                          <span
                            className={`text-xs font-mono font-bold shrink-0 pt-0.5 ${
                              isFlaggedRed
                                ? 'text-red-700 dark:text-red-400'
                                : 'text-slate-500 dark:text-slate-400'
                            }`}
                          >
                            {citation.markerLabel}
                          </span>
                          <div className="flex-1 min-w-0">
                            <p
                              className={`text-sm font-serif line-clamp-2 break-words [overflow-wrap:anywhere] ${
                                isFlaggedRed
                                  ? 'text-red-700 dark:text-red-400 font-medium'
                                  : 'text-slate-800 dark:text-slate-200'
                              }`}
                            >
                              {citation.raw
                                .replace(/^\s*\[\s*\d+[a-z]?\s*\]\s*/i, '')
                                .replace(/^\s*\([a-z]\)\s*/i, '')}
                            </p>
                            <div className="flex items-center gap-2 mt-2 flex-wrap">
                              <span
                                className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-medium ${status.bg}`}
                              >
                                {status.icon}
                                {status.label}
                              </span>
                              <MappingStatusBadge
                                status={citation.mapping_status}
                                size="sm"
                              />
                              {citation.isCrossLingual && (
                                <span
                                  data-testid={`inspector-list-cross-lingual-${index}`}
                                  className="inline-flex items-center px-2 py-0.5 rounded-md text-[10px] font-semibold bg-teal-50 dark:bg-teal-950/70 text-teal-800 dark:text-teal-300 border border-teal-200/80 dark:border-teal-800"
                                >
                                  {lang === 'vi' ? 'Khớp bản gốc tiếng Anh' : 'VI ↔ EN Match'}
                                  {citation.crossLingualSim && citation.crossLingualSim > 0
                                    ? ` · ${Math.round(citation.crossLingualSim * 100)}%`
                                    : ''}
                                </span>
                              )}
                              {citation.alignmentScore !== undefined &&
                                citation.alignmentScore > 0 && (
                                  <span
                                    title={
                                      lang === 'vi'
                                        ? 'Mức độ liên quan giữa câu trích dẫn trong bài và nội dung bài gốc'
                                        : 'How closely the cited sentence matches the original source content'
                                    }
                                    className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[10px] font-semibold bg-indigo-50 dark:bg-indigo-950/70 text-indigo-700 dark:text-indigo-300 border border-indigo-200/80 dark:border-indigo-800"
                                  >
                                    <FileText className="h-2.5 w-2.5 shrink-0" />
                                    {lang === 'vi'
                                      ? `Liên quan ngữ cảnh: ${Math.round(citation.alignmentScore * 100)}%`
                                      : `Context match: ${Math.round(citation.alignmentScore * 100)}%`}
                                    {citation.citationIntent
                                      ? ` · ${formatIntentLabel(citation.citationIntent, lang)}`
                                      : ''}
                                  </span>
                                )}
                            </div>
                          </div>
                        </div>
                      </button>
                    );
                  })}
                </div>
              )}
            </div>
          </div>
        </div>
      </div>

      {selectedCitation && (
        <CitationPopup
          essayId={essayId}
          citation={selectedCitation}
          verdict={selectedVerdict}
          onSelectVerdictInCitations={onSelectVerdictInCitations}
          onClose={() => {
            setSelectedCitation(null);
            setSelectedVerdict(null);
          }}
        />
      )}
    </div>
  );
}

/**
 * @internal Retained for standalone `DocumentInspectorPage` unit test coverage;
 * production route `/verification/report/:id/document` renders `EssayPage` + `DocumentInspectorWorkspace`.
 */
export function DocumentInspectorPage() {
  const { id } = useParams<{ id: string }>();
  const { t, i18n } = useTranslation();
  const isVi = Boolean(i18n.language?.startsWith('vi'));
  const lang: 'vi' | 'en' = isVi ? 'vi' : 'en';

  const numericId = id ? parseInt(id, 10) : null;
  const { report, error } = useEssayPolling(
    numericId !== null && !Number.isNaN(numericId) && numericId > 0 ? numericId : null,
    { errorMessage: t('inspector.loadError') },
  );

  if (error) {
    return (
      <div
        data-testid="inspector-error-card"
        className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-6 sm:p-8 shadow-sm max-w-2xl mx-auto my-8"
      >
        <div className="flex items-start gap-4">
          <div className="h-12 w-12 rounded-2xl bg-amber-50 dark:bg-amber-950/70 border border-amber-200 dark:border-amber-800 flex items-center justify-center shrink-0">
            <AlertCircle className="h-6 w-6 text-amber-700 dark:text-amber-400" />
          </div>
          <div className="space-y-3 flex-1 min-w-0">
            <h2 className="font-display text-lg font-bold text-slate-900 dark:text-slate-100">
              {isVi ? 'Không thể mở trình xem tài liệu' : 'Unable to Open Document Inspector'}
            </h2>
            <p className="text-sm text-slate-600 dark:text-slate-400 leading-relaxed break-words">
              {formatUserError(error, lang)}
            </p>
            <div className="pt-1">
              <Link
                to="/history"
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl text-xs font-semibold bg-primary hover:bg-primary/90 text-primary-foreground transition-colors"
              >
                <ArrowLeft className="h-4 w-4" />
                {isVi ? 'Về lịch sử báo cáo' : 'Back to History'}
              </Link>
            </div>
          </div>
        </div>
      </div>
    );
  }

  if (!report) {
    return (
      <div className="flex items-center justify-center py-16">
        <Loader2 className="h-8 w-8 text-indigo-600 dark:text-indigo-400 animate-spin" />
        <span className="ml-3 text-slate-600 dark:text-slate-300 font-mono text-sm">
          {t('common.loading')}
        </span>
      </div>
    );
  }

  const inlineCitationsCount = buildInlineCitations(
    report.verdicts,
    report.extracted_citations,
    report.references,
  ).length;

  return (
    <div className="space-y-4 pb-10">
      {/* Shared Report Header */}
      <EssayHeader
        essayId={report.essay_id}
        filename={report.filename}
        numPages={report.num_pages}
        numCitations={report.num_citations}
        numReferences={report.verdicts.length}
        styleName={formatCitationStyleLabel(report.style_profile?.style, lang)}
      />

      {/* Legacy Vietnamese Encoding (TCVN3/VNI) & Page-Selective OCR Recovery Diagnostics */}
      {(Boolean(report.document_diagnostics?.legacy_encoding_detected) ||
        (report.document_diagnostics?.ocr_pages_recovered?.length ?? 0) > 0) && (
        <div
          data-testid="inspector-doc-diagnostics-banner"
          className="flex flex-wrap items-center gap-2.5"
        >
          {report.document_diagnostics?.legacy_encoding_detected && (
            <div
              data-testid="legacy-encoding-diagnostic-pill"
              className="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl text-xs font-medium bg-indigo-50/90 dark:bg-indigo-950/60 border border-indigo-200 dark:border-indigo-800 text-indigo-800 dark:text-indigo-200"
            >
              <Sparkles className="h-3.5 w-3.5 text-indigo-600 dark:text-indigo-400 shrink-0" />
              <span>
                {isVi
                  ? 'Đã tự động sửa lỗi font tiếng Việt cũ để đọc chính xác nội dung'
                  : 'Automatically fixed legacy Vietnamese fonts so text could be read accurately'}
              </span>
            </div>
          )}
          {(report.document_diagnostics?.ocr_pages_recovered?.length ?? 0) > 0 && (
            <div
              data-testid="ocr-recovery-diagnostic-pill"
              className="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl text-xs font-medium bg-emerald-50/90 dark:bg-emerald-950/60 border border-emerald-200 dark:border-emerald-800 text-emerald-800 dark:text-emerald-200"
            >
              <CheckCircle className="h-3.5 w-3.5 text-emerald-700 dark:text-emerald-400 shrink-0" />
              <span>
                {isVi
                  ? `Đã tự động nhận diện chữ từ trang ảnh chụp (trang ${report.document_diagnostics!.ocr_pages_recovered!.join(', ')})`
                  : `Automatically extracted text from scanned image pages (pages ${report.document_diagnostics!.ocr_pages_recovered!.join(', ')})`}
              </span>
            </div>
          )}
        </div>
      )}

      {/* Shared Multi-Tab Diagnostic Navigation + Compact Score (BUG-19) */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <EssayActionBar essayId={id ?? ''} filename={report.filename} />
        <div className="flex flex-wrap items-center gap-2.5 text-xs text-slate-600 dark:text-slate-400">
          {report.cis && (
            <span
              data-testid="inspector-cis-pill"
              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-indigo-50 dark:bg-indigo-950/60 text-indigo-700 dark:text-indigo-300 border border-indigo-200/80 dark:border-indigo-800/80 font-semibold"
            >
              <span>{isVi ? 'Điểm trích dẫn:' : 'Citation Score:'}</span>
              <span className="font-mono tabular-nums">
                {report.cis.is_unscannable
                  ? isVi
                    ? 'N/A · Không thể quét'
                    : 'N/A · Not Scannable'
                  : formatCisScore(report.cis.score ?? 0)}
              </span>
            </span>
          )}
          <div className="flex items-center gap-2">
            <BookOpen className="h-4 w-4 text-indigo-600 dark:text-indigo-400" />
            <span>
              {t('inspector.summaryBar', {
                pages: report.num_pages,
                citations: inlineCitationsCount,
              })}
            </span>
          </div>
        </div>
      </div>

      {/* Non-Accusatory Academic Decision-Support Disclaimer (BUG-03) */}
      <DecisionSupportBanner variant="compact" lang={lang} />

      <DocumentInspectorWorkspace
        essayId={id ?? ''}
        report={report}
        embedded={false}
      />
    </div>
  );
}
