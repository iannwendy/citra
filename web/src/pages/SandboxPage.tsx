import { useTranslation } from 'react-i18next';
import { useAuth } from '@/contexts/AuthContext';
import { LiveCitationSandbox } from '@/components/LiveCitationSandbox';
import { resolveAcademicLang } from '@/lib/academicTaxonomy';

/* ============================================================
   CITRA — Live Citation Sandbox Page
   Dedicated Instant Citation Verification & Sample Paper Builder
   Supports both unauthenticated Guest Quick Check (Decision #2)
   and full authenticated Scholarly Workbench.
   ============================================================ */

export function SandboxPage() {
  const { i18n } = useTranslation();
  const { user } = useAuth();
  const lang = resolveAcademicLang(i18n.resolvedLanguage || i18n.language);
  const isAuthenticated = Boolean(user);

  return (
    <div
      className="citra-cq-page-narrow w-full max-w-4xl mx-auto pb-6 transition-[max-width] duration-300"
      data-testid="sandbox-page"
      data-guest={isAuthenticated ? 'false' : 'true'}
    >
      <LiveCitationSandbox lang={lang} defaultMode="raw_paste" />
    </div>
  );
}
