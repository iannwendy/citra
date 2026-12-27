import { useState } from 'react';
import type { SandboxInstantVerifyResponse, ValidationLabel, Verdict } from '@/api/client';
import {
  getMappingStatusDisplay,
  getVerdictDisplay,
  normalizeMappingStatusKey,
  normalizeVerdictKey,
} from '@/lib/academicTaxonomy';
import {
  extractObservedWebMeta,
  getCitationMarkerLabel,
  getRuleDisplayName,
  getSourceDisplayName,
  isLegalStatuteVerdict,
} from '@/lib/verdictExplanation';
import {
  AlertTriangle,
  CheckCircle2,
  Check,
  ChevronDown,
  Copy,
  ExternalLink,
  HelpCircle,
  Link2,
  Scale,
  XCircle,
} from 'lucide-react';
import {
  buildFallbackApaFromSource,
  buildFallbackBibtexFromSource,
  buildFieldDiffPills,
  formatSandboxExplanation,
  getStanceDisplay,
  localizeMappingNote,
  normalizeVenueDisplay,
  resolveSafeExternalSourceUrl,
  type SandboxVerdictWithStance,
} from './verdict';

interface Props {
  lang: 'en' | 'vi';
  instantResult: SandboxInstantVerifyResponse;
  rIdx: number;
  stale: boolean;
  onCopy: (text: string) => Promise<boolean>;
}
export function CitationResult({ lang, instantResult, rIdx, stale, onCopy }: Props) {
  const isVi = lang === 'vi';
  const r = instantResult.results[rIdx];
  const [isTechExpanded, setTechExpanded] = useState(false);
  const [copied, setCopied] = useState<'apa' | 'bibtex' | null>(null);
  const handleCopyCardCitation = async (kind: 'apa' | 'bibtex', text: string) => {
    if (await onCopy(text)) {
      setCopied(kind);
      window.setTimeout(() => setCopied((prev) => (prev === kind ? null : prev)), 2000);
    }
  };
  const renderVerdictPill = (
    label: string,
    triggeredRules: string[] | undefined,
    isInvalidInput?: boolean,
  ) => {
    if (isInvalidInput) {
      return (
        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-semibold border bg-amber-50 text-amber-800 border-amber-200 dark:bg-amber-950/70 dark:text-amber-200 dark:border-amber-800 max-w-full">
          <AlertTriangle className="h-3 w-3 shrink-0" aria-hidden="true" />
          <span>
            {isVi ? 'Đầu vào chưa phải định dạng trích dẫn' : 'Input does not look like a citation'}
          </span>
        </span>
      );
    }

    const canonical = normalizeVerdictKey(label);
    const display = getVerdictDisplay(label, lang);
    const isIncomplete =
      canonical === 'metadata_error' && Boolean(triggeredRules?.includes('R-INCOMPLETE-METADATA'));
    const isLegal =
      canonical === 'resource' && isLegalStatuteVerdict({ label, triggered_rules: triggeredRules });

    if (isLegal) {
      return (
        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-semibold border bg-indigo-50 text-indigo-700 border-indigo-200 dark:bg-indigo-950/70 dark:text-indigo-300 dark:border-indigo-800 max-w-full">
          <Scale className="h-3 w-3 shrink-0" aria-hidden="true" />
          <span>{isVi ? 'Văn bản Pháp luật' : 'Legal Statute'}</span>
        </span>
      );
    }

    if (isIncomplete) {
      return (
        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-semibold border bg-amber-50 text-amber-800 border-amber-200 dark:bg-amber-950/70 dark:text-amber-300 dark:border-amber-800 max-w-full">
          <AlertTriangle className="h-3 w-3 shrink-0" aria-hidden="true" />
          <span>{isVi ? 'Thiếu quy cách trích dẫn' : 'Incomplete Reference'}</span>
        </span>
      );
    }

    const Icon =
      canonical === 'verified'
        ? CheckCircle2
        : canonical === 'metadata_error'
          ? AlertTriangle
          : canonical === 'suspected_hallucination'
            ? XCircle
            : canonical === 'resource'
              ? Link2
              : HelpCircle;

    return (
      <span
        className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-semibold border max-w-full ${display.pillClass}`}
      >
        <Icon className="h-3 w-3 shrink-0" aria-hidden="true" />
        <span>{display.label}</span>
      </span>
    );
  };

  const rWithStance = r as SandboxVerdictWithStance;

  const isInvalid = Boolean(r.is_invalid_input);
  const isVer = !isInvalid && r.label === 'verified';
  const isRes = !isInvalid && r.label === 'resource';
  const isHalluc = !isInvalid && r.label === 'suspected_hallucination';
  const isRetracted =
    !isInvalid &&
    (Boolean(r.is_retracted || r.features?.is_retracted) ||
      (r.triggered_rules ?? []).includes('R-RETRACTED-PAPER'));
  const isUrlMismatch = !isInvalid && (r.triggered_rules ?? []).includes('R-URL-CONTENT-MISMATCH');

  const mappingKey = normalizeMappingStatusKey(r.mapping_status);
  const isLayer1Applicable = !isInvalid && mappingKey !== 'not_applicable';
  const hasL1Issue = isLayer1Applicable && mappingKey !== 'matched';
  const mappingDisplay = getMappingStatusDisplay(r.mapping_status, lang);

  const rawHtmlMeta = (r.html_meta ?? r.features?.html_meta ?? null) as Record<string, unknown> | null;
  const fallbackHtmlTitle =
    [
      rawHtmlMeta?.page_title,
      rawHtmlMeta?.citation_title,
      rawHtmlMeta?.og_title,
      rawHtmlMeta?.dc_title,
      rawHtmlMeta?.title,
      rawHtmlMeta?.observed_title,
    ]
      .find((val): val is string => typeof val === 'string' && val.trim().length > 0)
      ?.trim() ?? null;
  const extractedWeb = extractObservedWebMeta(r);
  const observedWeb = extractedWeb?.title
    ? extractedWeb
    : fallbackHtmlTitle
      ? {
          title: fallbackHtmlTitle,
          venue:
            extractedWeb?.venue ??
            (typeof rawHtmlMeta?.site_name === 'string' ? rawHtmlMeta.site_name : null),
          authors: extractedWeb?.authors ?? [],
          year: extractedWeb?.year ?? null,
          isArchived: extractedWeb?.isArchived ?? r.url_status === 'archived_alive',
        }
      : extractedWeb;
  const nonWebSources = (r.matched_sources ?? []).filter(
    (s) => s.source !== 'web_html_meta' && s.source !== 'wayback_html_meta',
  );
  const primarySource =
    (r.matched_source &&
    r.matched_source.source !== 'web_html_meta' &&
    r.matched_source.source !== 'wayback_html_meta'
      ? r.matched_source
      : null) ?? (nonWebSources.length > 0 ? nonWebSources[0] : null);
  const rawUrlStatus = r.url_status ?? r.features?.url_status;
  const hasArchiveFallback =
    Boolean(r.archive_url || r.features?.archive_url) ||
    (r.triggered_rules ?? []).includes('R-WAYBACK-ARCHIVED');
  const urlStatus =
    rawUrlStatus === 'archived_alive' ||
    (hasArchiveFallback && rawUrlStatus !== 'alive' && rawUrlStatus !== 'restricted_alive')
      ? 'archived_alive'
      : rawUrlStatus === 'alive' ||
          rawUrlStatus === 'restricted_alive' ||
          rawUrlStatus === 'dead_link' ||
          rawUrlStatus === 'fake_domain' ||
          rawUrlStatus === 'unchecked'
        ? rawUrlStatus
        : null;
  const markerDisplay =
    r.composite_label || r.sub_index || r.numeric_index != null
      ? getCitationMarkerLabel(r, r.index ? r.index - 1 : rIdx)
      : `#${r.index}`;

  const verdictForExplain: Verdict = {
    citation_id: `sandbox-${r.index}`,
    citation_raw: r.citation_raw,
    mapping_status: (r.mapping_status || 'matched') as Verdict['mapping_status'],
    mapping_confidence: 1,
    label: r.label as ValidationLabel,
    confidence: r.confidence ?? 1,
    reasoning: r.reasoning || '',
    triggered_rules: r.triggered_rules ?? [],
    mismatched_fields: r.mismatched_fields ?? [],
    matched_sources: r.matched_sources ?? (r.matched_source ? [r.matched_source] : []),
    url_status: r.url_status ?? r.features?.url_status ?? null,
    url_status_code: r.url_status_code ?? r.features?.url_status_code ?? null,
    archive_url: r.archive_url ?? r.features?.archive_url ?? null,
    cited_url: r.cited_url ?? null,
    html_meta: r.html_meta ?? r.features?.html_meta ?? null,
    is_retracted: isRetracted,
    composite_label: r.composite_label ?? null,
    numeric_index: r.numeric_index ?? null,
    sub_index: r.sub_index ?? null,
    features: r.features,
    is_overridden: false,
  };

  const rawExplanation = isVi ? r.reasoning_vi || r.reasoning : r.reasoning_en || r.reasoning;
  const explanationText = formatSandboxExplanation(rawExplanation, verdictForExplain, lang);

  const rulesList = r.triggered_rules ?? [];

  // [SANDBOX-05] NEVER show "Official source found" on suspected_hallucination cards
  const showObservedMeta =
    !isInvalid &&
    ((!isHalluc && Boolean(observedWeb || primarySource)) ||
      (isHalluc && isUrlMismatch && Boolean(observedWeb?.title)));

  // [SANDBOX-09] Confidence %, field-level diff pills, clickable DOI/source link, Copy Fixed APA / BibTeX
  const confidencePct =
    !isInvalid && typeof r.confidence === 'number' && r.confidence > 0
      ? Math.round(r.confidence * 100)
      : null;
  const diffPills = !isInvalid && !isHalluc ? buildFieldDiffPills(r, primarySource, lang) : [];
  const externalSourceLink =
    !isInvalid && !isHalluc ? resolveSafeExternalSourceUrl(primarySource) : null;
  const remediationEntry =
    instantResult.remediation?.entries?.find((entry) => entry.index === r.index) ??
    instantResult.remediation?.entries?.[rIdx];
  const fixedApaText =
    !isInvalid && !isHalluc
      ? r.remediated_apa?.trim() ||
        remediationEntry?.apa?.trim() ||
        remediationEntry?.remediated_text?.trim() ||
        buildFallbackApaFromSource(primarySource)
      : null;
  const cardBibtexText =
    !isInvalid && !isHalluc
      ? remediationEntry?.bibtex?.trim() || buildFallbackBibtexFromSource(primarySource, r.index)
      : null;

  // [SANDBOX-08] Stance & Best Evidence Sentence from claim_context
  const stanceLabelRaw = rWithStance.stance_label ?? r.features?.stance_label ?? null;
  const bestEvidenceSentence =
    rWithStance.best_evidence_sentence ?? r.features?.best_evidence_sentence ?? null;
  const stanceDisplay = !isInvalid ? getStanceDisplay(stanceLabelRaw, lang) : null;

  const localizedMappingNote = localizeMappingNote(r.mapping_note, lang);
  const normalizedVenue = normalizeVenueDisplay(observedWeb?.venue || primarySource?.venue);

  return (
    <div
      data-testid={`sandbox-result-card-${r.index}`}
      data-verdict-label={isInvalid ? 'invalid_input' : r.label}
      className={`min-w-0 [overflow-wrap:anywhere] p-4 sm:p-5 rounded-2xl border text-sm space-y-3 ${
        isInvalid
          ? 'bg-amber-50/40 dark:bg-amber-950/20 border-amber-200 dark:border-amber-800'
          : isHalluc || isRetracted
            ? 'bg-red-50/40 dark:bg-red-950/20 border-red-200 dark:border-red-800'
            : isRes && !hasL1Issue
              ? 'bg-violet-50/60 dark:bg-violet-950/25 border-violet-200 dark:border-violet-800'
              : !isVer || hasL1Issue
                ? 'bg-amber-50/40 dark:bg-amber-950/20 border-amber-200 dark:border-amber-800'
                : 'bg-emerald-50/30 dark:bg-emerald-950/20 border-emerald-200 dark:border-emerald-800'
      }`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2 font-semibold">
          <span>{markerDisplay}</span>
          {renderVerdictPill(r.label, r.triggered_rules, isInvalid)}
          {confidencePct !== null && (
            <span
              data-testid={`sandbox-confidence-pill-${r.index}`}
              className="px-2 py-0.5 rounded-full text-xs font-semibold bg-white/80 dark:bg-slate-900/80 text-slate-700 dark:text-slate-300 border border-slate-200/90 dark:border-slate-700"
            >
              {isVi ? `Tin cậy ${confidencePct}%` : `${confidencePct}% confidence`}
            </span>
          )}
          {isRetracted && (
            <span
              data-testid={`sandbox-retracted-pill-${r.index}`}
              className="px-2 py-0.5 rounded text-xs font-bold bg-red-600 text-white border border-red-700"
            >
              {isVi ? 'ĐÃ RÚT BÀI' : 'RETRACTED'}
            </span>
          )}
          {!isInvalid && urlStatus && (
            <span
              data-testid={`sandbox-url-status-${r.index}`}
              className={`px-2 py-0.5 rounded text-xs border ${
                isUrlMismatch
                  ? 'bg-amber-100 text-amber-800 border-amber-300 dark:bg-amber-950 dark:text-amber-300 dark:border-amber-800'
                  : urlStatus === 'unchecked'
                    ? 'bg-slate-100 text-slate-600 border-slate-200 dark:bg-slate-800 dark:text-slate-300 dark:border-slate-700'
                    : urlStatus === 'alive'
                      ? 'bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-950 dark:text-emerald-300 dark:border-emerald-800'
                      : urlStatus === 'restricted_alive' || urlStatus === 'archived_alive'
                        ? 'bg-amber-50 text-amber-800 border-amber-200 dark:bg-amber-950 dark:text-amber-300 dark:border-amber-800'
                        : 'bg-red-50 text-red-700 border-red-200 dark:bg-red-950 dark:text-red-300 dark:border-red-800'
              }`}
            >
              {isUrlMismatch
                ? isVi
                  ? 'Nội dung trang không khớp'
                  : 'Page content mismatch'
                : urlStatus === 'unchecked'
                  ? isVi
                    ? 'Đã khớp học thuật'
                    : 'Academic Match'
                  : urlStatus === 'alive'
                    ? isVi
                      ? 'Đường dẫn hoạt động'
                      : 'Link works'
                    : urlStatus === 'restricted_alive'
                      ? isVi
                        ? 'Trang web hạn chế truy cập tự động'
                        : 'Site restricts automated checks'
                      : urlStatus === 'archived_alive'
                        ? isVi
                          ? 'Bản lưu trữ web'
                          : 'Web archive copy'
                        : urlStatus === 'dead_link'
                          ? isVi
                            ? 'Liên kết không truy cập được'
                            : 'Link unreachable'
                          : isVi
                            ? 'Liên kết không hợp lệ'
                            : 'Invalid link'}
            </span>
          )}
          {isLayer1Applicable && (
            <span
              data-testid={`sandbox-layer1-badge-${r.index}`}
              className={`px-2 py-0.5 rounded text-xs font-medium ${
                hasL1Issue
                  ? 'bg-violet-600 text-white'
                  : 'bg-slate-200/80 dark:bg-slate-800 text-slate-700 dark:text-slate-300'
              }`}
            >
              {isVi ? 'Liên kết' : 'Link'}: {mappingDisplay.label}
            </span>
          )}
        </div>

        {!isInvalid && rulesList.length > 0 && (
          <button
            type="button"
            data-testid={`sandbox-tech-toggle-${r.index}`}
            aria-expanded={isTechExpanded}
            onClick={() => setTechExpanded((prev) => !prev)}
            className="inline-flex items-center gap-1 px-2 min-h-9 rounded-lg text-[13px] text-slate-600 dark:text-slate-300 hover:bg-slate-200/70 dark:hover:bg-slate-800 transition-colors cursor-pointer"
          >
            <span>{isVi ? 'Chi tiết kỹ thuật' : 'Technical details'}</span>
            <ChevronDown
              className={`h-3 w-3 transition-transform duration-200 ${
                isTechExpanded ? 'rotate-180' : ''
              }`}
              aria-hidden="true"
            />
          </button>
        )}
      </div>

      <p className="text-[15px] font-medium leading-relaxed text-foreground break-words [overflow-wrap:anywhere]">
        {r.citation_raw}
      </p>

      {/* Inline Field-Level Diff Pills ([SANDBOX-09]) */}
      {diffPills.length > 0 && (
        <div
          data-testid={`sandbox-diff-pills-${r.index}`}
          className="flex flex-wrap items-center gap-1.5"
        >
          {diffPills.map((pill) => (
            <span
              key={pill}
              className="inline-flex items-center px-2 py-0.5 rounded-md text-xs font-semibold bg-amber-100/90 text-amber-900 border border-amber-300/90 dark:bg-amber-950/70 dark:text-amber-200 dark:border-amber-800"
            >
              {pill}
            </span>
          ))}
        </div>
      )}

      {showObservedMeta && (
        <div
          data-testid={`sandbox-observed-meta-${r.index}`}
          className={`px-3.5 py-3 rounded-xl border text-[13px] space-y-1.5 ${
            isUrlMismatch
              ? 'bg-amber-100/70 dark:bg-amber-950/50 border-amber-300 dark:border-amber-800 text-amber-900 dark:text-amber-200'
              : isRes
                ? 'bg-white/80 dark:bg-slate-900/70 border-violet-200/80 dark:border-violet-800/70 text-slate-700 dark:text-slate-200'
                : 'bg-white/80 dark:bg-slate-900/70 border-slate-200/80 dark:border-slate-700/80 text-slate-700 dark:text-slate-200'
          }`}
        >
          {isUrlMismatch && observedWeb?.title ? (
            <div className="font-semibold">
              {isVi
                ? `Tiêu đề trang đích thực tế: "${observedWeb.title}"`
                : `Observed web page title: "${observedWeb.title}"`}
            </div>
          ) : !isHalluc && (observedWeb?.title || primarySource?.title) ? (
            <div className="font-semibold">
              {observedWeb?.title
                ? isVi
                  ? 'Thông tin trên trang web: '
                  : 'Found on web page: '
                : isVi
                  ? 'Thông tin bài báo gốc: '
                  : 'Official source found: '}
              {observedWeb?.title || primarySource?.title}
            </div>
          ) : null}
          {!isHalluc && (
            <div className="text-xs text-slate-500 dark:text-slate-400">
              {[
                (observedWeb?.authors?.length
                  ? observedWeb.authors.join(', ')
                  : primarySource?.authors?.join(', ')) || null,
                observedWeb?.year || primarySource?.year || null,
                normalizedVenue,
                primarySource?.source
                  ? getSourceDisplayName(primarySource.source, lang, {
                      triggered_rules: r.triggered_rules,
                      external_ids: primarySource.external_ids,
                      venue: primarySource.venue,
                      title: primarySource.title,
                    })
                  : observedWeb
                    ? getSourceDisplayName(
                        observedWeb.isArchived ? 'wayback_html_meta' : 'web_html_meta',
                        lang,
                      )
                    : null,
              ]
                .filter(Boolean)
                .join(' · ')}
            </div>
          )}
        </div>
      )}

      {/* Claim vs. Abstract Stance & Best Evidence Strip ([SANDBOX-08]) */}
      {(stanceDisplay || bestEvidenceSentence) && (
        <div
          data-testid={`sandbox-stance-evidence-${r.index}`}
          className="px-2.5 py-2 rounded-lg border border-slate-200/90 dark:border-slate-700/90 bg-white/80 dark:bg-slate-900/70 space-y-1"
        >
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
              {isVi ? 'Đối chiếu nhận định' : 'Claim vs. Abstract'}
            </span>
            {stanceDisplay && (
              <span
                className={`px-2 py-0.5 rounded-full text-xs font-semibold border ${stanceDisplay.className}`}
              >
                {stanceDisplay.label}
              </span>
            )}
          </div>
          {bestEvidenceSentence && (
            <p className="text-[13px] italic text-slate-700 dark:text-slate-200 leading-relaxed">
              “{bestEvidenceSentence}”
            </p>
          )}
        </div>
      )}

      <p className="text-[13px] text-slate-600 dark:text-slate-300 break-words [overflow-wrap:anywhere] leading-relaxed">
        {explanationText}
        {isLayer1Applicable && localizedMappingNote ? ` · ${localizedMappingNote}` : ''}
      </p>

      {/* Scholarly Action Row: Clickable DOI/Source + Copy Fixed APA + Copy BibTeX ([SANDBOX-09/12]) */}
      {!stale && (externalSourceLink || fixedApaText || cardBibtexText) && (
        <div className="flex flex-wrap items-center gap-2 pt-1">
          {externalSourceLink && (
            <a
              href={externalSourceLink.href}
              target="_blank"
              rel="noopener noreferrer"
              data-testid={`sandbox-source-link-${r.index}`}
              className="inline-flex items-center gap-1.5 px-3 py-2 min-h-10 max-w-full rounded-lg border border-slate-200 dark:border-slate-700 bg-white/90 dark:bg-slate-900 text-xs font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors"
            >
              <ExternalLink className="h-3 w-3 shrink-0" aria-hidden="true" />
              <span className="min-w-0 max-w-[15rem] truncate">{externalSourceLink.label}</span>
            </a>
          )}
          {fixedApaText && (
            <button
              type="button"
              data-testid={`sandbox-copy-apa-${r.index}`}
              onClick={() => void handleCopyCardCitation('apa', fixedApaText)}
              className="inline-flex items-center gap-1.5 px-3 py-2 min-h-10 max-w-full rounded-lg border border-slate-200 dark:border-slate-700 bg-white/90 dark:bg-slate-900 text-xs font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer"
            >
              {copied === 'apa' ? (
                <Check
                  className="h-3 w-3 text-emerald-600 dark:text-emerald-300 shrink-0"
                  aria-hidden="true"
                />
              ) : (
                <Copy className="h-3 w-3 shrink-0" aria-hidden="true" />
              )}
              <span>
                {copied === 'apa'
                  ? isVi
                    ? 'Đã chép APA!'
                    : 'Copied APA!'
                  : isVi
                    ? 'Chép APA chuẩn'
                    : 'Copy Fixed APA'}
              </span>
            </button>
          )}
          {cardBibtexText && (
            <button
              type="button"
              data-testid={`sandbox-copy-card-bibtex-${r.index}`}
              onClick={() => void handleCopyCardCitation('bibtex', cardBibtexText)}
              className="inline-flex items-center gap-1.5 px-3 py-2 min-h-10 max-w-full rounded-lg border border-slate-200 dark:border-slate-700 bg-white/90 dark:bg-slate-900 text-xs font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer"
            >
              {copied === 'bibtex' ? (
                <Check
                  className="h-3 w-3 text-emerald-600 dark:text-emerald-300 shrink-0"
                  aria-hidden="true"
                />
              ) : (
                <Copy className="h-3 w-3 shrink-0" aria-hidden="true" />
              )}
              <span>
                {copied === 'bibtex'
                  ? isVi
                    ? 'Đã chép BibTeX!'
                    : 'Copied BibTeX!'
                  : isVi
                    ? 'Chép BibTeX'
                    : 'Copy BibTeX'}
              </span>
            </button>
          )}
        </div>
      )}

      {!isInvalid && isTechExpanded && rulesList.length > 0 && (
        <div
          data-testid={`sandbox-tech-panel-${r.index}`}
          className="mt-1.5 pt-2 border-t border-slate-200/80 dark:border-slate-800 space-y-1.5 text-[13px]"
        >
          <div className="font-semibold text-xs uppercase tracking-wider text-slate-500 dark:text-slate-400">
            {isVi ? 'Chi tiết các bước đối chiếu' : 'Verification Checks Applied'}
          </div>
          <ul className="space-y-1">
            {Array.from(
              new Set(rulesList.map((rule) => getRuleDisplayName(rule, lang)).filter(Boolean)),
            ).map((ruleLabel) => (
              <li
                key={ruleLabel}
                className="flex items-start gap-2 text-slate-600 dark:text-slate-300 leading-relaxed"
              >
                <span
                  aria-hidden="true"
                  className="mt-1.5 h-1.5 w-1.5 rounded-full bg-indigo-500/80 dark:bg-indigo-400/80 shrink-0"
                />
                <span>{ruleLabel}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
