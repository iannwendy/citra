import { ArrowUpDown } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Select } from '@/components/ui/select';
import { resolveAcademicLang } from '@/lib/academicTaxonomy';
import { cn } from '@/lib/utils';
import {
  DEFAULT_ESSAY_SORT,
  isValidEssaySortOption,
  type EssaySortOption,
} from '@/lib/essaySort';

interface EssaySortSelectProps {
  value: EssaySortOption;
  onChange: (next: EssaySortOption) => void;
  className?: string;
}

export function EssaySortSelect({
  value,
  onChange,
  className,
}: EssaySortSelectProps) {
  const { t, i18n } = useTranslation();
  const lang = resolveAcademicLang(i18n.resolvedLanguage || i18n.language);
  const isCustomSort = value !== DEFAULT_ESSAY_SORT;

  return (
    <div
      className={cn(
        'relative w-full sm:w-auto sm:min-w-[232px] shrink-0',
        className,
      )}
    >
      <ArrowUpDown
        className={cn(
          'pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 z-10 h-3.5 w-3.5 transition-colors',
          isCustomSort
            ? 'text-slate-900 dark:text-slate-100'
            : 'text-slate-400 dark:text-slate-500',
        )}
        aria-hidden="true"
      />
      <Select
        data-testid="essay-sort-select"
        aria-label={t('dashboard.sortAriaLabel')}
        value={value}
        onChange={(e) => {
          if (isValidEssaySortOption(e.target.value)) {
            onChange(e.target.value);
          }
        }}
        wrapperClassName="w-full"
        className={cn(
          'h-9 w-full pl-8 pr-9 py-1.5 text-xs font-mono rounded-xl bg-white dark:bg-slate-950 border-slate-200 dark:border-slate-800 focus-visible:ring-focus-ring',
          isCustomSort &&
            'border-slate-400 dark:border-slate-600 bg-slate-100/70 dark:bg-slate-900 text-slate-900 dark:text-slate-100 font-semibold',
        )}
      >
        <option value="date_desc">{t('dashboard.sortDateDesc')}</option>
        <option value="date_asc">{t('dashboard.sortDateAsc')}</option>
        <option value="name_asc">{t('dashboard.sortNameAsc')}</option>
        <option value="name_desc">{t('dashboard.sortNameDesc')}</option>
        <option value="cis_desc">
          {lang === 'vi'
            ? 'Điểm trích dẫn: Cao → Thấp'
            : 'Citation Score: High → Low'}
        </option>
        <option value="cis_asc">
          {lang === 'vi'
            ? 'Điểm trích dẫn: Thấp → Cao'
            : 'Citation Score: Low → High'}
        </option>
        <option value="pages_desc">{t('dashboard.sortPagesDesc')}</option>
        <option value="pages_asc">{t('dashboard.sortPagesAsc')}</option>
      </Select>
    </div>
  );
}
