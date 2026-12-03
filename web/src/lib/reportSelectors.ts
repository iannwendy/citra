/**
 * CITRA — Canonical Single-Source-of-Truth Report Selectors & Vietnamese Search Normalizer
 *
 * Eliminates count drift across EssayPage, OrphanDetectionPage, CitationGraphView,
 * HistoryPage, and DashboardPage (RC-4, [HIST-01], [REPORT-01/09], [SUBPAGE-01/02/07]).
 */

import type { AnalysisReport, Citation, ValidationLabel, Verdict } from '@/api/client';
import {
  normalizeMappingStatusKey,
  normalizeVerdictKey,
  type CanonicalMappingStatusKey,
} from '@/lib/academicTaxonomy';
import { isUrlResource } from '@/lib/verdictExplanation';

// ============================================================================
// 1. NFD/NFC & Accent-Insensitive Vietnamese Search Normalizer ([HIST-01])
// ============================================================================

/**
 * Normalizes macOS NFD vs Windows/Web NFC filenames and removes Vietnamese
 * diacritics (including `đ`/`Đ` -> `d`) for reliable accent-insensitive search.
 */
export function normalizeVietnameseSearch(value: string | null | undefined): string {
  return String(value ?? '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/[đĐ]/g, 'd')
    .toLowerCase()
    .trim();
}

export function matchesVietnameseSearch(
  haystack: string | null | undefined,
  needle: string | null | undefined,
): boolean {
  const normNeedle = normalizeVietnameseSearch(needle);
  if (!normNeedle) return true;
  return normalizeVietnameseSearch(haystack).includes(normNeedle);
}

// ============================================================================
// 2. Canonical Report Issue Summary Selector (RC-4)
// ============================================================================

export function getEffectiveVerdictKey(
  v: Pick<Verdict, 'citation_raw' | 'label' | 'triggered_rules'>,
): ValidationLabel {
  if (isUrlResource(v)) return 'resource';
  return normalizeVerdictKey(v.label) as ValidationLabel;
}

const BROKEN_LINK_RULES = new Set([
  'R-URL-CONTENT-MISMATCH',
  'R-DEAD-URL',
  'R-BROKEN-LINK',
  'R-FAKE-URL',
]);

export function isBrokenLinkVerdict(
  v: Pick<Verdict, 'url_status' | 'triggered_rules' | 'features'>,
): boolean {
  const urlSt = v.url_status ?? v.features?.url_status ?? null;
  if (urlSt === 'dead_link' || urlSt === 'fake_domain') return true;
  const rules = v.triggered_rules ?? [];
  return rules.some((rule) => BROKEN_LINK_RULES.has(rule));
}

export function isLinkingIssueStatus(status?: string | null): boolean {
  if (!status) return false;
  const key = normalizeMappingStatusKey(status);
  return key !== 'matched' && key !== 'not_applicable';
}

export function isSourceIssueVerdict(
  v: Pick<Verdict, 'citation_raw' | 'label' | 'triggered_rules'>,
): boolean {
  const key = getEffectiveVerdictKey(v);
  return (
    key === 'suspected_hallucination' ||
    key === 'metadata_error' ||
    key === 'unresolved'
  );
}

export function isActionableVerdict(v: Verdict): boolean {
  if (isSourceIssueVerdict(v)) return true;
  if (isBrokenLinkVerdict(v)) return true;
  return isLinkingIssueStatus(v.mapping_status);
}

export function isReportUnscannable(report?: AnalysisReport | null): boolean {
  if (!report) return false;
  const diag = report.document_diagnostics;
  const verdicts = Array.isArray(report.verdicts) ? report.verdicts : [];
  const extracted = Array.isArray(report.extracted_citations)
    ? report.extracted_citations
    : [];
  const lowerName = (report.filename || '').toLowerCase();
  const isStructuredRefFile = lowerName.endsWith('.bib') || lowerName.endsWith('.ris');

  return Boolean(
    report.cis?.is_unscannable ||
      diag?.is_unscannable ||
      (diag?.is_scanned_pdf && verdicts.length === 0) ||
      (!lowerName.endsWith('.docx') &&
        !isStructuredRefFile &&
        (report.num_pages ?? 0) > 0 &&
        verdicts.length === 0 &&
        extracted.length === 0),
  );
}

export interface ReportLinkingBreakdown {
  missingReference: number;
  uncitedReference: number;
  inTextMismatch: number;
  duplicateReference: number;
  ambiguousMapping: number;
  styleInconsistent: number;
  unresolvedLink: number;
  matched: number;
  notApplicable: number;
}

export interface ReportIssueSummary {
  sourceIssuesCount: number;
  brokenLinksCount: number;
  linkingIssuesCount: number;
  actionableVerdictCount: number;
  totalActionableCount: number;
  isUnscannable: boolean;
  hasZeroCitations: boolean;
  isCleanConsistency: boolean;
  totalVerdicts: number;
  verifiedCount: number;
  metadataErrorCount: number;
  suspectedHallucinationCount: number;
  unresolvedSourceCount: number;
  resourceCount: number;
  linkingBreakdown: ReportLinkingBreakdown;
}

function normTextKey(raw?: string | null): string {
  return String(raw ?? '').trim().replace(/\s+/g, ' ').toLowerCase();
}

function incrementLinkingBucket(
  breakdown: ReportLinkingBreakdown,
  key: CanonicalMappingStatusKey,
): void {
  switch (key) {
    case 'matched':
      breakdown.matched += 1;
      break;
    case 'missing_reference':
      breakdown.missingReference += 1;
      break;
    case 'uncited_reference':
      breakdown.uncitedReference += 1;
      break;
    case 'in_text_mismatch':
      breakdown.inTextMismatch += 1;
      break;
    case 'duplicate_reference':
      breakdown.duplicateReference += 1;
      break;
    case 'ambiguous_mapping':
      breakdown.ambiguousMapping += 1;
      break;
    case 'style_inconsistent':
      breakdown.styleInconsistent += 1;
      break;
    case 'not_applicable':
      breakdown.notApplicable += 1;
      break;
    case 'unresolved':
      breakdown.unresolvedLink += 1;
      break;
  }
}

export function selectReportIssueSummary(
  report?: AnalysisReport | null,
): ReportIssueSummary {
  const breakdown: ReportLinkingBreakdown = {
    missingReference: 0,
    uncitedReference: 0,
    inTextMismatch: 0,
    duplicateReference: 0,
    ambiguousMapping: 0,
    styleInconsistent: 0,
    unresolvedLink: 0,
    matched: 0,
    notApplicable: 0,
  };

  if (!report) {
    return {
      sourceIssuesCount: 0,
      brokenLinksCount: 0,
      linkingIssuesCount: 0,
      actionableVerdictCount: 0,
      totalActionableCount: 0,
      isUnscannable: false,
      hasZeroCitations: true,
      isCleanConsistency: false,
      totalVerdicts: 0,
      verifiedCount: 0,
      metadataErrorCount: 0,
      suspectedHallucinationCount: 0,
      unresolvedSourceCount: 0,
      resourceCount: 0,
      linkingBreakdown: breakdown,
    };
  }

  const verdicts: Verdict[] = Array.isArray(report.verdicts) ? report.verdicts : [];
  const extracted: Citation[] = Array.isArray(report.extracted_citations)
    ? report.extracted_citations
    : [];
  const references: Citation[] = Array.isArray(report.references)
    ? report.references
    : [];

  let verifiedCount = 0;
  let metadataErrorCount = 0;
  let suspectedHallucinationCount = 0;
  let unresolvedSourceCount = 0;
  let resourceCount = 0;
  let brokenLinksCount = 0;
  let actionableVerdictCount = 0;
  let verdictLinkingIssuesCount = 0;

  const seenOrphanText = new Set<string>();
  const seenUncitedText = new Set<string>();
  const seenUncitedRefId = new Set<string>();

  for (const v of verdicts) {
    const key = getEffectiveVerdictKey(v);
    if (key === 'verified') verifiedCount += 1;
    else if (key === 'metadata_error') metadataErrorCount += 1;
    else if (key === 'suspected_hallucination') suspectedHallucinationCount += 1;
    else if (key === 'resource') resourceCount += 1;
    else unresolvedSourceCount += 1;

    const broken = isBrokenLinkVerdict(v);
    if (broken) brokenLinksCount += 1;

    const hasExplicitMapping = Boolean(v.mapping_status);
    const mapKey = hasExplicitMapping ? normalizeMappingStatusKey(v.mapping_status) : null;
    if (mapKey) {
      incrementLinkingBucket(breakdown, mapKey);
    }

    const hasLinkingIssue = mapKey != null && mapKey !== 'matched' && mapKey !== 'not_applicable';
    if (hasLinkingIssue) {
      verdictLinkingIssuesCount += 1;
      const rawKey = normTextKey(v.citation_raw);
      if (mapKey === 'missing_reference' || mapKey === 'in_text_mismatch') {
        if (rawKey) seenOrphanText.add(rawKey);
      } else if (mapKey === 'uncited_reference') {
        if (rawKey) seenUncitedText.add(rawKey);
        const refId = v.citation_link?.reference_id || v.citation_id;
        if (refId) seenUncitedRefId.add(refId);
      }
    }

    if (
      key === 'metadata_error' ||
      key === 'suspected_hallucination' ||
      key === 'unresolved' ||
      broken ||
      hasLinkingIssue
    ) {
      actionableVerdictCount += 1;
    }
  }

  // Deduplicated extra in-text orphan citations not already covered by verdicts
  let extraLinkingIssues = 0;
  for (const c of extracted) {
    if (!c.mapping_status) continue;
    const mapKey = normalizeMappingStatusKey(c.mapping_status);
    if (mapKey !== 'missing_reference' && mapKey !== 'in_text_mismatch') continue;
    const rawKey = normTextKey(c.raw_text);
    if (rawKey && seenOrphanText.has(rawKey)) continue;
    if (rawKey) seenOrphanText.add(rawKey);
    incrementLinkingBucket(breakdown, mapKey);
    extraLinkingIssues += 1;
  }

  // Deduplicated extra uncited bibliography references not already covered by verdicts
  for (const r of references) {
    const isUncited =
      r.cited_in_text_count === 0 ||
      (r.mapping_status != null &&
        normalizeMappingStatusKey(r.mapping_status) === 'uncited_reference');
    if (!isUncited) continue;
    const rawKey = normTextKey(r.raw_text);
    const refId = r.reference_id || (r.id != null ? String(r.id) : '');
    if ((rawKey && seenUncitedText.has(rawKey)) || (refId && seenUncitedRefId.has(refId))) {
      continue;
    }
    if (rawKey) seenUncitedText.add(rawKey);
    if (refId) seenUncitedRefId.add(refId);
    incrementLinkingBucket(breakdown, 'uncited_reference');
    extraLinkingIssues += 1;
  }

  const sourceIssuesCount =
    metadataErrorCount + suspectedHallucinationCount + unresolvedSourceCount;
  const linkingIssuesCount = verdictLinkingIssuesCount + extraLinkingIssues;
  const totalActionableCount = actionableVerdictCount + extraLinkingIssues;
  const isUnscannable = isReportUnscannable(report);
  const hasZeroCitations =
    verdicts.length === 0 &&
    (report.num_citations ?? 0) === 0 &&
    extracted.length === 0 &&
    references.length === 0;
  const isCleanConsistency =
    !isUnscannable && !hasZeroCitations && linkingIssuesCount === 0;

  return {
    sourceIssuesCount,
    brokenLinksCount,
    linkingIssuesCount,
    actionableVerdictCount,
    totalActionableCount,
    isUnscannable,
    hasZeroCitations,
    isCleanConsistency,
    totalVerdicts: verdicts.length,
    verifiedCount,
    metadataErrorCount,
    suspectedHallucinationCount,
    unresolvedSourceCount,
    resourceCount,
    linkingBreakdown: breakdown,
  };
}
