import { Search, RotateCcw } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { cn } from '@/lib/utils';
import type { CitationMappingStatus, ValidationLabel } from '@/api/client';
import { getMappingStatusDisplay, getVerdictDisplay } from '@/lib/academicTaxonomy';

/* ============================================================
   Filter Configuration (shared with parent)
   ============================================================ */

export const STATUS_FILTERS: {
  value: CitationMappingStatus;
  label: string;
  labelVi: string;
  dotColor: string;
}[] = [
  { value: 'matched', label: getMappingStatusDisplay('matched', 'en').label, labelVi: getMappingStatusDisplay('matched', 'vi').label, dotColor: 'bg-emerald-500' },
  { value: 'missing_reference', label: getMappingStatusDisplay('missing_reference', 'en').label, labelVi: getMappingStatusDisplay('missing_reference', 'vi').label, dotColor: 'bg-red-500' },
  { value: 'uncited_reference', label: getMappingStatusDisplay('uncited_reference', 'en').label, labelVi: getMappingStatusDisplay('uncited_reference', 'vi').label, dotColor: 'bg-amber-500' },
  { value: 'in_text_mismatch', label: getMappingStatusDisplay('in_text_mismatch', 'en').label, labelVi: getMappingStatusDisplay('in_text_mismatch', 'vi').label, dotColor: 'bg-amber-500' },
  { value: 'duplicate_reference', label: getMappingStatusDisplay('duplicate_reference', 'en').label, labelVi: getMappingStatusDisplay('duplicate_reference', 'vi').label, dotColor: 'bg-orange-500' },
  { value: 'ambiguous_mapping', label: getMappingStatusDisplay('ambiguous_mapping', 'en').label, labelVi: getMappingStatusDisplay('ambiguous_mapping', 'vi').label, dotColor: 'bg-amber-500' },
  { value: 'style_inconsistent', label: getMappingStatusDisplay('style_inconsistent', 'en').label, labelVi: getMappingStatusDisplay('style_inconsistent', 'vi').label, dotColor: 'bg-violet-500' },
  { value: 'unresolved', label: getMappingStatusDisplay('unresolved', 'en').label, labelVi: getMappingStatusDisplay('unresolved', 'vi').label, dotColor: 'bg-slate-400' },
];

export const LABEL_FILTERS: {
  value: ValidationLabel;
  label: string;
  labelVi: string;
  dotColor: string;
}[] = [
  { value: 'verified', label: getVerdictDisplay('verified', 'en').label, labelVi: getVerdictDisplay('verified', 'vi').label, dotColor: 'bg-emerald-500' },
  { value: 'metadata_error', label: getVerdictDisplay('metadata_error', 'en').label, labelVi: getVerdictDisplay('metadata_error', 'vi').label, dotColor: 'bg-amber-500' },
  { value: 'suspected_hallucination', label: getVerdictDisplay('suspected_hallucination', 'en').label, labelVi: getVerdictDisplay('suspected_hallucination', 'vi').label, dotColor: 'bg-red-500' },
  { value: 'unresolved', label: getVerdictDisplay('unresolved', 'en').label, labelVi: getVerdictDisplay('unresolved', 'vi').label, dotColor: 'bg-slate-400' },
  { value: 'resource', label: getVerdictDisplay('resource', 'en').label, labelVi: getVerdictDisplay('resource', 'vi').label, dotColor: 'bg-violet-500' },
];

export type ViewMode = 'integrity' | 'source' | 'combined';

export interface CitationGraphStats {
  total: number;
  integrityCounts: Partial<Record<CitationMappingStatus, number>>;
  sourceCounts: Partial<Record<ValidationLabel, number>>;
  overridden: number;
  domainExc: number;
}

export interface CitationGraphControlsProps {
  searchQuery: string;
  onSearchChange: (q: string) => void;
  viewMode: ViewMode;
  onViewModeChange: (m: ViewMode) => void;
  statusFilters: Set<CitationMappingStatus>;
  onToggleStatus: (s: CitationMappingStatus) => void;
  labelFilters: Set<ValidationLabel>;
  onToggleLabel: (l: ValidationLabel) => void;
  filteredCount: number;
  stats: CitationGraphStats;
  hasFilters: boolean;
  onClearFilters: () => void;
}

export function CitationGraphControls({
  searchQuery,
  onSearchChange,
  viewMode,
  onViewModeChange,
  statusFilters,
  onToggleStatus,
  labelFilters,
  onToggleLabel,
  filteredCount,
  stats,
  hasFilters,
  onClearFilters,
}: CitationGraphControlsProps) {
  const { i18n } = useTranslation();
  const isVi = i18n.language?.startsWith('vi');
  const visibleStatusFilters = STATUS_FILTERS.filter(
    (f) => (stats.integrityCounts[f.value] ?? 0) > 0 || statusFilters.has(f.value),
  );
  const visibleLabelFilters = LABEL_FILTERS.filter(
    (f) => (stats.sourceCounts[f.value] ?? 0) > 0 || labelFilters.has(f.value),
  );

  return (
    <div className="space-y-3 w-full min-w-0">
      {/* Row 1: Search Input + Segmented View Mode Toggle */}
      <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2.5 w-full min-w-0">
        <div className="relative flex-1 min-w-0">
          <Search
            className="absolute left-3 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-slate-500 dark:text-slate-400 pointer-events-none"
            aria-hidden="true"
          />
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => onSearchChange(e.target.value)}
            placeholder={
              isVi
                ? 'Tìm theo tác giả, tiêu đề, năm, [#]...'
                : 'Search by author, title, year, [#]...'
            }
            aria-label={isVi ? 'Tìm kiếm trích dẫn' : 'Search citations'}
            className="w-full h-9 pl-9 pr-3 rounded-xl text-xs sm:text-sm bg-white dark:bg-[#181612] border border-slate-300 dark:border-[#38332B] text-slate-900 dark:text-[#F5F2EB] placeholder:text-slate-500 dark:placeholder:text-[#A8A194] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring focus-visible:border-primary"
          />
        </div>

        <div className="flex items-center justify-between sm:justify-end gap-2 shrink-0">
          <div
            role="group"
            aria-label={isVi ? 'Chế độ xem trích dẫn' : 'Citation view mode'}
            className="inline-flex bg-slate-200/75 dark:bg-[#1C1A15] rounded-xl p-0.5 border border-slate-300/80 dark:border-[#353028]"
          >
            {(['combined', 'integrity', 'source'] as ViewMode[]).map((mode) => (
              <button
                key={mode}
                type="button"
                onClick={() => onViewModeChange(mode)}
                aria-pressed={viewMode === mode}
                className={cn(
                  'px-2.5 py-1 text-[11px] font-mono rounded-lg transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring',
                  viewMode === mode
                    ? 'bg-white dark:bg-[#2A2620] text-slate-900 dark:text-[#FBFAF6] shadow-sm font-bold'
                    : 'text-slate-600 dark:text-[#BDB6A8] hover:text-slate-900 dark:hover:text-[#FBFAF6]',
                )}
              >
                {mode === 'combined'
                  ? isVi
                    ? 'Tất cả tầng'
                    : 'All Layers'
                  : mode === 'integrity'
                    ? isVi
                      ? 'Tầng 1 Liên kết'
                      : 'L1 Mapping'
                    : isVi
                      ? 'Tầng 2 Nguồn'
                      : 'L2 Source'}
              </button>
            ))}
          </div>

          {hasFilters && (
            <button
              type="button"
              onClick={onClearFilters}
              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-xl text-[11px] font-mono font-semibold text-slate-800 dark:text-[#F5F2EB] bg-slate-100 dark:bg-[#25221C] border border-slate-300 dark:border-[#423C32] hover:bg-slate-200 dark:hover:bg-[#302C24] transition-colors cursor-pointer shrink-0 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring"
            >
              <RotateCcw className="h-3 w-3" />
              <span>{isVi ? 'Đặt lại' : 'Reset'}</span>
            </button>
          )}
        </div>
      </div>

      {/* Row 2: Active Category Filter Pills (only non-zero counts shown to prevent mobile clutter) */}
      <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
        <span className="text-[11px] font-mono font-semibold text-slate-600 dark:text-[#BDB6A8] mr-1">
          {isVi ? `Hiển thị ${filteredCount}/${stats.total}:` : `Showing ${filteredCount}/${stats.total}:`}
        </span>

        {(viewMode === 'integrity' || viewMode === 'combined') &&
          visibleStatusFilters.map((f) => {
            const count = stats.integrityCounts[f.value] ?? 0;
            const active = statusFilters.has(f.value);
            return (
              <button
                key={`status-${f.value}`}
                type="button"
                onClick={() => onToggleStatus(f.value)}
                aria-pressed={active}
                className={cn(
                  'inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-[11px] font-mono transition-colors border cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring focus-visible:ring-offset-1',
                  active
                    ? 'border-primary bg-primary text-primary-foreground font-semibold shadow-sm'
                    : 'border-slate-300 dark:border-[#3C372E] bg-white dark:bg-[#181612] text-slate-800 dark:text-[#EAE5DA] hover:border-slate-400 dark:hover:border-[#5C5548]',
                )}
              >
                <span
                  className={cn(
                    'w-1.5 h-1.5 rounded-full shrink-0',
                    active ? 'bg-current' : f.dotColor,
                  )}
                />
                <span>{isVi ? f.labelVi : f.label}</span>
                <span
                  className={cn(
                    'text-[10px]',
                    active ? 'text-current opacity-80' : 'text-slate-600 dark:text-[#BDB6A8]',
                  )}
                >
                  ({count})
                </span>
              </button>
            );
          })}

        {(viewMode === 'source' || viewMode === 'combined') &&
          visibleLabelFilters.map((f) => {
            const count = stats.sourceCounts[f.value] ?? 0;
            const active = labelFilters.has(f.value);
            return (
              <button
                key={`label-${f.value}`}
                type="button"
                data-testid={`graph-label-filter-${f.value}`}
                onClick={() => onToggleLabel(f.value)}
                aria-pressed={active}
                className={cn(
                  'inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-[11px] font-mono transition-colors border cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring focus-visible:ring-offset-1',
                  active
                    ? 'border-primary bg-primary text-primary-foreground font-semibold shadow-sm'
                    : 'border-slate-300 dark:border-[#3C372E] bg-white dark:bg-[#181612] text-slate-800 dark:text-[#EAE5DA] hover:border-slate-400 dark:hover:border-[#5C5548]',
                )}
              >
                <span
                  className={cn(
                    'w-1.5 h-1.5 rounded-full shrink-0',
                    active ? 'bg-current' : f.dotColor,
                  )}
                />
                <span>{isVi ? f.labelVi : f.label}</span>
                <span
                  className={cn(
                    'text-[10px]',
                    active ? 'text-current opacity-80' : 'text-slate-600 dark:text-[#BDB6A8]',
                  )}
                >
                  ({count})
                </span>
              </button>
            );
          })}
      </div>
    </div>
  );
}
