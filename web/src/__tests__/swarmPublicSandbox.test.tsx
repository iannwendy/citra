import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { screen, fireEvent, waitFor, within } from '@testing-library/react';
import { Route, Routes } from 'react-router-dom';
import i18n from '@/i18n';
import { api, type SandboxInstantVerifyResponse } from '@/api/client';
import { renderWithProviders, makeUser } from '@/test-utils';
import { LiveCitationSandbox } from '@/components/LiveCitationSandbox';
import { SandboxPage } from '@/pages/SandboxPage';
import { LandingPage } from '@/pages/LandingPage';
import { SolvaFilmSection } from '@/components/landing/CitraFilm';
import { PricingPage } from '@/pages/PricingPage';
import { PrivacyPolicyPage } from '@/pages/PrivacyPolicyPage';
import { TermsOfServicePage } from '@/pages/TermsOfServicePage';
import { NotFoundPage } from '@/pages/NotFoundPage';

function makeSandboxVerifyResponse(
  overrides: Partial<SandboxInstantVerifyResponse> = {},
): SandboxInstantVerifyResponse {
  return {
    elapsed_seconds: 0.42,
    total: 1,
    summary: {
      verified: 1,
      metadata_error: 0,
      suspected_hallucination: 0,
      layer1_linking_issues: 0,
    },
    results: [
      {
        index: 1,
        citation_raw:
          'Vaswani, A., Shazeer, N., & Parmar, N. (2017). Attention Is All You Need. Advances in Neural Information Processing Systems.',
        cited_title: 'Attention Is All You Need',
        cited_authors: ['Ashish Vaswani', 'Noam Shazeer'],
        cited_year: 2017,
        cited_doi: '10.48550/arXiv.1706.03762',
        cited_venue: 'Advances in Neural Information Processing Systems',
        label: 'verified',
        confidence: 0.99,
        mapping_status: 'matched',
        mapping_note: 'Bibliography entry verified directly.',
        reasoning: 'Verified against official DOI metadata.',
        triggered_rules: ['R-DOI-VERIFIED'],
        mismatched_fields: [],
        matched_source: {
          title: 'Attention Is All You Need',
          authors: ['Ashish Vaswani', 'Noam Shazeer'],
          year: '2017',
          doi: '10.48550/arXiv.1706.03762',
          venue: 'neurips',
          url: 'https://doi.org/10.48550/arXiv.1706.03762',
          source: 'Crossref',
          matched_fields: ['title', 'authors', 'year', 'doi'],
          checked_at: '2026-01-01T00:00:00Z',
        },
        remediated_apa:
          'Vaswani, A., & Shazeer, N. (2017). Attention Is All You Need. NeurIPS. https://doi.org/10.48550/arXiv.1706.03762',
      },
    ],
    remediation: null,
    ...overrides,
  };
}

describe('Stage B — Guest 1-Citation Sandbox, Scholarly Workbench, Landing, Pricing & Legal', () => {
  beforeEach(async () => {
    await i18n.changeLanguage('en');
    vi.restoreAllMocks();
  });

  afterEach(async () => {
    await i18n.changeLanguage('en');
    vi.restoreAllMocks();
  });

  /* ================================================================
     1. USER DECISION #2 — UNAUTHENTICATED GUEST QUICK CHECK (/sandbox)
     ================================================================ */
  it('[SANDBOX-01 / SEAM-04] renders Guest Quick Check mode when unauthenticated, calls api.publicVerifySandbox ONLY, enforces 3-citation/1,500-char caps, and renders campus-NAT 429 countdown banner', async () => {
    const sampleSpy = vi.spyOn(api, 'sampleSandboxAclPapers');
    const authVerifySpy = vi.spyOn(api, 'verifySandboxCitationsInstant');
    const publicVerifySpy = vi
      .spyOn(api, 'publicVerifySandbox')
      .mockResolvedValueOnce(makeSandboxVerifyResponse())
      .mockRejectedValueOnce(new Error('HTTP 429 Too Many Requests — Please wait 45s before retrying.'));

    renderWithProviders(<SandboxPage />, {
      user: null,
      initialRoute: '/sandbox',
    });

    // Zero auth-only endpoints called for guest users
    expect(sampleSpy).not.toHaveBeenCalled();
    expect(authVerifySpy).not.toHaveBeenCalled();

    // Guest controls and CTAs are visible
    expect(screen.getByTestId('sandbox-guest-badge')).toBeDefined();
    expect(screen.getByTestId('sandbox-guest-signin-cta')).toBeDefined();
    expect(screen.getByTestId('sandbox-guest-limits-bar')).toBeDefined();
    expect(screen.getByTestId('sandbox-guest-upgrade-strip')).toBeDefined();
    expect(screen.queryByTestId('sandbox-mode-switcher')).toBeNull();
    expect(screen.queryByTestId('sandbox-claim-toggle')).toBeNull();

    // Verify 1 real citation via public endpoint
    const submitBtn = screen.getByTestId('sandbox-verify-submit-btn') as HTMLButtonElement;
    expect(submitBtn.disabled).toBe(false);
    fireEvent.click(submitBtn);

    await waitFor(() => {
      expect(publicVerifySpy).toHaveBeenCalledTimes(1);
    });
    expect(authVerifySpy).not.toHaveBeenCalled();
    expect(await screen.findByTestId('sandbox-result-card-1')).toBeDefined();

    // Exceeding 1,500 chars shows guest limit warning and disables submit
    const textarea = screen.getByTestId('sandbox-raw-textarea') as HTMLTextAreaElement;
    fireEvent.change(textarea, { target: { value: 'A'.repeat(1505) } });
    expect(screen.getByTestId('sandbox-guest-limit-warning')).toBeDefined();
    expect(submitBtn.disabled).toBe(true);

    // Exceeding 3 blank-line citations also disables submit
    fireEvent.change(textarea, {
      target: {
        value: 'Ref 1 (2020)\n\nRef 2 (2021)\n\nRef 3 (2022)\n\nRef 4 (2023)',
      },
    });
    expect(screen.getByTestId('sandbox-guest-limit-warning')).toBeDefined();
    expect(submitBtn.disabled).toBe(true);

    // Valid single entry hitting 429 renders campus-NAT Retry-After banner
    fireEvent.change(textarea, {
      target: { value: 'Vaswani et al. (2017). Attention Is All You Need. 10.48550/arXiv.1706.03762' },
    });
    expect(submitBtn.disabled).toBe(false);
    fireEvent.click(submitBtn);

    await waitFor(() => {
      expect(screen.getByTestId('sandbox-rate-limit-banner')).toBeDefined();
    });
    expect(screen.getByTestId('sandbox-rate-limit-banner').textContent).toMatch(/45s/i);
    expect(screen.getByTestId('sandbox-rate-limit-banner').textContent).toMatch(/Campus Wi-Fi/i);
    expect(submitBtn.disabled).toBe(true);
    expect(submitBtn.textContent).toContain('45s');
    // Prior result remains visible when a 2nd attempt hits 429 (#150/#151)
    expect(screen.getByTestId('sandbox-result-card-1')).toBeDefined();
  });

  /* ================================================================
     2. SANDBOX SCHOLARLY WORKBENCH ([SANDBOX-05/08/09/10/12/13], #61)
     ================================================================ */
  it('[SANDBOX-05/08/09/12/13] suppresses "Official source found" on hallucination, shows confidence/diff pills/DOI/safe clipboard fallback, supports optional Claim vs. Abstract toggle, curated example dropdown, scroll hint, dark Zap contrast, and venue acronyms', async () => {
    const authUser = makeUser('user', 'pro');
    const hallucinationAndMismatchResponse = makeSandboxVerifyResponse({
      elapsed_seconds: 0.85,
      total: 6,
      summary: {
        verified: 4,
        metadata_error: 1,
        suspected_hallucination: 1,
        layer1_linking_issues: 0,
      },
      results: [
        {
          index: 1,
          citation_raw:
            'Devlin, J., Chang, M., Lee, K., & Toutanova, K. (2022). BERT: Pre-training of Deep Bidirectional Transformers. emnlp.',
          cited_title: 'BERT: Pre-training of Deep Bidirectional Transformers',
          cited_authors: ['Jacob Devlin'],
          cited_year: 2022,
          cited_doi: '10.18653/v1/N19-1423',
          cited_venue: 'emnlp',
          label: 'metadata_error',
          confidence: 0.94,
          mapping_status: 'matched',
          mapping_note: 'Matched official record with year mismatch.',
          reasoning: 'Publication year differs by 3 years.',
          triggered_rules: ['R-YEAR-MISMATCH'],
          mismatched_fields: ['year'],
          matched_source: {
            title: 'BERT: Pre-training of Deep Bidirectional Transformers for Language Understanding',
            authors: ['Jacob Devlin', 'Ming-Wei Chang'],
            year: '2019',
            doi: '10.18653/v1/N19-1423',
            venue: 'naacl',
            url: 'https://doi.org/10.18653/v1/N19-1423',
            source: 'Crossref',
            matched_fields: ['title', 'doi'],
            checked_at: '2026-01-01T00:00:00Z',
          },
          remediated_apa:
            'Devlin, J., & Chang, M.-W. (2019). BERT: Pre-training of Deep Bidirectional Transformers for Language Understanding. NAACL.',
          features: {
            stance_label: 'SUPPORTS',
            best_evidence_sentence:
              'BERT is designed to pre-train deep bidirectional representations from unlabeled text.',
          } as SandboxInstantVerifyResponse['results'][number]['features'],
        },
        {
          index: 2,
          citation_raw:
            'Zhang, Q., & Phantom, X. (2025). Quantum Hyper-Attention Proofs. Nature AI.',
          cited_title: 'Quantum Hyper-Attention Proofs',
          cited_authors: ['Q. Zhang', 'X. Phantom'],
          cited_year: 2025,
          cited_doi: '10.9999/fake.doi.2025',
          cited_venue: 'Nature AI',
          label: 'suspected_hallucination',
          confidence: 0.98,
          mapping_status: 'matched',
          mapping_note: 'No record across 15+ scholarly indexes.',
          reasoning: 'Likely fabricated reference.',
          triggered_rules: ['R-NO-MATCH'],
          mismatched_fields: ['title', 'doi'],
          // Deliberately populate a noisy candidate matched_source to test [SANDBOX-05] guard
          matched_source: {
            title: 'Unrelated Quantum Paper',
            authors: ['Other Author'],
            year: '2024',
            doi: '10.1000/unrelated',
            venue: 'neurips',
            url: 'https://doi.org/10.1000/unrelated',
            source: 'OpenAlex',
            matched_fields: [],
            checked_at: '2026-01-01T00:00:00Z',
          },
        },
        ...[3, 4, 5, 6].map((idx) => ({
          index: idx,
          citation_raw: `Verified Reference ${idx} (2020). Title ${idx}. neurips.`,
          cited_title: `Title ${idx}`,
          cited_authors: ['Author'],
          cited_year: 2020,
          cited_venue: 'neurips',
          label: idx === 3 ? 'resource' : 'verified',
          confidence: 0.97,
          mapping_status: 'matched',
          mapping_note: 'Matched',
          reasoning: idx === 3 ? 'Verified web resource' : 'Verified',
          triggered_rules: [idx === 3 ? 'R-RESOURCE-MATCH' : 'R-MATCH'],
          mismatched_fields: [] as string[],
          matched_source: {
            title: `Title ${idx}`,
            authors: ['Author'],
            year: '2020',
            venue: 'neurips',
            url: `https://openalex.org/W${idx}`,
            source: 'OpenAlex',
            matched_fields: ['title', 'year'],
            checked_at: '2026-01-01T00:00:00Z',
          },
        })),
      ],
    });

    const verifyInstantSpy = vi
      .spyOn(api, 'verifySandboxCitationsInstant')
      .mockResolvedValue(hallucinationAndMismatchResponse);
    vi.spyOn(api, 'sampleSandboxAclPapers').mockResolvedValue({
      count: 1,
      style: 'APA',
      database_total_papers: 120000,
      items: [
        {
          index: 1,
          paper_id: 42,
          title: 'Attention Is All You Need',
          authors: ['Ashish Vaswani'],
          authors_text: 'Ashish Vaswani',
          year: '2017',
          venue: 'NeurIPS',
          doi: '10.48550/arXiv.1706.03762',
          cite_in_text: true,
          include_in_references: true,
          in_text_year_override: '',
          in_text_context: 'As demonstrated in (Vaswani, 2017).',
          mutation_preset: 'clean',
        },
      ],
    });

    renderWithProviders(<LiveCitationSandbox defaultMode="raw_paste" />, {
      user: authUser,
      initialRoute: '/sandbox',
    });

    // Dark-mode CTA <Zap> icon contrast class ([SANDBOX-13])
    const submitBtn = screen.getByTestId('sandbox-verify-submit-btn');
    const zapSvg = submitBtn.querySelector('svg');
    expect(zapSvg?.getAttribute('class')).toContain('dark:text-amber-700');

    // Curated "Try example" dropdown with 4 cases + Clear button
    fireEvent.keyDown(screen.getByTestId('sandbox-example-menu-btn'), { key: 'ArrowDown' });
    const exampleMenu = screen.getByTestId('sandbox-example-menu');
    expect(within(exampleMenu).getAllByRole('menuitem')).toHaveLength(4);
    fireEvent.click(screen.getByTestId('sandbox-example-option-metadata_error'));

    // [SANDBOX-08] Collapsed optional "Check Claim vs. Abstract" toggle
    expect(screen.queryByTestId('sandbox-claim-textarea')).toBeNull();
    fireEvent.click(screen.getByTestId('sandbox-claim-toggle'));
    const claimInput = screen.getByTestId('sandbox-claim-textarea');
    fireEvent.change(claimInput, {
      target: { value: 'BERT pre-trains deep bidirectional representations from unlabeled text.' },
    });

    fireEvent.click(submitBtn);

    await waitFor(() => {
      expect(verifyInstantSpy).toHaveBeenCalledWith(
        expect.objectContaining({
          claim_context: 'BERT pre-trains deep bidirectional representations from unlabeled text.',
        }),
      );
    });

    // [SANDBOX-09] Card 1: confidence %, field-level diff pill (2022 -> 2019), DOI link, stance + evidence, normalized NAACL acronym
    const card1 = await screen.findByTestId('sandbox-result-card-1');
    expect(screen.getByTestId('sandbox-confidence-pill-1').textContent).toContain('94%');
    expect(screen.getByTestId('sandbox-diff-pills-1').textContent).toContain('2022');
    expect(screen.getByTestId('sandbox-diff-pills-1').textContent).toContain('2019');
    const sourceLink = screen.getByTestId('sandbox-source-link-1') as HTMLAnchorElement;
    expect(sourceLink.getAttribute('href')).toBe('https://doi.org/10.18653/v1/N19-1423');
    expect(sourceLink.getAttribute('rel')).toContain('noopener');
    expect(sourceLink.getAttribute('rel')).toContain('noreferrer');
    expect(screen.getByTestId('sandbox-stance-evidence-1').textContent).toMatch(/SUPPORTS|Supports/i);
    expect(screen.getByTestId('sandbox-stance-evidence-1').textContent).toContain(
      'deep bidirectional representations',
    );
    expect(card1.textContent).toContain('NAACL');
    expect(card1.textContent).not.toMatch(/\bnaacl\b/);

    // [SANDBOX-05] P1: Hallucination card MUST NEVER show "Official source found"
    const card2 = screen.getByTestId('sandbox-result-card-2');
    expect(card2.textContent).not.toMatch(/Official source found|Thông tin bài báo gốc/i);

    // [SEAM-06] Non-button elapsed badge uses bg-primary text-primary-foreground (zero bg-indigo-600)
    const elapsedBadge = screen.getByTestId('sandbox-elapsed-badge');
    expect(elapsedBadge.className).toContain('bg-primary');
    expect(elapsedBadge.className).toContain('text-primary-foreground');
    expect(elapsedBadge.className).not.toContain('bg-indigo-600');

    // Locked Resolution #3 (#68): RESOURCE card uses Violet, never Sky
    const card3 = screen.getByTestId('sandbox-result-card-3');
    expect(card3.className).toContain('bg-violet-50/60');
    expect(card3.className).toContain('border-violet-200');
    expect(card3.className).not.toContain('bg-sky-50');
    const card3Observed = screen.getByTestId('sandbox-observed-meta-3');
    expect(card3Observed.className).toContain('border-violet-200/80');
    expect(card3Observed.className).not.toContain('border-sky-200');

    // >5 results shows bottom scroll-fade hint
    expect(screen.getByTestId('sandbox-results-scroll-hint')).toBeDefined();

    // [SANDBOX-12] Clipboard rejection safely falls back without throwing or faking "Copied!" when execCommand fails
    const originalClipboard = navigator.clipboard;
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: { writeText: vi.fn().mockRejectedValue(new DOMException('Denied', 'NotAllowedError')) },
    });
    const origExecCommand = document.execCommand;
    document.execCommand = vi.fn().mockReturnValue(false);
    try {
      const copyApaBtn = screen.getByTestId('sandbox-copy-apa-1');
      fireEvent.click(copyApaBtn);
      await waitFor(() => {
        expect(copyApaBtn.textContent).not.toContain('Copied');
      });
    } finally {
      Object.defineProperty(navigator, 'clipboard', {
        configurable: true,
        value: originalClipboard,
      });
      document.execCommand = origExecCommand;
    }

    // Clear button empties textarea cleanly
    fireEvent.click(screen.getByTestId('sandbox-clear-btn'));
    expect((screen.getByTestId('sandbox-raw-textarea') as HTMLTextAreaElement).value).toBe('');

    // [SEAM-06] ACL Studio non-button index chip uses bg-primary text-primary-foreground (zero bg-indigo-600)
    fireEvent.click(screen.getByTestId('sandbox-mode-acl-btn'));
    fireEvent.click(screen.getByTestId('sandbox-random-acl-btn'));
    await waitFor(() => {
      const indexChip = screen.getByTestId('sandbox-paper-index-0');
      expect(indexChip.className).toContain('bg-primary');
      expect(indexChip.className).toContain('text-primary-foreground');
      expect(indexChip.className).not.toContain('bg-indigo-600');
    });
  });

  /* ================================================================
     3. LANDING PAGE — CREDIBILITY, INLINE TRY-IT, A11Y, MOTION & PERF
     ================================================================ */
  it('[LANDING-01..12 / PERF-06 / MOTION-03/04 / A11Y-10/11 / RESP-05] delivers inline guest try-it, unified 120K citations & 99.96% recall, transparent illustrative scenarios, tabpanels, silent marquee clones, auth Dashboard nav, and lazy paintings', async () => {
    const publicVerifySpy = vi.spyOn(api, 'publicVerifySandbox').mockResolvedValueOnce(
      makeSandboxVerifyResponse({
        results: [
          {
            ...makeSandboxVerifyResponse().results[0],
            reasoning:
              'Verified against Crossref [Neural: content alignment score=0.52]. Suspected AI-hallucinated test check.',
          },
        ],
      }),
    );

    const { container, unmount } = renderWithProviders(<LandingPage />, {
      user: null,
      initialRoute: '/',
    });

    const fullText = container.textContent ?? '';
    // [LANDING-01 & 07] Unified 120K citations + 99.96% (5,398 / 5,400) + zero undisclosed fake testimonials
    expect(fullText).toContain('120,000');
    expect(fullText).not.toContain('120,000 papers');
    expect(fullText).toContain('99.96%');
    expect(fullText).toMatch(/0\s*\/\s*6,480/);
    expect(fullText).not.toContain('Minh-Chau Nguyen');
    expect(fullText).not.toContain('Marcus Chen');
    expect(fullText).not.toContain('Arthur Pendelton');
    expect(fullText).not.toContain('David Alverez');
    expect(screen.getByTestId('illustrative-cohort-scenario')).toBeDefined();
    expect(screen.getByTestId('illustrative-academic-scenarios')).toBeDefined();
    expect(screen.getByTestId('landing-footer-contact-link').getAttribute('href')).toBe(
      'mailto:privacy@citra.io.vn',
    );
    expect(screen.getByTestId('landing-footer-methodology-link').getAttribute('href')).toBe(
      '#benchmark-120k',
    );

    // [LANDING-12] Inline 1-citation try-it widget calls api.publicVerifySandbox and sanitizes raw backend reasoning
    expect(screen.getByTestId('landing-inline-quick-check')).toBeDefined();
    fireEvent.click(screen.getByTestId('landing-inline-verify-btn'));
    await waitFor(() => {
      expect(publicVerifySpy).toHaveBeenCalledTimes(1);
    });
    const inlineResultEl = await screen.findByTestId('landing-inline-result');
    expect(inlineResultEl).toBeDefined();
    expect(inlineResultEl.textContent).not.toContain('[Neural:');
    expect(inlineResultEl.textContent).not.toMatch(/Suspected AI-hallucinated/i);

    // [LANDING-02] role="tabpanel" wiring on #how-it-works & #benchmark-120k
    const howItWorks = container.querySelector('#how-it-works') as HTMLElement;
    const howPanel = howItWorks.querySelector('[role="tabpanel"]');
    expect(howPanel).not.toBeNull();
    expect(howPanel?.getAttribute('aria-labelledby')).toBeTruthy();

    const benchmarkSection = container.querySelector('#benchmark-120k') as HTMLElement;
    fireEvent.click(screen.getByTestId('benchmark-technical-details-toggle'));
    const benchPanel = benchmarkSection.querySelector('[role="tabpanel"]');
    expect(benchPanel).not.toBeNull();
    expect(benchPanel?.getAttribute('aria-labelledby')).toBe('benchmark-tab-ablation');
    const benchTab = benchmarkSection.querySelector('#benchmark-tab-ablation');
    expect(benchTab?.getAttribute('aria-controls')).toBe('benchmark-tabpanel-ablation');

    // [LANDING-03] Cloned marquee track links are silenced from keyboard & screen readers
    const hiddenClones = container.querySelectorAll('[aria-hidden="true"] a[tabindex="-1"]');
    expect(hiddenClones.length).toBeGreaterThanOrEqual(12);

    // [LANDING-04] Zero double-counted scroll-mt-[108px] on top-level sections
    expect(container.querySelector('#benchmark-120k')?.className).not.toContain('scroll-mt-');
    expect(container.querySelector('#how-it-works')?.className).not.toContain('scroll-mt-');
    expect(container.querySelector('#pricing-plans')?.className).not.toContain('scroll-mt-');

    // [PERF-06] Below-the-fold paintings use loading="lazy"
    const lazyImgs = Array.from(container.querySelectorAll('img[loading="lazy"]'));
    expect(lazyImgs.length).toBeGreaterThanOrEqual(4);

    // [MOTION-03] Hero H1 carries [text-wrap:balance] and remains the SAME DOM node on EN <-> VI switch
    const heroH1Before = container.querySelector('#hero h1');
    expect(heroH1Before?.className).toContain('[text-wrap:balance]');
    await i18n.changeLanguage('vi');
    await waitFor(() => {
      expect(container.querySelector('#hero h1')?.textContent).toMatch(/Kiểm chứng/i);
    });
    const heroH1After = container.querySelector('#hero h1');
    expect(heroH1After).toBe(heroH1Before);
    expect(heroH1After?.textContent).toContain('\u00A0');
    // [LANDING-01] VI benchmark copy refers to "trích dẫn" (citations), not "bài" (#150/#151)
    expect(container.textContent).toContain('18.000 trích dẫn kiểm thử');
    expect(container.textContent).not.toContain('18.000 bài kiểm thử');
    expect(container.textContent).not.toContain('18.000 bài mẫu');

    // [RESP-05] Mobile drawer backdrop scrim opens and closes drawer on click
    const hamburger = screen.getByRole('button', { name: /mở hoặc đóng trình đơn điều hướng/i });
    fireEvent.click(hamburger);
    const backdrop = screen.getByTestId('landing-mobile-drawer-backdrop');
    expect(backdrop).toBeDefined();
    fireEvent.click(backdrop);
    expect(hamburger.getAttribute('aria-expanded')).toBe('false');

    // [A11Y-11] Zero heading skips in #how-it-works and footer
    expect(howItWorks.querySelector('h6')).toBeNull();
    const footer = container.querySelector('footer') as HTMLElement;
    expect(footer.querySelector('h2')).not.toBeNull();
    expect(footer.querySelector('h4')).toBeNull();

    unmount();

    // [LANDING-05] Authenticated navbar shows Dashboard instead of Sign in
    await i18n.changeLanguage('en');
    const { container: authContainer, unmount: unmountAuth } = renderWithProviders(
      <LandingPage />,
      { user: makeUser('user', 'pro'), initialRoute: '/' },
    );
    const headerText = authContainer.querySelector('header')?.textContent ?? '';
    expect(headerText).toContain('Dashboard');
    expect(headerText).not.toContain('Sign in');
    unmountAuth();
  });

  it('[A11Y-10] CitraFilm uses "Xem video giới thiệu" in VI and transfers keyboard focus to <video> on play', async () => {
    const playSpy = vi
      .spyOn(HTMLMediaElement.prototype, 'play')
      .mockImplementation(() => Promise.resolve());

    renderWithProviders(<SolvaFilmSection lang="vi" />, { user: null });

    const playBtn = screen.getByRole('button', { name: /Xem phim giới thiệu CITRA/i });
    expect(playBtn.textContent).toContain('Xem video giới thiệu');
    fireEvent.click(playBtn);

    await waitFor(() => {
      const video = screen.getByLabelText('Xem phim giới thiệu CITRA') as HTMLVideoElement;
      expect(video.tabIndex).toBe(0);
      expect(document.activeElement).toBe(video);
    });
    expect(playSpy).toHaveBeenCalled();
  });

  /* ================================================================
     4. PRICING, PRIVACY, TERMS & 404 ([PRICING-02..05], [LEGAL-01..03])
     ================================================================ */
  it('[PRICING-02..05 / RESP-10 / A11Y-13/14] hydrates live billing plans, displays Lecturer/Admin role pills & 2,000 cap, respects ?billing=monthly when authenticated, highlights active tier, fixes Cohort frame height & a11y', async () => {
    const getPlansSpy = vi.spyOn(api, 'getBillingPlans').mockResolvedValue({
      plans: [
        {
          tier: 'basic',
          name: 'Basic',
          tagline_en: 'Starter',
          tagline_vi: 'Cơ bản',
          badge_en: null,
          badge_vi: null,
          highlighted: false,
          monthly_price_usd: 0,
          annual_price_usd: 0,
          annual_monthly_equiv_usd: 0,
          annual_savings_usd: 0,
          annual_discount_pct: 0,
          max_uploads_per_month: 5,
          max_file_size_mb: 5,
          max_pages_per_pdf: 15,
          max_citations_per_essay: 30,
          max_batch_files: 1,
          max_classes: 0,
          history_retention_days: 7,
          allowed_export_formats: ['json'],
          allow_batch_upload: false,
          allow_deep_inspector: false,
          allow_serpapi_fallback: false,
          priority_processing: false,
          features_en: [],
          features_vi: [],
          limitations_en: [],
          limitations_vi: [],
        },
        {
          tier: 'pro',
          name: 'Pro',
          tagline_en: 'Pro',
          tagline_vi: 'Pro',
          badge_en: 'Popular',
          badge_vi: 'Phổ biến',
          highlighted: true,
          monthly_price_usd: 20,
          annual_price_usd: 192,
          annual_monthly_equiv_usd: 16,
          annual_savings_usd: 48,
          annual_discount_pct: 20,
          max_uploads_per_month: 60,
          max_file_size_mb: 25,
          max_pages_per_pdf: 100,
          max_citations_per_essay: 200,
          max_batch_files: 10,
          max_classes: 3,
          history_retention_days: 365,
          allowed_export_formats: ['json', 'csv', 'pdf', 'docx'],
          allow_batch_upload: true,
          allow_deep_inspector: true,
          allow_serpapi_fallback: false,
          priority_processing: false,
          features_en: [],
          features_vi: [],
          limitations_en: [],
          limitations_vi: [],
        },
        {
          tier: 'ultra',
          name: 'Ultra',
          tagline_en: 'Ultra',
          tagline_vi: 'Ultra',
          badge_en: null,
          badge_vi: null,
          highlighted: false,
          monthly_price_usd: 200,
          annual_price_usd: 1920,
          annual_monthly_equiv_usd: 160,
          annual_savings_usd: 480,
          annual_discount_pct: 20,
          max_uploads_per_month: 1000,
          max_file_size_mb: 100,
          max_pages_per_pdf: 500,
          max_citations_per_essay: 2000,
          max_batch_files: 50,
          max_classes: -1,
          history_retention_days: -1,
          allowed_export_formats: ['json', 'csv', 'pdf', 'docx'],
          allow_batch_upload: true,
          allow_deep_inspector: true,
          allow_serpapi_fallback: true,
          priority_processing: true,
          features_en: [],
          features_vi: [],
          limitations_en: [],
          limitations_vi: [],
        },
      ],
      current_subscription: null,
    });

    // Authenticated Pro (annual) user visiting /pricing?billing=monthly MUST see monthly billing
    const proAnnualUser = makeUser('user', 'pro', { billing_cycle: 'annual' });
    const { container, unmount } = renderWithProviders(
      <Routes>
        <Route path="/pricing" element={<PricingPage />} />
      </Routes>,
      {
        user: proAnnualUser,
        initialRoute: '/pricing?billing=monthly',
      },
    );

    await waitFor(() => {
      expect(getPlansSpy).toHaveBeenCalledTimes(1);
      // Hydrated Basic (5/mo) and Pro (60/mo) from live catalog!
      expect(screen.getByTestId('plan-card-basic').textContent).toContain('5 paper checks');
      expect(screen.getByTestId('plan-card-pro').textContent).toContain('60 paper checks');
    });

    // [PRICING-03] ?billing=monthly respected even though user.billing_cycle === 'annual'
    expect(screen.getByTestId('billing-toggle-monthly').getAttribute('aria-pressed')).toBe('true');
    expect(screen.getByTestId('pro-price-display').textContent).toContain('$20');

    // [PRICING-02] Role pills (Lecturer / Admin) & honest 2,000 citations cap
    expect(screen.getAllByTestId('pricing-role-pill-lecturer').length).toBeGreaterThanOrEqual(2);
    expect(screen.getAllByTestId('pricing-role-pill-admin').length).toBeGreaterThanOrEqual(2);
    expect(screen.getByTestId('plan-card-ultra').textContent).toContain('2,000 citations');
    expect(screen.getByTestId('plan-card-ultra').textContent).not.toContain('Unlimited citations');

    // [PRICING-05] Active Pro card highlighted & Dark Pro border softened
    expect(screen.getByTestId('plan-card-pro').getAttribute('data-active-tier')).toBe('true');
    expect(screen.getByTestId('active-tier-badge-pro')).toBeDefined();
    expect(screen.getByTestId('plan-card-basic').getAttribute('data-active-tier')).toBe('false');
    expect(screen.getByTestId('plan-card-pro').className).toContain('ring-emerald-500/20');

    // [RESP-10] md:grid-cols-2 applied on tier grid
    const tierGrid = screen.getByTestId('plan-card-basic').parentElement?.parentElement;
    expect(tierGrid?.className).toContain('md:grid-cols-2');

    // [PRICING-04] CohortBatchAuditWidget frame expanded to min-h-[468px]
    const cohortBackdrop = container.querySelector(
      'img[alt="Impressionist botanical painting backdrop for cohort thesis audit"]',
    );
    expect(cohortBackdrop?.parentElement?.className).toContain('min-h-[468px]');
    expect(cohortBackdrop?.parentElement?.className).not.toContain('lg:h-[440px]');

    // [A11Y-14] All 4 desktop comparison table header cells carry scope="col"
    const headers = Array.from(container.querySelectorAll('#compare-matrix table thead th'));
    expect(headers).toHaveLength(4);
    headers.forEach((th) => {
      expect(th.getAttribute('scope')).toBe('col');
    });

    unmount();

    // Public pricing page: <main id="pricing-main-content" tabIndex={-1}> & softened dark Pro border
    const { container: pubContainer } = renderWithProviders(
      <Routes>
        <Route path="/pricing" element={<PricingPage />} />
      </Routes>,
      { user: null, initialRoute: '/pricing' },
    );
    const pubMain = pubContainer.querySelector('main#pricing-main-content');
    expect(pubMain?.getAttribute('tabindex')).toBe('-1');
    expect(screen.getByTestId('plan-card-pro').className).toContain('dark:border-[#FBFAF6]/40');
  });

  it('[LEGAL-01..03 / RESP-02 / A11Y-13] fixes non-sticky #cookies/#retention sentinels, adds Privacy decision-support clause & token schema fix, lg:grid-cols-3, Terms §04 refund/proration clauses, and 404 main tabIndex', async () => {
    const { container: privacyContainer, unmount: unmountPrivacy } = renderWithProviders(
      <PrivacyPolicyPage />,
      { user: null, initialRoute: '/privacy' },
    );

    // [LEGAL-01] #cookies and #retention are non-sticky sentinel divs BEFORE SolvaStickyStackCard 1 & 2
    const cookiesSentinel = privacyContainer.querySelector('#cookies') as HTMLElement;
    const retentionSentinel = privacyContainer.querySelector('#retention') as HTMLElement;
    const stickyCard1 = screen.getByTestId('solva-sticky-card-1');
    const stickyCard2 = screen.getByTestId('solva-sticky-card-2');

    expect(cookiesSentinel).not.toBeNull();
    expect(retentionSentinel).not.toBeNull();
    expect(stickyCard1.contains(cookiesSentinel)).toBe(false);
    expect(stickyCard2.contains(retentionSentinel)).toBe(false);
    expect(
      cookiesSentinel.compareDocumentPosition(stickyCard1) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(
      retentionSentinel.compareDocumentPosition(stickyCard2) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();

    // [LEGAL-02] Academic Decision-Support clause + token schema (not stale jwt_token)
    const decisionClause = screen.getByTestId('privacy-decision-support-clause');
    expect(decisionClause.textContent).toMatch(/decision-support/i);
    fireEvent.click(screen.getByTestId('privacy-schema-toggle'));
    const dataSectionText = privacyContainer.querySelector('#data-collected')?.textContent ?? '';
    expect(dataSectionText).not.toContain('jwt_token');
    expect(dataSectionText).toContain('token');

    // [RESP-02] Section 01 cards use lg:grid-cols-3 (not md:grid-cols-3)
    const controllerSection = privacyContainer.querySelector('#controller') as HTMLElement;
    expect(controllerSection.querySelector('.lg\\:grid-cols-3')).not.toBeNull();
    expect(controllerSection.querySelector('.md\\:grid-cols-3')).toBeNull();

    // Subnav fade mask & main tabIndex={-1}
    expect(screen.getByTestId('privacy-subnav-fade-mask')).toBeDefined();
    expect(privacyContainer.querySelector('main#privacy-main-content')?.getAttribute('tabindex')).toBe(
      '-1',
    );
    unmountPrivacy();

    // [LEGAL-03] TermsOfServicePage Section 04 Refund, Proration & Dispute clause + fade mask + tabIndex
    const { container: termsContainer, unmount: unmountTerms } = renderWithProviders(
      <TermsOfServicePage />,
      { user: null, initialRoute: '/terms' },
    );
    const refundClause = screen.getByTestId('terms-refund-proration-clause');
    expect(refundClause.textContent).toMatch(/refund/i);
    expect(refundClause.textContent).toMatch(/proration/i);
    expect(refundClause.querySelector('a[href="mailto:privacy@citra.io.vn"]')).not.toBeNull();
    expect(screen.getByTestId('terms-subnav-fade-mask')).toBeDefined();
    expect(termsContainer.querySelector('main#terms-main-content')?.getAttribute('tabindex')).toBe(
      '-1',
    );
    unmountTerms();

    // NotFoundPage main landmark tabIndex={-1}
    const { container: nfContainer } = renderWithProviders(<NotFoundPage />, {
      user: null,
      initialRoute: '/missing-route-check',
    });
    expect(nfContainer.querySelector('main#not-found-main-content')?.getAttribute('tabindex')).toBe(
      '-1',
    );
  });
});
