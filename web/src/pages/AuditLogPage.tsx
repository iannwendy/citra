import { useEffect, useState, useCallback, useMemo } from 'react';
import { useTranslation } from 'react-i18next';
import {
  FileText,
  Search,
  AlertCircle,
  Loader2,
  X,
  ChevronLeft,
  ChevronRight,
  ArrowRight,
  ExternalLink,
  MessageSquareQuote,
  RefreshCw,
  Download,
  Link2,
  User as UserIcon,
  ShieldCheck,
  Globe,
} from 'lucide-react';
import { Link } from 'react-router-dom';
import { useDebounce } from '@/hooks/useDebounce';
import { useToast } from '@/contexts/ToastContext';
import { Button } from '@/components/ui/button';
import { api, type AuditLogEntry, type SecurityAuditEvent } from '@/api/client';
import {
  formatLocalizedDateTime,
  formatUserError,
  getMappingStatusDisplay,
  getVerdictDisplay,
  normalizeVerdictKey,
  resolveAcademicLang,
  type AcademicLang,
  type CanonicalVerdictKey,
} from '@/lib/academicTaxonomy';
import { Card } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Select } from '@/components/ui/select';
import { Badge } from '@/components/ui/badge';
import { Alert, AlertDescription } from '@/components/ui/alert';
import {
  StudioWindowHeader,
  SlidingFilterPills,
} from '@/components/ui/studio-visuals';
import { NumberPopIn } from '@/components/ui/transitions';

/**
 * AuditLogPage — Visual Citation Review Log & Security Events Studio for administrators.
 *
 * Tab 1 ("Citation Reviews"): reviewer decisions, server-side new_label filtering ([ADMIN-09]),
 * canonical verdict transitions, notes, CSV export, and report deep links.
 * Tab 2 ("Security & Admin Events"): append-only security/admin events wired to
 * `api.getSecurityEvents()` ([ADMIN-01]) with actor search & action filter.
 */
export const AUDIT_PAGE_SIZE = 25;

type AuditTabKey = 'reviews' | 'security';
type VerdictFilterKey = 'all' | CanonicalVerdictKey;

const SECURITY_ACTION_LABELS: Record<
  string,
  { en: string; vi: string; tone: 'neutral' | 'emerald' | 'amber' | 'rose' | 'violet' }
> = {
  user_created: { en: 'User Created', vi: 'Tạo tài khoản', tone: 'emerald' },
  user_updated: { en: 'User Updated', vi: 'Cập nhật tài khoản', tone: 'neutral' },
  user_deleted: { en: 'User Deleted', vi: 'Xóa tài khoản', tone: 'rose' },
  promo_created: { en: 'Promo Created', vi: 'Tạo mã giảm giá', tone: 'emerald' },
  promo_updated: { en: 'Promo Updated', vi: 'Cập nhật mã giảm giá', tone: 'neutral' },
  promo_deleted: { en: 'Promo Deleted', vi: 'Xóa mã giảm giá', tone: 'rose' },
  auth_login: { en: 'Sign In', vi: 'Đăng nhập', tone: 'neutral' },
  auth_login_failed: { en: 'Failed Sign In', vi: 'Đăng nhập thất bại', tone: 'amber' },
  auth_logout: { en: 'Sign Out', vi: 'Đăng xuất', tone: 'neutral' },
  password_changed: { en: 'Password Changed', vi: 'Đổi mật khẩu', tone: 'amber' },
  verdict_override: { en: 'Verdict Overridden', vi: 'Cập nhật kết quả trích dẫn', tone: 'violet' },
  verdict_reverted: { en: 'Verdict Reverted', vi: 'Hoàn tác kết quả trích dẫn', tone: 'amber' },
  cache_cleared: { en: 'Cache Cleared', vi: 'Xóa bộ nhớ đệm', tone: 'amber' },
  demo_action_restricted: {
    en: 'Demo Guard Blocked',
    vi: 'Chặn thao tác trên Demo',
    tone: 'rose',
  },
  share_link_revoked: { en: 'Share Link Revoked', vi: 'Thu hồi liên kết chia sẻ', tone: 'amber' },
};

const SECURITY_TONE_CLASSES: Record<
  'neutral' | 'emerald' | 'amber' | 'rose' | 'violet',
  string
> = {
  neutral:
    'bg-slate-100 dark:bg-slate-800 border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200',
  emerald:
    'bg-emerald-50 dark:bg-emerald-950/70 border-emerald-200/80 dark:border-emerald-800/80 text-emerald-700 dark:text-emerald-300',
  amber:
    'bg-amber-50 dark:bg-amber-950/70 border-amber-200/80 dark:border-amber-800/80 text-amber-800 dark:text-amber-300',
  rose:
    'bg-rose-50 dark:bg-rose-950/70 border-rose-200/80 dark:border-rose-800/80 text-rose-700 dark:text-rose-300',
  violet:
    'bg-violet-50 dark:bg-violet-950/70 border-violet-200/80 dark:border-violet-800/80 text-violet-700 dark:text-violet-300',
};

function formatSecurityAction(
  rawAction: string | null | undefined,
  lang: AcademicLang,
): { label: string; badgeClass: string } {
  const key = String(rawAction ?? '').trim().toLowerCase();
  const mapped = SECURITY_ACTION_LABELS[key];
  if (mapped) {
    return {
      label: lang === 'vi' ? mapped.vi : mapped.en,
      badgeClass: SECURITY_TONE_CLASSES[mapped.tone],
    };
  }
  const fallback = key
    ? key.replace(/[._-]+/g, ' ').replace(/\b\w/g, (ch) => ch.toUpperCase())
    : lang === 'vi'
      ? 'Sự kiện hệ thống'
      : 'System Event';
  return {
    label: fallback,
    badgeClass: SECURITY_TONE_CLASSES.neutral,
  };
}

function escapeCsvCell(raw: string | number | null | undefined): string {
  const str = String(raw ?? '');
  const safe = /^[=+\-@\t\r]/.test(str) ? `'${str}` : str;
  return `"${safe.replace(/"/g, '""')}"`;
}

interface ParsedMappingChange {
  fromLabel?: string;
  toLabel: string;
}

interface ParsedAuditNote {
  cleanNote: string;
  mappingChange: ParsedMappingChange | null;
}

function localizeSystemAuditNote(note: string, lang: AcademicLang): string {
  if (!note || lang !== 'vi') return note;
  const trimmed = note.trim();
  if (/^Approved as valid from faculty review queue\.?$/i.test(trimmed)) {
    return 'Giảng viên xác nhận hợp lệ từ danh sách chờ duyệt';
  }
  if (/^Restored original label(?:\s+after automated verification)?\.?$/i.test(trimmed)) {
    return 'Khôi phục kết quả kiểm tra tự động ban đầu';
  }
  if (/^Flagged from faculty review queue\.?$/i.test(trimmed)) {
    return 'Giảng viên đánh dấu cần rà soát từ danh sách chờ duyệt';
  }
  const updatedMatch = trimmed.match(
    /^Updated classification \(([^)]+)\) from faculty review queue\.?$/i,
  );
  if (updatedMatch) {
    return `Giảng viên cập nhật phân loại (${getVerdictDisplay(updatedMatch[1], 'vi').label}) từ danh sách chờ duyệt`;
  }
  return trimmed;
}

function parseAuditNote(
  rawNote: string | null | undefined,
  lang: AcademicLang,
): ParsedAuditNote {
  if (!rawNote) {
    return { cleanNote: '', mappingChange: null };
  }
  const tagMatch = rawNote.match(/\s*\[mapping_status:\s*([^\]]+)\]\s*$/i);
  let mappingChange: ParsedMappingChange | null = null;
  if (tagMatch && tagMatch[1]) {
    const inner = tagMatch[1].trim();
    const arrowParts = inner.split(/\s*(?:->|→)\s*/);
    if (arrowParts.length >= 2 && arrowParts[0] && arrowParts[1]) {
      mappingChange = {
        fromLabel: getMappingStatusDisplay(arrowParts[0], lang).label,
        toLabel: getMappingStatusDisplay(arrowParts[1], lang).label,
      };
    } else if (inner) {
      mappingChange = {
        toLabel: getMappingStatusDisplay(inner, lang).label,
      };
    }
  }
  const stripped = rawNote.replace(/\s*\[mapping_status:[^\]]+\]\s*$/i, '').trim();
  return {
    cleanNote: localizeSystemAuditNote(stripped, lang),
    mappingChange,
  };
}

export function AuditLogPage() {
  const { t, i18n } = useTranslation();
  const lang = resolveAcademicLang(i18n.language);
  const numLocale = lang === 'vi' ? 'vi-VN' : 'en-US';
  const toast = useToast();

  const [activeTab, setActiveTab] = useState<AuditTabKey>('reviews');

  // Tab 1: Citation Reviews state
  const [entries, setEntries] = useState<AuditLogEntry[]>([]);
  const [globalStats, setGlobalStats] = useState<{
    total_events: number;
    unique_actors: number;
  } | null>(null);
  const [userFilter, setUserFilter] = useState('');
  const [verdictFilter, setVerdictFilter] = useState<VerdictFilterKey>('all');
  const debouncedUserFilter = useDebounce(userFilter.trim(), 300);
  const [offset, setOffset] = useState(0);
  const [hasNext, setHasNext] = useState(false);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);

  // Tab 2: Security & Admin Events state ([ADMIN-01])
  const [securityEvents, setSecurityEvents] = useState<SecurityAuditEvent[]>([]);
  const [securityActorFilter, setSecurityActorFilter] = useState('');
  const [securityActionFilter, setSecurityActionFilter] = useState('all');
  const [securityOffset, setSecurityOffset] = useState(0);
  const [securityHasNext, setSecurityHasNext] = useState(false);
  const [securityLoading, setSecurityLoading] = useState(false);
  const [securityError, setSecurityError] = useState('');

  // A new user or verdict filter always starts from the first page.
  useEffect(() => {
    setOffset(0);
  }, [debouncedUserFilter, verdictFilter]);

  useEffect(() => {
    setSecurityOffset(0);
  }, [securityActionFilter]);

  const loadGlobalStats = useCallback(async () => {
    if (typeof api.getAuditStats !== 'function') return;
    try {
      const statsRes = await api.getAuditStats(undefined);
      if (statsRes && typeof statsRes.total_events === 'number') {
        setGlobalStats({
          total_events: statsRes.total_events,
          unique_actors:
            typeof statsRes.unique_actors === 'number'
              ? statsRes.unique_actors
              : 0,
        });
      }
    } catch {
      // Keep last known global stats or fallback to loaded entries
    }
  }, []);

  const loadEntries = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      // Fetch one extra row to know whether a next page exists.
      const queryParams: {
        limit: number;
        offset: number;
        user?: string;
        new_label?: string;
      } = {
        limit: AUDIT_PAGE_SIZE + 1,
        offset,
        user: debouncedUserFilter || undefined,
      };
      if (verdictFilter !== 'all') {
        queryParams.new_label = verdictFilter;
      }
      const data = await api.listAuditLog(queryParams);
      setHasNext(data.length > AUDIT_PAGE_SIZE);
      setEntries(data.slice(0, AUDIT_PAGE_SIZE));
    } catch (e) {
      setError(
        formatUserError(
          e,
          lang,
          lang === 'vi'
            ? 'Không thể tải nhật ký duyệt trích dẫn.'
            : 'Failed to load citation review log.',
        ),
      );
    } finally {
      setLoading(false);
    }
  }, [debouncedUserFilter, lang, offset, verdictFilter]);

  const loadSecurityEvents = useCallback(async () => {
    if (typeof api.getSecurityEvents !== 'function') return;
    setSecurityLoading(true);
    setSecurityError('');
    try {
      const data = await api.getSecurityEvents({
        limit: AUDIT_PAGE_SIZE + 1,
        offset: securityOffset,
        event_type: securityActionFilter !== 'all' ? securityActionFilter : undefined,
      });
      setSecurityHasNext(data.length > AUDIT_PAGE_SIZE);
      setSecurityEvents(data.slice(0, AUDIT_PAGE_SIZE));
    } catch (e) {
      setSecurityError(
        formatUserError(
          e,
          lang,
          lang === 'vi'
            ? 'Không thể tải nhật ký sự kiện bảo mật và quản trị.'
            : 'Failed to load security & admin events.',
        ),
      );
    } finally {
      setSecurityLoading(false);
    }
  }, [lang, securityActionFilter, securityOffset]);

  useEffect(() => {
    void loadGlobalStats();
  }, [loadGlobalStats]);

  useEffect(() => {
    void loadEntries();
  }, [loadEntries]);

  useEffect(() => {
    if (activeTab === 'security') {
      void loadSecurityEvents();
    }
  }, [activeTab, loadSecurityEvents]);

  const handleRefresh = async () => {
    setRefreshing(true);
    try {
      if (activeTab === 'security') {
        await loadSecurityEvents();
      } else {
        await Promise.all([loadGlobalStats(), loadEntries()]);
      }
    } finally {
      setRefreshing(false);
    }
  };

  const visibleEntries = useMemo(() => {
    if (verdictFilter === 'all') return entries;
    return entries.filter(
      (e) => normalizeVerdictKey(e.new_label) === verdictFilter,
    );
  }, [entries, verdictFilter]);

  const securityActionOptions = useMemo(() => {
    const keys = new Set<string>(Object.keys(SECURITY_ACTION_LABELS));
    for (const ev of securityEvents) {
      const a = String(ev.action || ev.event_type || '').trim();
      if (a) keys.add(a);
    }
    return Array.from(keys);
  }, [securityEvents]);

  const visibleSecurityEvents = useMemo(() => {
    const q = securityActorFilter.trim().toLowerCase();
    return securityEvents.filter((ev) => {
      const evAction = String(ev.action || ev.event_type || '').toLowerCase();
      if (
        securityActionFilter !== 'all' &&
        evAction !== securityActionFilter.toLowerCase()
      ) {
        return false;
      }
      if (!q) return true;
      return (
        (ev.actor_username ?? '').toLowerCase().includes(q) ||
        (ev.actor_role ?? '').toLowerCase().includes(q) ||
        evAction.includes(q) ||
        (ev.target_type ?? '').toLowerCase().includes(q) ||
        (ev.target_id ?? '').toLowerCase().includes(q) ||
        (ev.ip_address ?? '').toLowerCase().includes(q)
      );
    });
  }, [securityEvents, securityActorFilter, securityActionFilter]);

  const securityPage = Math.floor(securityOffset / AUDIT_PAGE_SIZE) + 1;
  const hasSecurityFilters =
    Boolean(securityActorFilter.trim()) || securityActionFilter !== 'all';

  const resetSecurityFilters = () => {
    setSecurityActorFilter('');
    setSecurityActionFilter('all');
    setSecurityOffset(0);
  };

  const page = Math.floor(offset / AUDIT_PAGE_SIZE) + 1;

  const totalEventsDisplay = globalStats?.total_events ?? entries.length;
  const uniqueActorsDisplay =
    globalStats?.unique_actors ?? new Set(entries.map((e) => e.user)).size;

  // Accurate 3-way breakdown: resource & unresolved are NOT counted as flagged!
  const outcomeSummary = useMemo(() => {
    const total = visibleEntries.length;
    if (total === 0) {
      return {
        approved: 0,
        flagged: 0,
        neutral: 0,
        approvedPct: 0,
        flaggedPct: 0,
        neutralPct: 0,
      };
    }
    let approved = 0;
    let flagged = 0;
    let neutral = 0;
    for (const entry of visibleEntries) {
      const key = normalizeVerdictKey(entry.new_label);
      if (key === 'verified') {
        approved += 1;
      } else if (
        key === 'metadata_error' ||
        key === 'suspected_hallucination'
      ) {
        flagged += 1;
      } else {
        neutral += 1;
      }
    }
    const approvedPct = Math.round((approved / total) * 100);
    const flaggedPct = Math.round((flagged / total) * 100);
    const neutralPct = Math.max(0, 100 - approvedPct - flaggedPct);
    return {
      approved,
      flagged,
      neutral,
      approvedPct,
      flaggedPct,
      neutralPct,
    };
  }, [visibleEntries]);

  const hasActiveFilters =
    Boolean(userFilter.trim()) || verdictFilter !== 'all';

  const resetFilters = () => {
    setUserFilter('');
    setVerdictFilter('all');
    setOffset(0);
  };

  const handleExportCsv = () => {
    const dateStamp = new Date().toISOString().slice(0, 10);
    if (activeTab === 'security') {
      if (visibleSecurityEvents.length === 0) return;
      const headers =
        lang === 'vi'
          ? [
              'Mã sự kiện',
              'Thời gian',
              'Hành động',
              'Người thực hiện',
              'Vai trò',
              'Đối tượng',
              'Mã đối tượng',
              'Địa chỉ IP',
            ]
          : [
              'Event ID',
              'Timestamp',
              'Action',
              'Actor',
              'Role',
              'Target Type',
              'Target ID',
              'IP Address',
            ];
      const rows = visibleSecurityEvents.map((ev) =>
        [
          escapeCsvCell(ev.id),
          escapeCsvCell(
            ev.created_at ? formatLocalizedDateTime(ev.created_at, lang) : '',
          ),
          escapeCsvCell(formatSecurityAction(ev.action || ev.event_type, lang).label),
          escapeCsvCell(ev.actor_username ?? ''),
          escapeCsvCell(ev.actor_role ?? ''),
          escapeCsvCell(ev.target_type ?? ''),
          escapeCsvCell(ev.target_id ?? ''),
          escapeCsvCell(ev.ip_address ?? ''),
        ].join(','),
      );
      const csvContent = `\uFEFF${[headers.join(','), ...rows].join('\n')}`;
      const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' });
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download =
        lang === 'vi'
          ? `su_kien_bao_mat_${dateStamp}.csv`
          : `security_audit_events_${dateStamp}.csv`;
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      URL.revokeObjectURL(url);
      toast.success(
        lang === 'vi' ? 'Đã xuất tệp CSV' : 'CSV Exported',
        lang === 'vi'
          ? `Đã tải xuống ${visibleSecurityEvents.length} sự kiện trên trang ${securityPage}.`
          : `Downloaded ${visibleSecurityEvents.length} security events from page ${securityPage}.`,
      );
      return;
    }

    if (visibleEntries.length === 0) return;
    const headers =
      lang === 'vi'
        ? [
            'Mã bản ghi',
            'Thời gian duyệt',
            'Người duyệt',
            'Mã tài liệu',
            'Tên tệp tài liệu',
            'Sinh viên',
            'Mã trích dẫn',
            'Kết quả trước',
            'Kết quả sau',
            'Liên kết trong bài',
            'Ghi chú',
          ]
        : [
            'Entry ID',
            'Reviewed At',
            'Reviewer',
            'Document ID',
            'Document Filename',
            'Student',
            'Citation ID',
            'Previous Outcome',
            'Updated Outcome',
            'In-Text Link',
            'Note',
          ];
    const rows = visibleEntries.map((e) => {
      const { cleanNote, mappingChange } = parseAuditNote(e.note, lang);
      const mappingCsvText = mappingChange
        ? mappingChange.fromLabel
          ? `${mappingChange.fromLabel} → ${mappingChange.toLabel}`
          : mappingChange.toLabel
        : '';
      return [
        escapeCsvCell(e.id),
        escapeCsvCell(
          e.logged_at ? formatLocalizedDateTime(e.logged_at, lang) : '',
        ),
        escapeCsvCell(e.user),
        escapeCsvCell(e.essay_id ?? ''),
        escapeCsvCell(e.essay_filename ?? ''),
        escapeCsvCell(e.student_name ?? e.student_username ?? ''),
        escapeCsvCell(e.verdict_id ?? ''),
        escapeCsvCell(getVerdictDisplay(e.original_label, lang).label),
        escapeCsvCell(getVerdictDisplay(e.new_label, lang).label),
        escapeCsvCell(mappingCsvText),
        escapeCsvCell(cleanNote),
      ].join(',');
    });
    const csvContent = `\uFEFF${[headers.join(','), ...rows].join('\n')}`;
    const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download =
      lang === 'vi'
        ? `nhat_ky_duyet_trich_dan_${dateStamp}.csv`
        : `citation_review_log_${dateStamp}.csv`;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
    toast.success(
      lang === 'vi' ? 'Đã xuất tệp CSV' : 'CSV Exported',
      lang === 'vi'
        ? `Đã tải xuống ${visibleEntries.length} bản ghi trên trang ${page}.`
        : `Downloaded ${visibleEntries.length} review entries from page ${page}.`,
    );
  };

  const activeExportCount =
    activeTab === 'security' ? visibleSecurityEvents.length : visibleEntries.length;
  const activePageNum = activeTab === 'security' ? securityPage : page;
  const isBusy =
    refreshing || (activeTab === 'security' ? securityLoading : loading);

  return (
    <div className="space-y-5 pb-10">
      {/* Clean Header with Refresh, Export CSV & 2-Tab Switcher ([ADMIN-01]) */}
      <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 p-5 sm:p-6 shadow-sm space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div className="flex items-center gap-3.5 min-w-0">
            <div className="w-11 h-11 rounded-2xl bg-indigo-50 dark:bg-indigo-950/80 border border-indigo-200/70 dark:border-indigo-800/70 flex items-center justify-center shrink-0">
              {activeTab === 'security' ? (
                <ShieldCheck className="h-5 w-5 text-indigo-600 dark:text-indigo-400" />
              ) : (
                <FileText className="h-5 w-5 text-indigo-600 dark:text-indigo-400" />
              )}
            </div>
            <div className="min-w-0">
              <h1 className="font-display text-2xl sm:text-3xl font-normal text-slate-900 dark:text-white tracking-tight">
                {lang === 'vi'
                  ? 'Nhật ký duyệt trích dẫn'
                  : 'Citation Review Log'}
              </h1>
              <p className="text-sm text-slate-500 dark:text-slate-400 mt-0.5">
                {activeTab === 'security'
                  ? lang === 'vi'
                    ? 'Theo dõi sự kiện quản trị tài khoản, mã giảm giá, xác thực và bảo vệ môi trường hệ thống.'
                    : 'Track user/promo administration, authentication, override, and security guard events.'
                  : lang === 'vi'
                    ? 'Dòng thời gian ghi lại mọi quyết định duyệt và chỉnh sửa kết quả trích dẫn của giảng viên & quản trị viên.'
                    : 'Timeline of faculty & admin review decisions and citation verdict updates.'}
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2 shrink-0">
            <Button
              type="button"
              variant="outline"
              size="sm"
              data-testid="audit-refresh-btn"
              disabled={isBusy}
              onClick={() => void handleRefresh()}
              className="gap-1.5 rounded-xl text-xs cursor-pointer"
            >
              <RefreshCw
                className={`h-3.5 w-3.5 ${isBusy ? 'animate-spin' : ''}`}
              />
              {lang === 'vi' ? 'Làm mới' : 'Refresh'}
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              data-testid="audit-export-csv-btn"
              disabled={activeExportCount === 0}
              onClick={handleExportCsv}
              title={
                lang === 'vi'
                  ? `Xuất ${activeExportCount} bản ghi đang hiển thị ở trang ${activePageNum} sang tệp CSV`
                  : `Export the ${activeExportCount} records currently shown on page ${activePageNum} as CSV`
              }
              className="gap-1.5 rounded-xl text-xs cursor-pointer"
            >
              <Download className="h-3.5 w-3.5" />
              {lang === 'vi' ? 'Xuất CSV (trang này)' : 'Export CSV (current view)'}
            </Button>
          </div>
        </div>

        <div className="pt-1 border-t border-slate-100 dark:border-slate-800/80 flex items-center justify-between gap-3 flex-wrap">
          <SlidingFilterPills
            value={activeTab}
            onChange={setActiveTab}
            ariaLabel={lang === 'vi' ? 'Loại nhật ký' : 'Audit log section'}
            options={[
              {
                key: 'reviews',
                testId: 'audit-tab-reviews',
                label: (
                  <>
                    <FileText className="h-3.5 w-3.5" />
                    <span>
                      {lang === 'vi' ? 'Duyệt trích dẫn' : 'Citation Reviews'}
                    </span>
                  </>
                ),
              },
              {
                key: 'security',
                testId: 'audit-tab-security',
                label: (
                  <>
                    <ShieldCheck className="h-3.5 w-3.5" />
                    <span>
                      {lang === 'vi'
                        ? 'Sự kiện bảo mật & quản trị'
                        : 'Security & Admin Events'}
                    </span>
                  </>
                ),
              },
            ]}
          />
        </div>
      </div>

      {activeTab === 'security' ? (
        <>
          {securityError && (
            <Alert variant="destructive" className="rounded-2xl">
              <AlertCircle className="h-4 w-4" />
              <AlertDescription>{securityError}</AlertDescription>
            </Alert>
          )}

          <div
            data-testid="security-events-panel"
            className="rounded-2xl border border-slate-200/90 dark:border-slate-800 bg-white dark:bg-slate-900 shadow-sm overflow-hidden"
          >
            <StudioWindowHeader
              title={
                lang === 'vi'
                  ? 'SỰ KIỆN BẢO MẬT & QUẢN TRỊ'
                  : 'SECURITY & ADMIN EVENTS'
              }
              badge={
                <Badge
                  variant="secondary"
                  className="font-mono text-[11px] bg-indigo-50 text-indigo-700 dark:bg-indigo-950 dark:text-indigo-300 border border-indigo-200/60 dark:border-indigo-800/60 whitespace-nowrap"
                >
                  {lang === 'vi'
                    ? `${visibleSecurityEvents.length} sự kiện`
                    : `${visibleSecurityEvents.length} ${visibleSecurityEvents.length === 1 ? 'event' : 'events'}`}
                </Badge>
              }
            />

            <div className="p-4 border-b border-slate-200/80 dark:border-slate-800 bg-slate-50/30 dark:bg-slate-900/40 flex flex-col sm:flex-row gap-3">
              <div className="relative flex-1">
                <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-slate-400 pointer-events-none" />
                <Input
                  type="text"
                  data-testid="security-actor-filter"
                  value={securityActorFilter}
                  onChange={(e) => setSecurityActorFilter(e.target.value)}
                  placeholder={
                    lang === 'vi'
                      ? 'Tìm theo người thực hiện, đối tượng hoặc IP…'
                      : 'Filter by actor, target, or IP address…'
                  }
                  aria-label={
                    lang === 'vi'
                      ? 'Lọc sự kiện bảo mật theo người thực hiện'
                      : 'Filter security events by actor'
                  }
                  className="pl-10 pr-9 rounded-xl"
                />
                {securityActorFilter && (
                  <button
                    type="button"
                    onClick={() => setSecurityActorFilter('')}
                    aria-label={
                      lang === 'vi' ? 'Xóa tìm kiếm' : 'Clear actor filter'
                    }
                    className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600 dark:hover:text-slate-200"
                  >
                    <X className="h-4 w-4" />
                  </button>
                )}
              </div>

              <Select
                data-testid="security-action-filter"
                value={securityActionFilter}
                onChange={(e) => setSecurityActionFilter(e.target.value)}
                aria-label={
                  lang === 'vi' ? 'Lọc theo loại sự kiện' : 'Filter by event action'
                }
                wrapperClassName="sm:w-64"
                className="w-full rounded-xl"
              >
                <option value="all">
                  {lang === 'vi' ? 'Tất cả sự kiện' : 'All Actions'}
                </option>
                {securityActionOptions.map((act) => (
                  <option key={act} value={act}>
                    {formatSecurityAction(act, lang).label}
                  </option>
                ))}
              </Select>
            </div>

            {securityLoading ? (
              <div className="px-4 py-12 flex items-center justify-center">
                <Loader2 className="h-6 w-6 text-indigo-600 animate-spin mr-3" />
                <p className="text-slate-500 text-sm">{t('common.loading')}</p>
              </div>
            ) : visibleSecurityEvents.length === 0 ? (
              <div className="px-4 py-14 text-center space-y-2.5">
                <ShieldCheck className="h-7 w-7 text-slate-300 dark:text-slate-600 mx-auto" />
                <p className="text-slate-700 dark:text-slate-300 text-sm font-medium">
                  {hasSecurityFilters
                    ? lang === 'vi'
                      ? 'Không có sự kiện nào khớp bộ lọc'
                      : 'No security events match your filters'
                    : lang === 'vi'
                      ? 'Chưa ghi nhận sự kiện bảo mật nào.'
                      : 'No security or admin events recorded yet.'}
                </p>
                {hasSecurityFilters && (
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    data-testid="security-reset-filters-btn"
                    onClick={resetSecurityFilters}
                    className="rounded-xl gap-1.5 text-xs"
                  >
                    <X className="h-3.5 w-3.5" />
                    {lang === 'vi' ? 'Xóa bộ lọc' : 'Reset Filters'}
                  </Button>
                )}
              </div>
            ) : (
              <div className="p-4 sm:p-5 space-y-2.5">
                {visibleSecurityEvents.map((ev) => {
                  const actionDisp = formatSecurityAction(
                    ev.action || ev.event_type,
                    lang,
                  );
                  const metaEntries =
                    ev.metadata && typeof ev.metadata === 'object'
                      ? Object.entries(ev.metadata).filter(
                          ([, v]) => v !== null && v !== undefined && v !== '',
                        )
                      : [];
                  return (
                    <div
                      key={ev.id}
                      data-testid={`security-event-${ev.id}`}
                      className="rounded-2xl bg-slate-50/70 dark:bg-slate-800/40 border border-slate-200/80 dark:border-slate-800 p-3.5 sm:p-4 space-y-2"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-2 min-w-0">
                          <span
                            className={`inline-flex items-center px-2.5 py-0.5 rounded-lg border text-xs font-semibold whitespace-nowrap ${actionDisp.badgeClass}`}
                          >
                            {actionDisp.label}
                          </span>
                          <span className="inline-flex items-center gap-1 text-xs font-semibold text-slate-900 dark:text-slate-100">
                            <UserIcon className="h-3 w-3 text-slate-400" />
                            <span>
                              {ev.actor_username ||
                                (lang === 'vi' ? 'Hệ thống' : 'System')}
                            </span>
                          </span>
                          {ev.actor_role && (
                            <Badge variant="outline" className="text-[10px] uppercase">
                              {ev.actor_role}
                            </Badge>
                          )}
                        </div>
                        {ev.created_at && (
                          <span className="text-xs text-slate-500 dark:text-slate-400 font-mono whitespace-nowrap">
                            {formatLocalizedDateTime(ev.created_at, lang)}
                          </span>
                        )}
                      </div>

                      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-slate-600 dark:text-slate-300">
                        {(ev.target_type || ev.target_id) && (
                          <span className="font-mono text-[11px]">
                            {lang === 'vi' ? 'Đối tượng:' : 'Target:'}{' '}
                            <strong className="font-semibold text-slate-800 dark:text-slate-200">
                              {[ev.target_type, ev.target_id]
                                .filter(Boolean)
                                .join(' #')}
                            </strong>
                          </span>
                        )}
                        {ev.ip_address && (
                          <span className="inline-flex items-center gap-1 font-mono text-[11px] text-slate-500 dark:text-slate-400">
                            <Globe className="h-3 w-3 shrink-0" />
                            <span>{ev.ip_address}</span>
                          </span>
                        )}
                      </div>

                      {metaEntries.length > 0 && (
                        <div className="flex flex-wrap gap-1.5 pt-1">
                          {metaEntries.slice(0, 6).map(([k, v]) => (
                            <span
                              key={k}
                              className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-white dark:bg-slate-900 border border-slate-200/70 dark:border-slate-700 text-[11px] font-mono text-slate-600 dark:text-slate-300"
                            >
                              <span className="text-slate-400">{k}:</span>
                              <span>
                                {typeof v === 'object' ? JSON.stringify(v) : String(v)}
                              </span>
                            </span>
                          ))}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            )}

            <div
              className="px-4 py-3 border-t border-slate-200/80 dark:border-slate-800 flex flex-wrap items-center justify-between gap-3 text-xs text-slate-500"
              data-testid="security-pagination"
            >
              <span className="font-medium text-slate-700 dark:text-slate-300">
                {lang === 'vi' ? `Trang ${securityPage}` : `Page ${securityPage}`}
              </span>
              <div className="flex items-center gap-2">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={securityLoading || securityOffset === 0}
                  onClick={() =>
                    setSecurityOffset((o) => Math.max(0, o - AUDIT_PAGE_SIZE))
                  }
                  data-testid="security-prev-page"
                >
                  <ChevronLeft className="h-3.5 w-3.5" />
                  {lang === 'vi' ? 'Trang trước' : 'Previous'}
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={securityLoading || !securityHasNext}
                  onClick={() => setSecurityOffset((o) => o + AUDIT_PAGE_SIZE)}
                  data-testid="security-next-page"
                >
                  {lang === 'vi' ? 'Trang sau' : 'Next'}
                  <ChevronRight className="h-3.5 w-3.5" />
                </Button>
              </div>
            </div>
          </div>
        </>
      ) : (
        <>

      {/* Visual Summary Strip (Global totals preserved during search!) */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <Card className="p-4 sm:p-5 rounded-2xl bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 shadow-sm flex flex-col justify-between">
          <span className="text-xs font-medium text-slate-500 dark:text-slate-400">
            {lang === 'vi' ? 'Tổng lượt duyệt đã lưu' : 'Total Review Events'}
          </span>
          <p
            data-testid="audit-total-events"
            className="mt-2 text-2xl sm:text-3xl font-bold font-mono tabular-nums text-slate-900 dark:text-slate-100"
          >
            <NumberPopIn value={totalEventsDisplay.toLocaleString(numLocale)} />
          </p>
        </Card>

        <Card className="p-4 sm:p-5 rounded-2xl bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 shadow-sm flex flex-col justify-between">
          <span className="text-xs font-medium text-indigo-600 dark:text-indigo-400">
            {lang === 'vi' ? 'Người tham gia duyệt' : 'Active Reviewers'}
          </span>
          <p
            data-testid="audit-unique-actors"
            className="mt-2 text-2xl sm:text-3xl font-bold font-mono tabular-nums text-indigo-600 dark:text-indigo-400"
          >
            <NumberPopIn value={uniqueActorsDisplay.toLocaleString(numLocale)} />
          </p>
        </Card>

        <Card className="p-4 sm:p-5 rounded-2xl bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 shadow-sm flex flex-col justify-between gap-2">
          <div className="flex items-center justify-between text-xs gap-2">
            <span className="font-medium text-slate-600 dark:text-slate-300">
              {lang === 'vi'
                ? 'Kết quả duyệt (trang này)'
                : 'Outcomes (Current Page)'}
            </span>
            <span className="font-mono font-semibold text-emerald-700 dark:text-emerald-400 whitespace-nowrap">
              {visibleEntries.length > 0
                ? lang === 'vi'
                  ? `${outcomeSummary.approvedPct}% đã xác minh`
                  : `${outcomeSummary.approvedPct}% verified`
                : '—'}
            </span>
          </div>
          <div className="h-2 w-full rounded-full bg-slate-100 dark:bg-slate-800 overflow-hidden flex">
            {visibleEntries.length > 0 && (
              <>
                {outcomeSummary.approved > 0 && (
                  <div
                    style={{ width: `${outcomeSummary.approvedPct}%` }}
                    className="bg-emerald-500 h-full transition-all"
                  />
                )}
                {outcomeSummary.flagged > 0 && (
                  <div
                    style={{ width: `${outcomeSummary.flaggedPct}%` }}
                    className="bg-amber-500 h-full transition-all"
                  />
                )}
                {outcomeSummary.neutral > 0 && (
                  <div
                    style={{ width: `${outcomeSummary.neutralPct}%` }}
                    className="bg-violet-500 h-full transition-all"
                  />
                )}
              </>
            )}
          </div>
          <div
            data-testid="audit-outcome-breakdown"
            className="flex flex-wrap items-center justify-between gap-x-2 gap-y-1 text-[11px] text-slate-500 dark:text-slate-400"
          >
            <span className="inline-flex items-center gap-1 whitespace-nowrap">
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 shrink-0" />
              {lang === 'vi'
                ? `${outcomeSummary.approved} đã xác minh`
                : `${outcomeSummary.approved} verified`}
            </span>
            <span className="inline-flex items-center gap-1 whitespace-nowrap">
              <span className="w-1.5 h-1.5 rounded-full bg-amber-500 shrink-0" />
              {lang === 'vi'
                ? `${outcomeSummary.flagged} cần rà soát / cảnh báo`
                : `${outcomeSummary.flagged} flagged`}
            </span>
            {outcomeSummary.neutral > 0 && (
              <span className="inline-flex items-center gap-1 whitespace-nowrap">
                <span className="w-1.5 h-1.5 rounded-full bg-violet-500 shrink-0" />
                {lang === 'vi'
                  ? `${outcomeSummary.neutral} nguồn web / khác`
                  : `${outcomeSummary.neutral} web / other`}
              </span>
            )}
          </div>
        </Card>
      </div>

      {error && (
        <Alert variant="destructive" className="rounded-2xl">
          <AlertCircle className="h-4 w-4" />
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}

      {/* Visual Review Activity Timeline Studio */}
      <div className="rounded-2xl border border-slate-200/90 dark:border-slate-800 bg-white dark:bg-slate-900 shadow-sm overflow-hidden">
        <StudioWindowHeader
          title={
            lang === 'vi'
              ? 'LỊCH SỬ DUYỆT TRÍCH DẪN'
              : 'REVIEW ACTIVITY LOG'
          }
          badge={
            <Badge
              variant="secondary"
              data-testid="audit-review-count-badge"
              className="font-mono text-[11px] bg-indigo-50 text-indigo-700 dark:bg-indigo-950 dark:text-indigo-300 border border-indigo-200/60 dark:border-indigo-800/60 whitespace-nowrap"
            >
              {lang === 'vi'
                ? `${visibleEntries.length} lượt duyệt`
                : `${visibleEntries.length} ${visibleEntries.length === 1 ? 'review' : 'reviews'}`}
            </Badge>
          }
        />

        {/* Username Search + Verdict Filter */}
        <div className="p-4 border-b border-slate-200/80 dark:border-slate-800 bg-slate-50/30 dark:bg-slate-900/40 flex flex-col sm:flex-row gap-3">
          <div className="relative flex-1">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-slate-400 pointer-events-none" />
            <Input
              type="text"
              value={userFilter}
              onChange={(e) => setUserFilter(e.target.value)}
              placeholder={
                lang === 'vi'
                  ? 'Tìm theo tên đăng nhập người duyệt…'
                  : 'Filter by reviewer username…'
              }
              aria-label={
                lang === 'vi'
                  ? 'Lọc nhật ký duyệt trích dẫn theo tên đăng nhập người duyệt'
                  : 'Filter audit log by username'
              }
              className="pl-10 pr-9 rounded-xl"
            />
            {userFilter && (
              <button
                type="button"
                onClick={() => setUserFilter('')}
                aria-label={
                  lang === 'vi' ? 'Xóa bộ lọc người dùng' : 'Clear username filter'
                }
                className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600 dark:hover:text-slate-200"
              >
                <X className="h-4 w-4" />
              </button>
            )}
          </div>

          <Select
            data-testid="audit-verdict-filter"
            value={verdictFilter}
            onChange={(e) =>
              setVerdictFilter(e.target.value as VerdictFilterKey)
            }
            aria-label={
              lang === 'vi' ? 'Lọc theo kết quả mới' : 'Filter by new verdict'
            }
            wrapperClassName="sm:w-56"
            className="w-full rounded-xl"
          >
            <option value="all">
              {lang === 'vi' ? 'Tất cả kết quả' : 'All Verdicts'}
            </option>
            <option value="verified">
              {lang === 'vi' ? 'Đã xác minh' : 'Verified'}
            </option>
            <option value="metadata_error">
              {lang === 'vi' ? 'Sai lệch thông tin' : 'Details Mismatch'}
            </option>
            <option value="suspected_hallucination">
              {lang === 'vi' ? 'Không tìm thấy nguồn' : 'Source Not Found'}
            </option>
            <option value="resource">
              {lang === 'vi' ? 'Nguồn Web / Văn bản' : 'Web / Legal Source'}
            </option>
            <option value="unresolved">
              {lang === 'vi' ? 'Chưa đủ dữ liệu' : 'Unverified'}
            </option>
          </Select>
        </div>

        {loading ? (
          <div className="px-4 py-12 flex items-center justify-center">
            <Loader2 className="h-6 w-6 text-indigo-600 animate-spin mr-3" />
            <p className="text-slate-500 text-sm">{t('common.loading')}</p>
          </div>
        ) : visibleEntries.length === 0 ? (
          <div className="px-4 py-14 text-center space-y-2.5">
            <FileText className="h-7 w-7 text-slate-300 dark:text-slate-600 mx-auto" />
            {hasActiveFilters || (globalStats?.total_events ?? 0) > 0 ? (
              <>
                <p className="text-slate-700 dark:text-slate-300 text-sm font-medium">
                  {lang === 'vi'
                    ? 'Không có bản ghi khớp bộ lọc'
                    : 'No review records match your filters'}
                </p>
                <p className="text-slate-400 text-xs">
                  {lang === 'vi'
                    ? 'Thử thay đổi tên đăng nhập người duyệt hoặc bộ lọc kết quả.'
                    : 'Try adjusting the reviewer search or outcome filter.'}
                </p>
                {hasActiveFilters && (
                  <div className="pt-1">
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      data-testid="audit-reset-filters-btn"
                      onClick={resetFilters}
                      className="rounded-xl gap-1.5 text-xs"
                    >
                      <X className="h-3.5 w-3.5" />
                      {lang === 'vi' ? 'Xóa bộ lọc' : 'Reset Filters'}
                    </Button>
                  </div>
                )}
              </>
            ) : (
              <p className="text-slate-500 text-sm">
                {lang === 'vi'
                  ? 'Chưa có lịch sử duyệt trích dẫn nào.'
                  : 'No citation review logs yet.'}
              </p>
            )}
          </div>
        ) : (
          <div className="p-4 sm:p-5 space-y-3">
            {visibleEntries.map((e) => {
              const fromMeta = getVerdictDisplay(e.original_label, lang);
              const toMeta = getVerdictDisplay(e.new_label, lang);
              const verdictChanged = fromMeta.key !== toMeta.key;
              const { cleanNote, mappingChange } = parseAuditNote(e.note, lang);
              const studentDisplay = e.student_name || e.student_username;

              return (
                <div
                  key={e.id}
                  data-testid={`audit-entry-${e.id}`}
                  className="relative pl-6 sm:pl-7 py-1 before:content-[''] before:absolute before:left-2.5 before:top-3 before:bottom-0 before:w-px before:bg-slate-200 dark:before:bg-slate-800 last:before:hidden"
                >
                  <span
                    aria-hidden="true"
                    className={`absolute left-1 top-3.5 w-3 h-3 rounded-full ring-4 ring-white dark:ring-slate-900 ${toMeta.dotClass}`}
                  />

                  <div className="rounded-2xl bg-slate-50/70 dark:bg-slate-800/40 border border-slate-200/80 dark:border-slate-800 p-3.5 sm:p-4 hover:border-slate-300 dark:hover:border-slate-700 transition-colors space-y-2.5">
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1 min-w-0">
                        <div className="w-7 h-7 rounded-full bg-indigo-50 dark:bg-indigo-950/80 border border-indigo-200/70 dark:border-indigo-800/70 flex items-center justify-center text-[11px] font-bold text-indigo-700 dark:text-indigo-300 uppercase shrink-0">
                          {(e.user || '?').slice(0, 1)}
                        </div>
                        <span className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                          {e.user}
                        </span>
                        {e.logged_at && (
                          <span
                            data-testid={`audit-time-${e.id}`}
                            className="text-xs text-slate-500 dark:text-slate-400 font-mono whitespace-nowrap"
                          >
                            {formatLocalizedDateTime(e.logged_at, lang)}
                          </span>
                        )}
                      </div>

                      <div className="shrink-0">
                        {e.verdict_id != null && e.verdict_id > 0 ? (
                          e.essay_id ? (
                            <Link
                              to={`/verification/report/${e.essay_id}?citation=${e.verdict_id}`}
                              state={{
                                returnTo: '/admin/audit',
                                returnLabel:
                                  lang === 'vi'
                                    ? 'Nhật ký duyệt trích dẫn'
                                    : 'Citation Review Log',
                              }}
                              data-testid={`audit-verdict-link-${e.id}`}
                              title={
                                lang === 'vi'
                                  ? `Mở trích dẫn #${e.verdict_id} trong báo cáo kiểm tra`
                                  : `Open citation #${e.verdict_id} in verification report`
                              }
                              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-white dark:bg-slate-900 hover:bg-indigo-50 dark:hover:bg-indigo-950/60 border border-slate-200 dark:border-slate-700 text-xs font-mono font-semibold text-indigo-600 dark:text-indigo-400 transition-colors whitespace-nowrap"
                            >
                              <span>
                                {lang === 'vi'
                                  ? `Mục #${e.verdict_id}`
                                  : `Entry #${e.verdict_id}`}
                              </span>
                              <ExternalLink className="h-3 w-3 shrink-0" />
                            </Link>
                          ) : (
                            <Badge
                              variant="outline"
                              className="font-mono text-xs whitespace-nowrap"
                            >
                              {lang === 'vi'
                                ? `Mục #${e.verdict_id}`
                                : `Entry #${e.verdict_id}`}
                            </Badge>
                          )
                        ) : (
                          <Badge
                            variant="secondary"
                            className="text-xs whitespace-nowrap"
                          >
                            {lang === 'vi' ? 'Sự kiện hệ thống' : 'System Event'}
                          </Badge>
                        )}
                      </div>
                    </div>

                    {/* Essay Filename & Student Context */}
                    {(e.essay_filename || studentDisplay) && (
                      <div
                        data-testid={`audit-context-${e.id}`}
                        className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-slate-600 dark:text-slate-300"
                      >
                        {e.essay_filename && (
                          <span
                            title={e.essay_filename}
                            className="inline-flex items-center gap-1.5 min-w-0 max-w-full"
                          >
                            <FileText className="h-3.5 w-3.5 text-slate-400 shrink-0" />
                            <span className="font-medium truncate max-w-[260px] sm:max-w-[380px]">
                              {e.essay_filename}
                            </span>
                          </span>
                        )}
                        {studentDisplay && (
                          <span className="inline-flex items-center gap-1 text-slate-500 dark:text-slate-400 whitespace-nowrap">
                            <UserIcon className="h-3 w-3 shrink-0" />
                            <span>
                              {lang === 'vi' ? 'Sinh viên:' : 'Student:'}{' '}
                              <strong className="font-medium text-slate-700 dark:text-slate-200">
                                {studentDisplay}
                              </strong>
                            </span>
                          </span>
                        )}
                      </div>
                    )}

                    {/* Visual State Transition — Shows actual mapping change when verdict label is unchanged */}
                    {verdictChanged ? (
                      <div className="flex flex-wrap items-center gap-2">
                        <span
                          className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-xs font-medium whitespace-nowrap ${fromMeta.badgeClass}`}
                        >
                          <span
                            className={`w-1.5 h-1.5 rounded-full shrink-0 ${fromMeta.dotClass}`}
                          />
                          {fromMeta.label}
                        </span>
                        <span className="inline-flex items-center gap-2">
                          <ArrowRight
                            className="h-3.5 w-3.5 text-slate-400 shrink-0"
                            aria-hidden="true"
                          />
                          <span
                            className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-xs font-semibold whitespace-nowrap ${toMeta.badgeClass}`}
                          >
                            <span
                              className={`w-1.5 h-1.5 rounded-full shrink-0 ${toMeta.dotClass}`}
                            />
                            {toMeta.label}
                          </span>
                        </span>
                        {mappingChange && (
                          <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border border-indigo-200/80 dark:border-indigo-800/70 bg-indigo-50/70 dark:bg-indigo-950/50 text-xs text-indigo-700 dark:text-indigo-300 whitespace-nowrap">
                            <Link2 className="h-3 w-3 shrink-0" />
                            <span>
                              {lang === 'vi' ? 'Liên kết:' : 'Link:'}{' '}
                              {mappingChange.fromLabel
                                ? `${mappingChange.fromLabel} → ${mappingChange.toLabel}`
                                : mappingChange.toLabel}
                            </span>
                          </span>
                        )}
                      </div>
                    ) : mappingChange ? (
                      <div
                        data-testid={`audit-mapping-transition-${e.id}`}
                        className="flex flex-wrap items-center gap-2"
                      >
                        <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border border-indigo-200/80 dark:border-indigo-800/70 bg-indigo-50/70 dark:bg-indigo-950/50 text-xs font-medium text-indigo-700 dark:text-indigo-300 whitespace-nowrap">
                          <Link2 className="h-3.5 w-3.5 shrink-0" />
                          <span>
                            {lang === 'vi'
                              ? 'Cập nhật liên kết trong bài:'
                              : 'In-text link updated:'}
                          </span>
                          {mappingChange.fromLabel ? (
                            <span className="inline-flex items-center gap-1 font-semibold">
                              <span>{mappingChange.fromLabel}</span>
                              <ArrowRight
                                className="h-3 w-3 shrink-0"
                                aria-hidden="true"
                              />
                              <span>{mappingChange.toLabel}</span>
                            </span>
                          ) : (
                            <span className="font-semibold">
                              {mappingChange.toLabel}
                            </span>
                          )}
                        </span>
                        <span
                          className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded-lg border text-[11px] font-medium whitespace-nowrap ${toMeta.badgeClass}`}
                        >
                          <span
                            className={`w-1.5 h-1.5 rounded-full shrink-0 ${toMeta.dotClass}`}
                          />
                          {lang === 'vi'
                            ? `Kết quả: ${toMeta.label}`
                            : `Outcome: ${toMeta.label}`}
                        </span>
                      </div>
                    ) : (
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-xs text-slate-500 dark:text-slate-400">
                          {lang === 'vi'
                            ? 'Xác nhận kết quả:'
                            : 'Confirmed outcome:'}
                        </span>
                        <span
                          className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-xs font-semibold whitespace-nowrap ${toMeta.badgeClass}`}
                        >
                          <span
                            className={`w-1.5 h-1.5 rounded-full shrink-0 ${toMeta.dotClass}`}
                          />
                          {toMeta.label}
                        </span>
                      </div>
                    )}

                    {cleanNote && (
                      <div className="flex items-start gap-2 text-xs text-slate-600 dark:text-slate-300 bg-white/80 dark:bg-slate-900/60 rounded-xl px-3 py-2 border border-slate-200/60 dark:border-slate-800">
                        <MessageSquareQuote className="h-3.5 w-3.5 text-slate-400 mt-0.5 shrink-0" />
                        <span className="leading-relaxed">{cleanNote}</span>
                      </div>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}

        <div
          className="px-4 py-3 border-t border-slate-200/80 dark:border-slate-800 flex flex-wrap items-center justify-between gap-3 text-xs text-slate-500"
          data-testid="audit-pagination"
        >
          <div className="flex items-center gap-2.5">
            <span className="font-medium text-slate-700 dark:text-slate-300">
              {lang === 'vi' ? `Trang ${page}` : `Page ${page}`}
            </span>
            <span
              data-testid="audit-page-size"
              className="px-2 py-0.5 rounded-md bg-slate-100 dark:bg-slate-800 font-mono text-[11px] text-slate-500 dark:text-slate-400"
            >
              {lang === 'vi'
                ? `${AUDIT_PAGE_SIZE} mục / trang`
                : `${AUDIT_PAGE_SIZE} / PAGE`}
            </span>
          </div>

          <div className="flex items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={loading || offset === 0}
              onClick={() => setOffset((o) => Math.max(0, o - AUDIT_PAGE_SIZE))}
              data-testid="audit-prev-page"
            >
              <ChevronLeft className="h-3.5 w-3.5" />
              {lang === 'vi' ? 'Trang trước' : 'Previous'}
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={loading || !hasNext}
              onClick={() => setOffset((o) => o + AUDIT_PAGE_SIZE)}
              data-testid="audit-next-page"
            >
              {lang === 'vi' ? 'Trang sau' : 'Next'}
              <ChevronRight className="h-3.5 w-3.5" />
            </Button>
          </div>
        </div>
      </div>
        </>
      )}
    </div>
  );
}
