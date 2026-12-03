import { useMemo, useState } from 'react';
import { useParams, Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import {
  type AnalysisReport,
  type Verdict,
  type Citation,
  type CitationMappingStatus,
} from '@/api/client';
import { VerdictBadge } from '@/components/VerdictBadge';
import { getCitationMarkerLabel, isUrlResource } from '@/lib/verdictExplanation';
import { MappingStatusBadge } from '@/components/MappingStatusBadge';
import { DecisionSupportBanner } from '@/components/DecisionSupportBanner';
import {
  formatCisScore,
  formatCitationStyleLabel,
  formatUserError,
  getMappingStatusDisplay,
  normalizeMappingStatusKey,
} from '@/lib/academicTaxonomy';
import {
  matchesVietnameseSearch,
  selectReportIssueSummary,
} from '@/lib/reportSelectors';
import { useOrphanReport } from '@/hooks/useOrphanReport';
import { useWindowedList } from '@/hooks/useWindowedList';
import { EssayHeader } from './essay/EssayHeader';
import { EssayActionBar } from './essay/EssayActionBar';
import { DirectionalStageSlide, useSlidingPill } from '@/components/ui/transitions';
import {
  Loader2,
  AlertCircle,
  Link2Off,
  FileText,
  CheckCircle,
  HelpCircle,
  GitCompare,
  Copy,
  AlertTriangle,
  ArrowLeft,
  Search,
  X,
} from 'lucide-react';
import { Card } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';

/* ============================================================
   SourceLogic — Orphan Detection Page (L5)
   Bipartite Citation ↔ Bibliography Consistency Analyzer
   ============================================================ */

interface OrphanCitation {
  citation_id: string;
  citation_raw: string;
  label: string;
  mapping_status: CitationMappingStatus;
  triggered_rules?: string[];
  numeric_index?: number | null;
  sub_index?: string | null;
  composite_label?: string | null;
  reference_id?: string;
  citation_link?: Verdict['citation_link'];
  features?: Verdict['features'];
  bibliographyIndex: number;
  /** True for extracted in-text orphans not backed by a bibliography entry. */
  isInTextOnly?: boolean;
  /** 1-based page number where an in-text orphan appeared. */
  pageNum?: number | null;
  /** Optional sibling hint for duplicate_reference entries. */
  duplicateSiblingHint?: string | null;
}

interface UncitedReference {
  reference_id: string;
  verdict_citation_id?: string;
  raw_text: string;
  numeric_index?: number | null;
  sub_index?: string | null;
  composite_label?: string | null;
  citation_link?: Verdict['citation_link'];
  features?: Verdict['features'];
  bibliographyIndex: number;
}

type IndexedVerdict = Verdict & {
  bibliographyIndex: number;
  duplicateSiblingHint?: string | null;
};

function normTextKey(raw?: string | null): string {
  return String(raw ?? '').trim().replace(/\s+/g, ' ').toLowerCase();
}

function extractNormalizedDoi(raw?: string | null, explicitDoi?: string | null): string | null {
  const src = (explicitDoi || '').trim() || (raw || '').match(/\b(10\.\d{4,9}\/[^\s,;)\]]+)/i)?.[1] || '';
  if (!src) return null;
  return src.replace(/^https?:\/\/(?:dx\.)?doi\.org\//i, '').replace(/[.,;]+$/, '').toLowerCase();
}

function findDuplicateSiblingHint(
  verdict: IndexedVerdict,
  allIndexed: IndexedVerdict[],
  isVi: boolean,
): string | null {
  const myDoi = extractNormalizedDoi(
    verdict.citation_raw,
    verdict.cited_doi ?? verdict.matched_sources?.[0]?.doi,
  );
  const myTitle = (verdict.cited_title || verdict.matched_sources?.[0]?.title || '')
    .trim()
    .toLowerCase();
  const myRawPrefix = verdict.citation_raw
    .replace(/^\s*(?:\[\s*\d+[a-z]?\s*\]|\d+[.)])\s*/i, '')
    .trim()
    .toLowerCase()
    .slice(0, 40);

  for (const other of allIndexed) {
    if (other.citation_id === verdict.citation_id) continue;
    const otherMarker = getCitationMarkerLabel(other, other.bibliographyIndex);
    const otherDoi = extractNormalizedDoi(
      other.citation_raw,
      other.cited_doi ?? other.matched_sources?.[0]?.doi,
    );
    if (myDoi && otherDoi && myDoi === otherDoi) {
      return isVi
        ? `Trùng với ${otherMarker} (cùng DOI)`
        : `Duplicates ${otherMarker} (shared DOI)`;
    }
    const otherTitle = (other.cited_title || other.matched_sources?.[0]?.title || '')
      .trim()
      .toLowerCase();
    if (myTitle.length >= 16 && otherTitle.length >= 16 && myTitle === otherTitle) {
      return isVi
        ? `Trùng với ${otherMarker} (cùng tiêu đề)`
        : `Duplicates ${otherMarker} (same title)`;
    }
    const otherRawPrefix = other.citation_raw
      .replace(/^\s*(?:\[\s*\d+[a-z]?\s*\]|\d+[.)])\s*/i, '')
      .trim()
      .toLowerCase()
      .slice(0, 40);
    if (myRawPrefix.length >= 24 && myRawPrefix === otherRawPrefix) {
      return isVi ? `Trùng với ${otherMarker}` : `Duplicates ${otherMarker}`;
    }
  }
  return null;
}

/**
 * Aligns 100% with `selectReportIssueSummary(report)` in `@/lib/reportSelectors`
 * so KPI counts, filter badges, and Tab 3 `Link Check` counts never drift.
 */
function getOrphanStats(
  verdicts: Verdict[],
  references?: Citation[],
  extractedCitations?: Citation[],
  isVi = false,
) {
  const indexedVerdicts: IndexedVerdict[] = verdicts.map((v, idx) => ({
    ...v,
    bibliographyIndex: idx,
  }));

  const seenOrphanText = new Set<string>();
  const seenUncitedText = new Set<string>();
  const seenUncitedRefId = new Set<string>();

  const verdictOrphans: OrphanCitation[] = [];
  const verdictUncited: IndexedVerdict[] = [];
  const ambiguousMappings: IndexedVerdict[] = [];
  const duplicateReferences: IndexedVerdict[] = [];
  const styleInconsistent: IndexedVerdict[] = [];
  const correctlyLinked: IndexedVerdict[] = [];
  const otherUnresolved: IndexedVerdict[] = [];

  for (const v of indexedVerdicts) {
    const mapKey = v.mapping_status ? normalizeMappingStatusKey(v.mapping_status) : null;
    const rawKey = normTextKey(v.citation_raw);

    if (mapKey === 'missing_reference' || mapKey === 'in_text_mismatch') {
      if (rawKey) seenOrphanText.add(rawKey);
      verdictOrphans.push(v);
    } else if (mapKey === 'uncited_reference') {
      if (rawKey) seenUncitedText.add(rawKey);
      const refId = v.citation_link?.reference_id || v.citation_id;
      if (refId) seenUncitedRefId.add(refId);
      verdictUncited.push(v);
    } else if (mapKey === 'ambiguous_mapping') {
      ambiguousMappings.push(v);
    } else if (mapKey === 'duplicate_reference') {
      duplicateReferences.push({
        ...v,
        duplicateSiblingHint: findDuplicateSiblingHint(v, indexedVerdicts, isVi),
      });
    } else if (mapKey === 'style_inconsistent') {
      styleInconsistent.push(v);
    } else if (mapKey === 'matched') {
      correctlyLinked.push(v);
    } else if (mapKey === 'not_applicable' || mapKey === null) {
      // Not applicable (e.g., bibliography-only .bib uploads) — not a linking defect
    } else {
      otherUnresolved.push(v);
    }
  }

  // Deduplicated extra in-text orphan citations matching selectReportIssueSummary()
  const extraOrphansFromExtracted: OrphanCitation[] = [];
  for (let i = 0; i < (extractedCitations ?? []).length; i += 1) {
    const c = extractedCitations![i];
    if (!c.mapping_status) continue;
    const mapKey = normalizeMappingStatusKey(c.mapping_status);
    if (mapKey !== 'missing_reference' && mapKey !== 'in_text_mismatch') continue;
    const rawKey = normTextKey(c.raw_text);
    if (rawKey && seenOrphanText.has(rawKey)) continue;
    if (rawKey) seenOrphanText.add(rawKey);
    extraOrphansFromExtracted.push({
      citation_id: String(c.id ?? `occ-orphan-${i}`),
      citation_raw: c.raw_text,
      label: 'unresolved',
      mapping_status: c.mapping_status,
      numeric_index: c.numeric_index,
      sub_index: c.sub_index,
      composite_label: c.composite_label,
      reference_id: c.reference_id,
      citation_link: c.citation_link,
      bibliographyIndex:
        c.numeric_index && c.numeric_index > 0 ? c.numeric_index - 1 : -1,
      isInTextOnly: true,
      pageNum: c.page_num && c.page_num > 0 ? c.page_num : null,
    });
  }

  const citationsWithoutReference: OrphanCitation[] = [
    ...verdictOrphans,
    ...extraOrphansFromExtracted,
  ];

  // Deduplicated extra uncited bibliography references matching selectReportIssueSummary()
  const refsList = references ?? [];
  const refsRepresentsFullBib = refsList.some((r) =>
    verdicts.some(
      (v) =>
        normTextKey(v.citation_raw) === normTextKey(r.raw_text) ||
        (r.reference_id && v.citation_link?.reference_id === r.reference_id),
    ),
  );
  let extraUncitedOffset = 0;
  const extraUncitedFromRefs: UncitedReference[] = [];
  for (let refIdx = 0; refIdx < refsList.length; refIdx += 1) {
    const r = refsList[refIdx];
    const isUncited =
      r.cited_in_text_count === 0 ||
      (r.mapping_status != null &&
        normalizeMappingStatusKey(r.mapping_status) === 'uncited_reference');
    if (!isUncited) continue;
    const rawKey = normTextKey(r.raw_text);
    const refId = r.reference_id || (r.id != null ? String(r.id) : '');
    if (
      (rawKey && seenUncitedText.has(rawKey)) ||
      (refId && seenUncitedRefId.has(refId))
    ) {
      continue;
    }
    if (rawKey) seenUncitedText.add(rawKey);
    if (refId) seenUncitedRefId.add(refId);

    const fallbackIdx = refsRepresentsFullBib
      ? refIdx
      : verdicts.length + extraUncitedOffset;
    extraUncitedOffset += 1;

    const matchingVerdict = verdicts.find(
      (v) =>
        (refId && v.citation_link?.reference_id === refId) ||
        (rawKey && normTextKey(v.citation_raw) === rawKey),
    );

    extraUncitedFromRefs.push({
      reference_id: refId || `ref-uncited-${refIdx}`,
      verdict_citation_id: matchingVerdict?.citation_id,
      raw_text: r.raw_text,
      numeric_index: r.numeric_index,
      sub_index: r.sub_index,
      composite_label: r.composite_label,
      citation_link: r.citation_link,
      bibliographyIndex:
        r.numeric_index && r.numeric_index > 0
          ? r.numeric_index - 1
          : fallbackIdx,
    });
  }

  const uncitedReferences: UncitedReference[] = [
    ...verdictUncited.map((v) => ({
      reference_id: v.citation_link?.reference_id || v.citation_id,
      verdict_citation_id: v.citation_id,
      raw_text: v.citation_raw,
      numeric_index: v.numeric_index,
      sub_index: v.sub_index,
      composite_label: v.composite_label,
      citation_link: v.citation_link,
      features: v.features,
      bibliographyIndex: v.bibliographyIndex,
    })),
    ...extraUncitedFromRefs,
  ];

  const renderedTotal =
    citationsWithoutReference.length +
    uncitedReferences.length +
    ambiguousMappings.length +
    duplicateReferences.length +
    styleInconsistent.length +
    otherUnresolved.length +
    correctlyLinked.length;

  return {
    citationsWithoutReference,
    uncitedReferences,
    correctlyLinked,
    ambiguousMappings,
    duplicateReferences,
    styleInconsistent,
    otherUnresolved,
    total: renderedTotal,
    correctlyLinkedCount: correctlyLinked.length,
    orphanCount: citationsWithoutReference.length,
    uncitedCount: uncitedReferences.length,
    ambiguousCount: ambiguousMappings.length,
    duplicateCount: duplicateReferences.length,
    styleCount: styleInconsistent.length,
    otherUnresolvedCount: otherUnresolved.length,
  };
}

function resolveOrphanMarkerDisplay(
  citation: OrphanCitation,
  index: number,
  isVi: boolean,
): string {
  // Never invent synthetic out-of-range bibliography numbers like [207] / [209]
  const hasExplicitBibNumber =
    Boolean(citation.composite_label) ||
    Boolean(citation.numeric_index && citation.numeric_index > 0);
  if (citation.isInTextOnly && !hasExplicitBibNumber) {
    if (citation.pageNum && citation.pageNum > 0) {
      return isVi ? `Trong bài · tr. ${citation.pageNum}` : `In-text p. ${citation.pageNum}`;
    }
    return isVi ? 'Trích dẫn trong bài' : 'In-text';
  }
  return getCitationMarkerLabel(citation, Math.max(0, index));
}

function MappingIssueCard({
  citation,
  index,
  isVi,
  onClick,
}: {
  citation: OrphanCitation;
  index: number;
  isVi: boolean;
  onClick?: () => void;
}) {
  const lang: 'vi' | 'en' = isVi ? 'vi' : 'en';
  const markerLabel = resolveOrphanMarkerDisplay(citation, index, isVi);
  const displayRaw = citation.citation_raw.replace(/^\s*\[\s*\d+[a-z]?\s*\]\s*/i, '');
  const statusDisplay = getMappingStatusDisplay(citation.mapping_status, lang);

  const isAmbiguous = citation.mapping_status === 'ambiguous_mapping';
  const isDuplicate = citation.mapping_status === 'duplicate_reference';
  const isStyleOrOther =
    citation.mapping_status === 'style_inconsistent' ||
    citation.mapping_status === 'unresolved';

  const cardTheme = isAmbiguous
    ? {
        card: 'border-blue-200/90 dark:border-blue-900/70 bg-blue-50/40 dark:bg-blue-950/25 hover:bg-blue-50/80 dark:hover:bg-blue-950/45',
        iconBox:
          'bg-blue-100/80 dark:bg-blue-900/50 border-blue-200/60 dark:border-blue-800/60 text-blue-700 dark:text-blue-400',
        pill: 'bg-blue-100/90 dark:bg-blue-950/80 text-blue-800 dark:text-blue-300 border-blue-200 dark:border-blue-800',
        icon: <HelpCircle className="h-4 w-4" />,
        pillIcon: <HelpCircle className="h-3 w-3" />,
      }
    : isDuplicate
      ? {
          card: 'border-violet-200/90 dark:border-violet-900/70 bg-violet-50/40 dark:bg-violet-950/25 hover:bg-violet-50/80 dark:hover:bg-violet-950/45',
          iconBox:
            'bg-violet-100/80 dark:bg-violet-900/50 border-violet-200/60 dark:border-violet-800/60 text-violet-700 dark:text-violet-400',
          pill: 'bg-violet-100/90 dark:bg-violet-950/80 text-violet-800 dark:text-violet-300 border-violet-200 dark:border-violet-800',
          icon: <Copy className="h-4 w-4" />,
          pillIcon: <Copy className="h-3 w-3" />,
        }
      : isStyleOrOther
        ? {
            card: 'border-amber-200/90 dark:border-amber-900/70 bg-amber-50/40 dark:bg-amber-950/25 hover:bg-amber-50/80 dark:hover:bg-amber-950/45',
            iconBox:
              'bg-amber-100/80 dark:bg-amber-900/50 border-amber-200/60 dark:border-amber-800/60 text-amber-800 dark:text-amber-400',
            pill: 'bg-amber-100/90 dark:bg-amber-950/80 text-amber-800 dark:text-amber-300 border-amber-200 dark:border-amber-800',
            icon: <AlertTriangle className="h-4 w-4" />,
            pillIcon: <AlertTriangle className="h-3 w-3" />,
          }
        : {
            card: 'border-red-200/90 dark:border-red-900/70 bg-red-50/40 dark:bg-red-950/25 hover:bg-red-50/80 dark:hover:bg-red-950/45',
            iconBox:
              'bg-red-100/80 dark:bg-red-900/50 border-red-200/60 dark:border-red-800/60 text-red-700 dark:text-red-400',
            pill: 'bg-red-100/90 dark:bg-red-950/80 text-red-800 dark:text-red-300 border-red-200 dark:border-red-800',
            icon: <Link2Off className="h-4 w-4" />,
            pillIcon: <Link2Off className="h-3 w-3" />,
          };

  const innerContent = (
    <div className="flex items-start gap-3">
      <div className={`p-2 rounded-xl border shrink-0 ${cardTheme.iconBox}`}>
        {cardTheme.icon}
      </div>
      <div className="flex-1 min-w-0">
        <div className="flex items-center gap-2 mb-1.5 flex-wrap">
          <span
            data-testid="consistency-entry-marker"
            className="text-xs font-mono font-semibold text-slate-600 dark:text-slate-300"
          >
            {markerLabel}
          </span>
          <span
            data-testid="mapping-issue-primary-badge"
            className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-semibold border ${cardTheme.pill}`}
          >
            {cardTheme.pillIcon}
            {statusDisplay.label}
          </span>
          {citation.duplicateSiblingHint && (
            <span className="inline-flex items-center px-2 py-0.5 rounded-md text-[10px] font-semibold bg-white/80 dark:bg-slate-900/80 text-violet-800 dark:text-violet-300 border border-violet-200 dark:border-violet-800">
              {citation.duplicateSiblingHint}
            </span>
          )}
        </div>
        <p className="text-sm font-serif text-slate-800 dark:text-slate-200 line-clamp-2 leading-relaxed break-words [overflow-wrap:anywhere]">
          {displayRaw || citation.citation_raw}
        </p>
        <p className="text-xs text-slate-600 dark:text-slate-400 mt-1.5 leading-relaxed">
          <span className="font-semibold text-slate-700 dark:text-slate-300">
            {isVi ? 'Gợi ý sửa: ' : 'How to fix: '}
          </span>
          {statusDisplay.description}
        </p>
        <div className="flex items-center gap-2 mt-2.5 flex-wrap">
          <VerdictBadge
            verdict={isUrlResource(citation) ? 'resource' : citation.label}
            triggeredRules={citation.triggered_rules}
            size="sm"
          />
        </div>
      </div>
    </div>
  );

  if (onClick) {
    return (
      <button
        type="button"
        data-testid="consistency-entry-card"
        data-mapping-status={citation.mapping_status}
        onClick={onClick}
        className={`w-full text-left rounded-xl border p-4 transition-colors shadow-sm cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring focus-visible:ring-offset-2 ${cardTheme.card}`}
      >
        {innerContent}
      </button>
    );
  }

  return (
    <Card
      data-testid="consistency-entry-card"
      data-mapping-status={citation.mapping_status}
      className={`rounded-xl p-4 transition-colors shadow-sm ${cardTheme.card}`}
    >
      {innerContent}
    </Card>
  );
}

function UncitedReferenceCard({
  reference,
  index,
  isVi,
  onClick,
}: {
  reference: UncitedReference;
  index: number;
  isVi: boolean;
  onClick?: () => void;
}) {
  const markerLabel = getCitationMarkerLabel(reference, index);
  const displayRaw = reference.raw_text.replace(/^\s*\[\s*\d+[a-z]?\s*\]\s*/i, '');
  const uncitedGuide = getMappingStatusDisplay(
    'uncited_reference',
    isVi ? 'vi' : 'en',
  ).description;

  const innerContent = (
    <div className="flex items-start gap-3">
      <div className="p-2 rounded-xl bg-amber-100/80 dark:bg-amber-900/50 border border-amber-200/60 dark:border-amber-800/60 shrink-0">
        <FileText className="h-4 w-4 text-amber-800 dark:text-amber-400" />
      </div>
      <div className="flex-1 min-w-0">
        <div className="flex items-center gap-2 mb-1.5">
          <span
            data-testid="consistency-entry-marker"
            className="text-xs font-mono font-semibold text-slate-600 dark:text-slate-300"
          >
            {markerLabel}
          </span>
          <Badge
            variant="metadata_error"
            className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-medium"
          >
            <Link2Off className="h-3 w-3" />
            {isVi ? 'Chưa trích dẫn' : 'Uncited'}
          </Badge>
        </div>
        <p className="text-sm font-serif text-slate-800 dark:text-slate-200 line-clamp-2 leading-relaxed break-words [overflow-wrap:anywhere]">
          {displayRaw || reference.raw_text}
        </p>
        <p className="text-xs text-slate-600 dark:text-slate-400 mt-1.5 leading-relaxed">
          <span className="font-semibold text-slate-700 dark:text-slate-300">
            {isVi ? 'Gợi ý sửa: ' : 'How to fix: '}
          </span>
          {uncitedGuide}
        </p>
      </div>
    </div>
  );

  if (onClick) {
    return (
      <button
        type="button"
        data-testid="consistency-entry-card"
        data-mapping-status="uncited_reference"
        onClick={onClick}
        className="w-full text-left rounded-xl border border-amber-200/90 dark:border-amber-900/70 p-4 bg-amber-50/40 dark:bg-amber-950/25 hover:bg-amber-50/80 dark:hover:bg-amber-950/45 transition-colors shadow-sm cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring focus-visible:ring-offset-2"
      >
        {innerContent}
      </button>
    );
  }

  return (
    <Card
      data-testid="consistency-entry-card"
      data-mapping-status="uncited_reference"
      className="rounded-xl border-amber-200/90 dark:border-amber-900/70 p-4 bg-amber-50/40 dark:bg-amber-950/25 hover:bg-amber-50/80 dark:hover:bg-amber-950/45 transition-colors shadow-sm"
    >
      {innerContent}
    </Card>
  );
}

function CorrectlyLinkedCard({
  verdict,
  onClick,
}: {
  verdict: IndexedVerdict;
  onClick?: () => void;
}) {
  const markerLabel = getCitationMarkerLabel(verdict, verdict.bibliographyIndex);
  const displayRaw = verdict.citation_raw.replace(/^\s*\[\s*\d+[a-z]?\s*\]\s*/i, '');

  const innerContent = (
    <div className="flex items-start gap-3">
      <div className="p-2 rounded-xl bg-emerald-100/80 dark:bg-emerald-900/50 border border-emerald-200/60 dark:border-emerald-800/70 shrink-0">
        <CheckCircle className="h-4 w-4 text-emerald-700 dark:text-emerald-400" />
      </div>
      <div className="flex-1 min-w-0">
        <div className="flex items-center gap-2 mb-1.5 flex-wrap">
          <span
            data-testid="consistency-entry-marker"
            className="text-xs font-mono font-semibold text-slate-600 dark:text-slate-300"
          >
            {markerLabel}
          </span>
          <VerdictBadge
            verdict={isUrlResource(verdict) ? 'resource' : verdict.label}
            triggeredRules={verdict.triggered_rules}
            size="sm"
          />
          <MappingStatusBadge status={verdict.mapping_status} size="sm" />
        </div>
        <p className="text-sm font-serif text-slate-800 dark:text-slate-200 line-clamp-2 leading-relaxed break-words [overflow-wrap:anywhere]">
          {displayRaw || verdict.citation_raw}
        </p>
      </div>
    </div>
  );

  if (onClick) {
    return (
      <button
        type="button"
        data-testid="consistency-entry-card"
        data-mapping-status={verdict.mapping_status}
        onClick={onClick}
        className="w-full text-left rounded-xl border border-emerald-200/80 dark:border-emerald-900/60 p-4 bg-emerald-50/30 dark:bg-emerald-950/20 hover:border-emerald-400 dark:hover:border-emerald-700 transition-colors shadow-sm cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring focus-visible:ring-offset-2"
      >
        {innerContent}
      </button>
    );
  }

  return (
    <Card
      data-testid="consistency-entry-card"
      data-mapping-status={verdict.mapping_status}
      className="rounded-xl border-emerald-200/80 dark:border-emerald-900/60 p-4 bg-emerald-50/30 dark:bg-emerald-950/20 transition-colors shadow-sm"
    >
      {innerContent}
    </Card>
  );
}

function SectionHeader({
  title,
  icon,
  count,
  color,
  description,
  testId,
}: {
  title: string;
  icon: React.ReactNode;
  count: number;
  color: 'red' | 'amber' | 'green' | 'blue';
  description: string;
  testId?: string;
}) {
  const colorClasses = {
    red: {
      icon: 'text-red-700 dark:text-red-400 bg-red-50 dark:bg-red-950/60 border-red-200/70 dark:border-red-800/70',
      text: 'text-red-700 dark:text-red-400',
      count: 'text-red-700 dark:text-red-400',
    },
    amber: {
      icon: 'text-amber-800 dark:text-amber-400 bg-amber-50 dark:bg-amber-950/60 border-amber-200/70 dark:border-amber-800/70',
      text: 'text-amber-800 dark:text-amber-400',
      count: 'text-amber-800 dark:text-amber-400',
    },
    green: {
      icon: 'text-emerald-700 dark:text-emerald-400 bg-emerald-50 dark:bg-emerald-950/60 border-emerald-200/70 dark:border-emerald-800/70',
      text: 'text-emerald-700 dark:text-emerald-400',
      count: 'text-emerald-700 dark:text-emerald-400',
    },
    blue: {
      icon: 'text-blue-700 dark:text-blue-400 bg-blue-50 dark:bg-blue-950/60 border-blue-200/70 dark:border-blue-800/70',
      text: 'text-blue-700 dark:text-blue-400',
      count: 'text-blue-700 dark:text-blue-400',
    },
  };

  const c = colorClasses[color];

  return (
    <Card
      data-testid={testId}
      className="p-5 rounded-2xl bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 shadow-sm"
    >
      <div className="flex items-start justify-between gap-3 mb-3">
        <div className={`p-2.5 rounded-xl border ${c.icon}`}>{icon}</div>
      </div>
      <div className="flex items-baseline justify-between gap-3">
        <div className="min-w-0">
          <h2 className={`text-sm font-semibold ${c.text}`}>{title}</h2>
          <p className="text-xs text-slate-600 dark:text-slate-400 mt-0.5">{description}</p>
        </div>
        <div className={`text-3xl font-bold font-mono tabular-nums shrink-0 ${c.count}`}>
          {count}
        </div>
      </div>
    </Card>
  );
}

type ConsistencyCardItem =
  | {
      kind: 'mapping-issue';
      key: string;
      citation: OrphanCitation;
      canSelectVerdict: boolean;
    }
  | {
      kind: 'uncited';
      key: string;
      reference: UncitedReference;
      canSelectVerdict: boolean;
    }
  | {
      kind: 'linked';
      key: string;
      verdict: IndexedVerdict;
      canSelectVerdict: boolean;
    };

type ConsistencyVirtualRow =
  | {
      kind: 'section-header';
      key: string;
      title: string;
      description?: string;
      icon: React.ReactNode;
      isFirst: boolean;
    }
  | {
      kind: 'card-pair';
      key: string;
      cards: ConsistencyCardItem[];
    };

function pushSectionRows(
  rows: ConsistencyVirtualRow[],
  sectionKey: string,
  title: string,
  description: string | undefined,
  icon: React.ReactNode,
  cards: ConsistencyCardItem[],
) {
  if (cards.length === 0) return;
  rows.push({
    kind: 'section-header',
    key: `hdr-${sectionKey}`,
    title,
    description,
    icon,
    isFirst: rows.length === 0,
  });
  for (let i = 0; i < cards.length; i += 2) {
    rows.push({
      kind: 'card-pair',
      key: `pair-${sectionKey}-${i}`,
      cards: cards.slice(i, i + 2),
    });
  }
}

export function OrphanConsistencyWorkspace({
  report,
  embedded = false,
  onSelectVerdictInCitations,
}: {
  report: AnalysisReport;
  embedded?: boolean;
  onSelectVerdictInCitations?: (citationId: string) => void;
}) {
  const { i18n } = useTranslation();
  const isVi = Boolean(i18n.language?.startsWith('vi'));
  const [activeTab, setActiveTab] = useState<
    'all' | 'orphans' | 'uncited' | 'ambiguous' | 'duplicates' | 'style' | 'other'
  >('all');
  const [searchQuery, setSearchQuery] = useState<string>('');

  const summary = useMemo(() => selectReportIssueSummary(report), [report]);
  const stats = useMemo(
    () =>
      getOrphanStats(
        report.verdicts,
        report.references,
        report.extracted_citations,
        isVi,
      ),
    [report, isVi],
  );

  const verdictIdSet = useMemo(
    () => new Set(report.verdicts.map((v) => v.citation_id)),
    [report.verdicts],
  );

  // Single-truth KPI counts derived from selectReportIssueSummary(report) ([SUBPAGE-01])
  const linkedKpiCount = summary.linkingBreakdown.matched;
  const orphanKpiCount =
    summary.linkingBreakdown.missingReference +
    summary.linkingBreakdown.inTextMismatch;
  const uncitedKpiCount = summary.linkingBreakdown.uncitedReference;
  const ambiguousKpiCount = summary.linkingBreakdown.ambiguousMapping;
  const duplicateKpiCount = summary.linkingBreakdown.duplicateReference;
  const styleKpiCount = summary.linkingBreakdown.styleInconsistent;
  const unresolvedLinkKpiCount = summary.linkingBreakdown.unresolvedLink;
  const otherMappingCount =
    ambiguousKpiCount +
    duplicateKpiCount +
    styleKpiCount +
    unresolvedLinkKpiCount;
  const totalSummaryItems = linkedKpiCount + summary.linkingIssuesCount;

  const isEmptyOrUnscannable =
    summary.isUnscannable || summary.hasZeroCitations || totalSummaryItems === 0;

  const otherCardTitle =
    ambiguousKpiCount > 0 && otherMappingCount === ambiguousKpiCount
      ? isVi
        ? 'Mơ hồ (trùng tên–năm)'
        : 'Multiple Matches'
      : duplicateKpiCount > 0 && otherMappingCount === duplicateKpiCount
        ? isVi
          ? 'Mục tham khảo trùng lặp'
          : 'Duplicate References'
        : styleKpiCount > 0 && otherMappingCount === styleKpiCount
          ? isVi
            ? 'Sai quy cách trích dẫn'
            : 'Style Inconsistencies'
          : unresolvedLinkKpiCount > 0 && otherMappingCount === unresolvedLinkKpiCount
            ? isVi
              ? 'Chưa đủ dữ liệu'
              : 'Unresolved Links'
            : isVi
              ? 'Vấn đề liên kết khác'
              : 'Other Link Issues';

  const filterTabs = [
    { id: 'all' as const, label: isVi ? 'Tất cả' : 'All', count: totalSummaryItems, idx: 0 },
    { id: 'orphans' as const, label: isVi ? 'Thiếu ở cuối bài' : 'Missing in List', count: orphanKpiCount, idx: 1 },
    { id: 'uncited' as const, label: isVi ? 'Chưa trích dẫn' : 'Uncited', count: uncitedKpiCount, idx: 2 },
    ...(ambiguousKpiCount > 0
      ? [{ id: 'ambiguous' as const, label: isVi ? 'Mơ hồ' : 'Multiple Matches', count: ambiguousKpiCount, idx: 3 }]
      : []),
    ...(duplicateKpiCount > 0
      ? [{ id: 'duplicates' as const, label: isVi ? 'Trùng lặp' : 'Duplicates', count: duplicateKpiCount, idx: 4 }]
      : []),
    ...(styleKpiCount > 0
      ? [{ id: 'style' as const, label: isVi ? 'Sai quy cách' : 'Style Issues', count: styleKpiCount, idx: 5 }]
      : []),
    ...(unresolvedLinkKpiCount > 0
      ? [{ id: 'other' as const, label: isVi ? 'Chưa đủ dữ liệu' : 'Unresolved', count: unresolvedLinkKpiCount, idx: 6 }]
      : []),
  ];
  const { containerRef: filterPillRef, pillStyle: filterPill } =
    useSlidingPill<HTMLDivElement>(`${activeTab}-${i18n.language}-${filterTabs.length}`);
  const activeStageIdx = filterTabs.find((t) => t.id === activeTab)?.idx ?? 0;

  const virtualRows = useMemo<ConsistencyVirtualRow[]>(() => {
    if (isEmptyOrUnscannable) return [];
    const q = searchQuery.trim();
    const matchText = (text: string, marker?: string) =>
      !q || matchesVietnameseSearch(text, q) || matchesVietnameseSearch(marker, q);

    const rows: ConsistencyVirtualRow[] = [];

    if (activeTab === 'all' || activeTab === 'orphans') {
      const cards: ConsistencyCardItem[] = stats.citationsWithoutReference
        .filter((c) =>
          matchText(
            c.citation_raw,
            resolveOrphanMarkerDisplay(c, c.bibliographyIndex, isVi),
          ),
        )
        .map((citation) => ({
          kind: 'mapping-issue',
          key: `orphan-${citation.citation_id}`,
          citation,
          canSelectVerdict:
            Boolean(onSelectVerdictInCitations) &&
            verdictIdSet.has(citation.citation_id),
        }));
      pushSectionRows(
        rows,
        'orphans',
        isVi ? 'Trích dẫn thiếu mục tham khảo' : 'Citations Without Reference',
        isVi
          ? 'Các trích dẫn này xuất hiện trong nội dung bài viết nhưng không tìm thấy mục tương ứng trong danh mục tài liệu tham khảo.'
          : 'These citations appear in the document but no matching entry was found in the bibliography.',
        <Link2Off className="h-5 w-5 text-red-700 dark:text-red-400" />,
        cards,
      );
    }

    if (activeTab === 'all' || activeTab === 'uncited') {
      const cards: ConsistencyCardItem[] = stats.uncitedReferences
        .filter((r) =>
          matchText(r.raw_text, getCitationMarkerLabel(r, r.bibliographyIndex)),
        )
        .map((reference) => ({
          kind: 'uncited',
          key: `uncited-${reference.reference_id}`,
          reference,
          canSelectVerdict:
            Boolean(onSelectVerdictInCitations) &&
            Boolean(
              reference.verdict_citation_id &&
                verdictIdSet.has(reference.verdict_citation_id),
            ),
        }));
      pushSectionRows(
        rows,
        'uncited',
        isVi ? 'Tài liệu tham khảo chưa được trích dẫn' : 'References Never Cited',
        isVi
          ? 'Các tài liệu này nằm trong danh mục tham khảo cuối bài nhưng chưa được trích dẫn trong nội dung văn bản.'
          : 'These references exist in the bibliography but are never cited in the document.',
        <FileText className="h-5 w-5 text-amber-800 dark:text-amber-400" />,
        cards,
      );
    }

    if (activeTab === 'all' || activeTab === 'ambiguous') {
      const cards: ConsistencyCardItem[] = stats.ambiguousMappings
        .filter((c) =>
          matchText(
            c.citation_raw,
            getCitationMarkerLabel(c, c.bibliographyIndex),
          ),
        )
        .map((citation) => ({
          kind: 'mapping-issue',
          key: `ambiguous-${citation.citation_id}`,
          citation,
          canSelectVerdict: Boolean(onSelectVerdictInCitations),
        }));
      pushSectionRows(
        rows,
        'ambiguous',
        isVi ? 'Liên kết mơ hồ' : 'Ambiguous Mappings',
        isVi
          ? 'Các trích dẫn này khớp với nhiều hơn một mục tài liệu tham khảo.'
          : 'These citations have multiple possible reference matches.',
        <HelpCircle className="h-5 w-5 text-blue-700 dark:text-blue-400" />,
        cards,
      );
    }

    if (activeTab === 'all' || activeTab === 'duplicates') {
      const cards: ConsistencyCardItem[] = stats.duplicateReferences
        .filter((c) =>
          matchText(
            c.citation_raw,
            getCitationMarkerLabel(c, c.bibliographyIndex),
          ),
        )
        .map((citation) => ({
          kind: 'mapping-issue',
          key: `dup-${citation.citation_id}`,
          citation,
          canSelectVerdict: Boolean(onSelectVerdictInCitations),
        }));
      pushSectionRows(
        rows,
        'duplicates',
        isVi ? 'Mục tham khảo trùng lặp' : 'Duplicate References',
        isVi
          ? 'Các mục tài liệu tham khảo này xuất hiện trùng lặp trong danh mục cuối bài.'
          : 'These bibliography entries appear more than once in the reference list.',
        <Copy className="h-5 w-5 text-violet-700 dark:text-violet-400" />,
        cards,
      );
    }

    if (activeTab === 'all' || activeTab === 'style') {
      const cards: ConsistencyCardItem[] = stats.styleInconsistent
        .filter((c) =>
          matchText(
            c.citation_raw,
            getCitationMarkerLabel(c, c.bibliographyIndex),
          ),
        )
        .map((citation) => ({
          kind: 'mapping-issue',
          key: `style-${citation.citation_id}`,
          citation,
          canSelectVerdict: Boolean(onSelectVerdictInCitations),
        }));
      pushSectionRows(
        rows,
        'style',
        isVi ? 'Sai quy cách trích dẫn' : 'Citation Style Inconsistencies',
        isVi
          ? 'Định dạng các trích dẫn này chưa đồng nhất với chuẩn trích dẫn chung của bài viết.'
          : 'These citations do not match the dominant citation style used across the document.',
        <AlertTriangle className="h-5 w-5 text-amber-800 dark:text-amber-400" />,
        cards,
      );
    }

    if (activeTab === 'all' || activeTab === 'other') {
      const cards: ConsistencyCardItem[] = stats.otherUnresolved
        .filter((c) =>
          matchText(
            c.citation_raw,
            getCitationMarkerLabel(c, c.bibliographyIndex),
          ),
        )
        .map((citation) => ({
          kind: 'mapping-issue',
          key: `other-${citation.citation_id}`,
          citation,
          canSelectVerdict: Boolean(onSelectVerdictInCitations),
        }));
      pushSectionRows(
        rows,
        'other',
        isVi ? 'Liên kết chưa xác định' : 'Other Unresolved Mappings',
        undefined,
        <AlertTriangle className="h-5 w-5 text-slate-600 dark:text-slate-400" />,
        cards,
      );
    }

    if (activeTab === 'all') {
      const cards: ConsistencyCardItem[] = stats.correctlyLinked
        .filter((v) =>
          matchText(v.citation_raw, getCitationMarkerLabel(v, v.bibliographyIndex)),
        )
        .map((verdict) => ({
          kind: 'linked',
          key: `linked-${verdict.citation_id}`,
          verdict,
          canSelectVerdict: Boolean(onSelectVerdictInCitations),
        }));
      pushSectionRows(
        rows,
        'linked',
        isVi
          ? 'Trích dẫn đã khớp trong bài & cuối bài'
          : 'Correctly Linked Citations',
        isVi
          ? 'Các mục tài liệu tham khảo này đã khớp chính xác với trích dẫn trong nội dung bài viết.'
          : 'These bibliography entries are properly linked to in-text citations in the document.',
        <CheckCircle className="h-5 w-5 text-emerald-700 dark:text-emerald-400" />,
        cards,
      );
    }

    return rows;
  }, [
    isEmptyOrUnscannable,
    searchQuery,
    activeTab,
    stats,
    isVi,
    onSelectVerdictInCitations,
    verdictIdSet,
  ]);

  const rowsWindow = useWindowedList<HTMLDivElement>({
    count: virtualRows.length,
    estimateItemHeight: 152,
    overscan: 3,
    fallbackViewportHeight: 620,
    virtualizeThreshold: 14,
    resetKey: `${activeTab}|${searchQuery}`,
  });

  return (
    <div className={embedded ? 'space-y-4' : 'space-y-6'}>
      {/* Summary stats — derived 1:1 from selectReportIssueSummary(report) */}
      <div
        data-testid="consistency-kpi-grid"
        className={`grid grid-cols-1 ${
          otherMappingCount > 0 ? 'sm:grid-cols-2 lg:grid-cols-4' : 'md:grid-cols-3'
        } gap-4`}
      >
        <SectionHeader
          testId="consistency-kpi-linked"
          title={isVi ? 'Liên kết chính xác' : 'Correctly Linked'}
          icon={<CheckCircle className="h-5 w-5" />}
          count={linkedKpiCount}
          color="green"
          description={
            isVi
              ? 'Trích dẫn khớp với tài liệu tham khảo'
              : 'Citations with matching references'
          }
        />
        <SectionHeader
          testId="consistency-kpi-orphans"
          title={isVi ? 'Trích dẫn thiếu tham khảo' : 'Missing in Reference List'}
          icon={<Link2Off className="h-5 w-5" />}
          count={orphanKpiCount}
          color="red"
          description={
            isVi
              ? 'Trích dẫn trong bài chưa có mục tham khảo'
              : 'In-text citations without bibliography entry'
          }
        />
        <SectionHeader
          testId="consistency-kpi-uncited"
          title={isVi ? 'Tham khảo chưa trích dẫn' : 'Uncited References'}
          icon={<FileText className="h-5 w-5" />}
          count={uncitedKpiCount}
          color="amber"
          description={
            isVi
              ? 'Mục tham khảo không được trích dẫn trong bài'
              : 'Bibliography entries never cited in document'
          }
        />
        {otherMappingCount > 0 && (
          <SectionHeader
            testId="consistency-kpi-other"
            title={otherCardTitle}
            icon={<HelpCircle className="h-5 w-5" />}
            count={otherMappingCount}
            color="blue"
            description={
              isVi
                ? 'Mục mơ hồ, trùng lặp, sai chuẩn hoặc chưa đủ dữ liệu liên kết'
                : 'Ambiguous, duplicate, style-mismatched, or unresolved link items'
            }
          />
        )}
      </div>

      {/* Consistency Container */}
      <div className="rounded-2xl border border-slate-200/90 dark:border-slate-800 bg-white dark:bg-slate-900 shadow-sm overflow-hidden">
        <div className="flex flex-col gap-3 px-4 py-3 bg-slate-50/90 dark:bg-slate-900/90 border-b border-slate-200/80 dark:border-slate-800">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2 text-xs font-medium text-slate-700 dark:text-slate-300">
              <GitCompare className="h-4 w-4 text-indigo-600 dark:text-indigo-400 shrink-0" />
              <span>
                {isVi
                  ? `Đối chiếu trích dẫn trong bài & danh mục cuối bài · ${totalSummaryItems} mục`
                  : `In-text & reference list check · ${totalSummaryItems} items`}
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
                data-testid="consistency-search-input"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                aria-label={
                  isVi
                    ? 'Tìm kiếm mục trong kiểm tra nhất quán'
                    : 'Search citations in link check'
                }
                placeholder={
                  isVi
                    ? 'Tìm tác giả, tiêu đề, số [#]...'
                    : 'Search author, title, [#]...'
                }
                className="w-full h-9 pl-8 pr-8 rounded-xl text-xs bg-white dark:bg-slate-950 border border-slate-300 dark:border-slate-700 text-slate-900 dark:text-slate-100 placeholder:text-slate-500 dark:placeholder:text-slate-400 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring"
              />
              {searchQuery && (
                <button
                  type="button"
                  onClick={() => setSearchQuery('')}
                  aria-label={isVi ? 'Xóa tìm kiếm' : 'Clear search'}
                  className="absolute right-2 top-1/2 -translate-y-1/2 p-1 rounded text-slate-500 hover:text-slate-800 dark:text-slate-400 dark:hover:text-slate-100 cursor-pointer"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              )}
            </div>
          </div>

          <div
            ref={filterPillRef}
            className="t-tabs relative flex items-center gap-1 p-1 rounded-xl bg-slate-100 dark:bg-slate-800 border border-slate-200/80 dark:border-slate-700 overflow-x-auto scrollbar-none max-w-full"
          >
            <span
              aria-hidden="true"
              style={{
                width: `${filterPill.width}px`,
                height: `${filterPill.height}px`,
                transform: `translate3d(${filterPill.left}px, ${filterPill.top}px, 0)`,
                opacity: filterPill.ready ? 1 : 0,
                transition: filterPill.animate ? undefined : 'none',
              }}
              className="t-tabs-pill rounded-lg bg-white dark:bg-slate-900 shadow-sm"
            />
            {filterTabs.map((tab) => {
              const isActive = activeTab === tab.id;
              return (
                <button
                  key={tab.id}
                  type="button"
                  aria-pressed={isActive}
                  data-pill-active={isActive ? 'true' : 'false'}
                  onClick={() => setActiveTab(tab.id)}
                  className={`t-tab px-3 py-1.5 rounded-lg text-xs font-semibold transition-colors shrink-0 whitespace-nowrap cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring ${
                    isActive
                      ? filterPill.ready
                        ? 'text-slate-900 dark:text-white'
                        : 'bg-white dark:bg-slate-900 text-slate-900 dark:text-white shadow-sm'
                      : 'text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white'
                  }`}
                >
                  {tab.label}
                  {tab.count > 0 && (
                    <span
                      className={`ml-1.5 px-1.5 py-0.5 rounded-full text-[10px] font-bold ${
                        isActive
                          ? 'bg-slate-900 text-white dark:bg-white dark:text-slate-900'
                          : 'bg-slate-200/80 dark:bg-slate-700 text-slate-700 dark:text-slate-200'
                      }`}
                    >
                      {tab.count}
                    </span>
                  )}
                </button>
              );
            })}
          </div>
        </div>

        {/* Content */}
        <div className="p-4 sm:p-6">
          <DirectionalStageSlide stageKey={activeStageIdx} distancePx={12}>
            {isEmptyOrUnscannable ? (
              /* Neutral empty state for scanned / 0-citation PDFs — NEVER false-green ([SUBPAGE-02]) */
              <div
                data-testid="consistency-unscannable-empty"
                className="py-12 text-center"
              >
                <div className="flex justify-center mb-4">
                  <div className="w-16 h-16 rounded-2xl bg-slate-100 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 flex items-center justify-center">
                    <FileText className="h-8 w-8 text-slate-500 dark:text-slate-400" />
                  </div>
                </div>
                <h2 className="font-sans text-lg font-semibold text-slate-900 dark:text-slate-100 mb-2">
                  {isVi
                    ? 'Không có trích dẫn có thể kiểm tra'
                    : 'No extractable citations'}
                </h2>
                <p className="text-sm text-slate-600 dark:text-slate-400 max-w-md mx-auto">
                  {isVi
                    ? 'Tài liệu này chưa có văn bản hoặc trích dẫn trích xuất được (ví dụ: bản PDF ảnh chụp chưa OCR), nên hệ thống chưa thể kiểm tra khớp nối.'
                    : 'This document has no extractable text or citations (for example, an unscannable scanned PDF), so link consistency cannot be verified.'}
                </p>
              </div>
            ) : virtualRows.length > 0 ? (
              <div className="space-y-4">
                {summary.isCleanConsistency &&
                  activeTab === 'all' &&
                  !searchQuery.trim() && (
                    <div
                      data-testid="consistency-clean-banner"
                      className="flex items-center gap-3 px-4 py-3 rounded-xl bg-emerald-50/70 dark:bg-emerald-950/35 border border-emerald-200/80 dark:border-emerald-800/70"
                    >
                      <CheckCircle className="h-5 w-5 text-emerald-700 dark:text-emerald-400 shrink-0" />
                      <p className="text-xs sm:text-sm font-medium text-emerald-800 dark:text-emerald-200">
                        {isVi
                          ? `Tất cả ${linkedKpiCount} trích dẫn đều khớp với danh mục tài liệu tham khảo và không có mục thừa.`
                          : `All ${linkedKpiCount} citations are correctly linked to references with no missing or uncited entries.`}
                      </p>
                    </div>
                  )}

                <div
                  ref={rowsWindow.containerRef}
                  onScroll={rowsWindow.handleScroll}
                  data-testid="consistency-virtual-list"
                  data-virtualized={rowsWindow.isVirtualized ? 'true' : 'false'}
                  className={
                    rowsWindow.isVirtualized
                      ? 'max-h-[680px] overflow-y-auto pr-1'
                      : undefined
                  }
                >
                  <div
                    className="space-y-3.5"
                    style={{
                      paddingTop: rowsWindow.topSpacerHeight,
                      paddingBottom: rowsWindow.bottomSpacerHeight,
                    }}
                  >
                    {rowsWindow.visibleIndices.map((rowIdx) => {
                      const row = virtualRows[rowIdx];
                      if (row.kind === 'section-header') {
                        return (
                          <div
                            key={row.key}
                            className={row.isFirst ? 'pt-0.5' : 'pt-4'}
                          >
                            <h2 className="font-sans text-base sm:text-lg font-bold text-slate-900 dark:text-slate-100 mb-1 flex items-center gap-2">
                              {row.icon}
                              {row.title}
                            </h2>
                            {row.description && (
                              <p className="text-xs sm:text-sm text-slate-600 dark:text-slate-400">
                                {row.description}
                              </p>
                            )}
                          </div>
                        );
                      }

                      return (
                        <div
                          key={row.key}
                          className="grid grid-cols-1 md:grid-cols-2 gap-3.5"
                        >
                          {row.cards.map((card) => {
                            if (card.kind === 'mapping-issue') {
                              return (
                                <MappingIssueCard
                                  key={card.key}
                                  citation={card.citation}
                                  index={card.citation.bibliographyIndex}
                                  isVi={isVi}
                                  onClick={
                                    card.canSelectVerdict && onSelectVerdictInCitations
                                      ? () =>
                                          onSelectVerdictInCitations(
                                            card.citation.citation_id,
                                          )
                                      : undefined
                                  }
                                />
                              );
                            }
                            if (card.kind === 'uncited') {
                              return (
                                <UncitedReferenceCard
                                  key={card.key}
                                  reference={card.reference}
                                  index={card.reference.bibliographyIndex}
                                  isVi={isVi}
                                  onClick={
                                    card.canSelectVerdict &&
                                    onSelectVerdictInCitations &&
                                    card.reference.verdict_citation_id
                                      ? () =>
                                          onSelectVerdictInCitations(
                                            card.reference.verdict_citation_id!,
                                          )
                                      : undefined
                                  }
                                />
                              );
                            }
                            return (
                              <CorrectlyLinkedCard
                                key={card.key}
                                verdict={card.verdict}
                                onClick={
                                  card.canSelectVerdict && onSelectVerdictInCitations
                                    ? () =>
                                        onSelectVerdictInCitations(
                                          card.verdict.citation_id,
                                        )
                                    : undefined
                                }
                              />
                            );
                          })}
                        </div>
                      );
                    })}
                  </div>
                </div>
              </div>
            ) : (
              /* Filter or search matched 0 items — NEVER claim "No Consistency Issues" ([SUBPAGE-10/11]) */
              <div
                data-testid="consistency-filter-empty"
                className="py-12 text-center"
              >
                <div className="flex justify-center mb-4">
                  <div className="w-14 h-14 rounded-2xl bg-slate-100 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 flex items-center justify-center">
                    <Search className="h-6 w-6 text-slate-500 dark:text-slate-400" />
                  </div>
                </div>
                <h2 className="font-sans text-base sm:text-lg font-semibold text-slate-900 dark:text-slate-100 mb-2">
                  {isVi
                    ? 'Không có mục nào khớp bộ lọc này'
                    : 'No items match this filter'}
                </h2>
                <p className="text-sm text-slate-600 dark:text-slate-400 max-w-sm mx-auto">
                  {searchQuery.trim()
                    ? isVi
                      ? 'Thử từ khóa khác hoặc xóa bộ lọc tìm kiếm để xem toàn bộ danh sách.'
                      : 'Try another search term or clear your filter to inspect all entries.'
                    : isVi
                      ? 'Nhóm trạng thái này hiện có 0 mục trong báo cáo.'
                      : 'There are 0 entries in this link category for this document.'}
                </p>
                {(searchQuery.trim() || activeTab !== 'all') && (
                  <button
                    type="button"
                    onClick={() => {
                      setSearchQuery('');
                      setActiveTab('all');
                    }}
                    className="mt-4 inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg text-xs font-semibold bg-slate-900 text-white dark:bg-white dark:text-slate-900 hover:opacity-90 transition-opacity cursor-pointer"
                  >
                    {isVi ? 'Xem tất cả mục' : 'Show all items'}
                  </button>
                )}
              </div>
            )}
          </DirectionalStageSlide>
        </div>
      </div>

      {!embedded && (
        <Card className="p-5 rounded-2xl bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 shadow-sm">
          <h2 className="font-display text-sm font-semibold mb-4 text-slate-900 dark:text-slate-100">
            {isVi
              ? 'Tổng quan Nhất quán Trích dẫn'
              : 'Citation Consistency Summary'}
          </h2>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <div className="flex items-center gap-3 p-3.5 bg-slate-50/70 dark:bg-slate-800/40 rounded-xl border border-emerald-200/80 dark:border-emerald-900/70">
              <CheckCircle className="h-5 w-5 text-emerald-700 dark:text-emerald-400 shrink-0" />
              <div>
                <p className="text-xl font-bold font-mono tabular-nums text-emerald-700 dark:text-emerald-400">
                  {linkedKpiCount}
                </p>
                <p className="text-xs text-slate-600 dark:text-slate-400">
                  {isVi ? 'Liên kết chính xác' : 'Correctly linked'}
                </p>
              </div>
            </div>
            <div className="flex items-center gap-3 p-3.5 bg-slate-50/70 dark:bg-slate-800/40 rounded-xl border border-red-200/80 dark:border-red-900/70">
              <Link2Off className="h-5 w-5 text-red-700 dark:text-red-400 shrink-0" />
              <div>
                <p className="text-xl font-bold font-mono tabular-nums text-red-700 dark:text-red-400">
                  {orphanKpiCount}
                </p>
                <p className="text-xs text-slate-600 dark:text-slate-400">
                  {isVi ? 'Thiếu tham khảo' : 'Without reference'}
                </p>
              </div>
            </div>
            <div className="flex items-center gap-3 p-3.5 bg-slate-50/70 dark:bg-slate-800/40 rounded-xl border border-amber-200/80 dark:border-amber-900/70">
              <FileText className="h-5 w-5 text-amber-800 dark:text-amber-400 shrink-0" />
              <div>
                <p className="text-xl font-bold font-mono tabular-nums text-amber-800 dark:text-amber-400">
                  {uncitedKpiCount}
                </p>
                <p className="text-xs text-slate-600 dark:text-slate-400">
                  {isVi ? 'Chưa trích dẫn' : 'Uncited'}
                </p>
              </div>
            </div>
            <div className="flex items-center gap-3 p-3.5 bg-slate-50/70 dark:bg-slate-800/40 rounded-xl border border-blue-200/80 dark:border-blue-900/70">
              <HelpCircle className="h-5 w-5 text-blue-700 dark:text-blue-400 shrink-0" />
              <div>
                <p className="text-xl font-bold font-mono tabular-nums text-blue-700 dark:text-blue-400">
                  {otherMappingCount}
                </p>
                <p className="text-xs text-slate-600 dark:text-slate-400">
                  {isVi ? 'Mơ hồ / Quy cách / Lặp / Khác' : 'Unclear / Style / Duplicate'}
                </p>
              </div>
            </div>
          </div>
        </Card>
      )}
    </div>
  );
}

/**
 * @internal Retained for standalone `OrphanDetectionPage` unit test coverage;
 * production route `/verification/report/:id/consistency` renders `EssayPage` + `OrphanConsistencyWorkspace`.
 */
export function OrphanDetectionPage() {
  const { id } = useParams<{ id: string }>();
  const { i18n } = useTranslation();
  const isVi = Boolean(i18n.language?.startsWith('vi'));
  const lang: 'vi' | 'en' = isVi ? 'vi' : 'en';
  const numericId = id ? parseInt(id, 10) : null;
  const essayId =
    numericId !== null && !isNaN(numericId) && numericId > 0 ? numericId : null;
  const { data: report, error } = useOrphanReport(essayId);

  const errorMessage =
    essayId === null
      ? isVi
        ? 'Mã báo cáo không hợp lệ.'
        : 'Invalid essay ID.'
      : error
        ? formatUserError(error, lang)
        : null;

  if (errorMessage) {
    return (
      <div
        data-testid="consistency-error-card"
        className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-6 sm:p-8 shadow-sm max-w-2xl mx-auto my-8"
      >
        <div className="flex items-start gap-4">
          <div className="h-12 w-12 rounded-2xl bg-amber-50 dark:bg-amber-950/70 border border-amber-200 dark:border-amber-800 flex items-center justify-center shrink-0">
            <AlertCircle className="h-6 w-6 text-amber-700 dark:text-amber-400" />
          </div>
          <div className="space-y-3 flex-1 min-w-0">
            <h2 className="font-display text-lg font-bold text-slate-900 dark:text-slate-100">
              {isVi ? 'Không thể tải kiểm tra nhất quán' : 'Unable to Load Consistency Check'}
            </h2>
            <p className="text-sm text-slate-600 dark:text-slate-400 leading-relaxed break-words">
              {errorMessage}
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
        <span className="ml-3 text-slate-600 dark:text-slate-400 text-sm">
          {isVi ? 'Đang tải dữ liệu trích dẫn...' : 'Loading citation data...'}
        </span>
      </div>
    );
  }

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

      {/* Shared Multi-Tab Diagnostic Navigation + Compact Score (BUG-19) */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <EssayActionBar essayId={id ?? ''} filename={report.filename} />
        <div className="flex flex-wrap items-center gap-2.5 text-xs text-slate-600 dark:text-slate-400">
          {report.cis && (
            <span
              data-testid="consistency-cis-pill"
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
            <GitCompare className="h-4 w-4 text-indigo-600 dark:text-indigo-400" />
            <span>
              {isVi
                ? `Đối chiếu trong bài & danh mục cuối bài · ${report.verdicts.length} mục`
                : `In-text & reference list check · ${report.verdicts.length} items`}
            </span>
          </div>
        </div>
      </div>

      {/* Non-Accusatory Academic Decision-Support Disclaimer (BUG-03) */}
      <DecisionSupportBanner variant="compact" lang={lang} />

      <OrphanConsistencyWorkspace report={report} embedded={false} />
    </div>
  );
}
