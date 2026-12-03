import { beforeEach, describe, expect, it, vi } from 'vitest';
import { Route, Routes } from 'react-router-dom';
import {
  api,
  type CheckoutSessionDetails,
  type Class,
} from '@/api/client';
import i18n from '@/i18n';
import enLocale from '@/i18n/locales/en.json';
import viLocale from '@/i18n/locales/vi.json';
import {
  fireEvent,
  makeUser,
  QUOTA_BY_TIER,
  renderWithProviders,
  screen,
  waitFor,
} from '@/test-utils';
import {
  resolveVNPayCheckoutState,
  StripeDemoCheckoutPage,
} from '@/pages/StripeDemoCheckoutPage';
import { BillingSuccessPage } from '@/pages/BillingSuccessPage';
import { ProfilePage } from '@/pages/ProfilePage';
import { SettingsPage } from '@/pages/SettingsPage';
import { AvatarUpload } from '@/components/AvatarUpload';

function makeCheckoutSessionDetails(
  overrides: Partial<CheckoutSessionDetails> = {},
): CheckoutSessionDetails {
  return {
    session_id: 'cs_stage_b_001',
    status: 'pending',
    payment_mode: 'stripe_test',
    merchant_name: 'CITRA',
    customer_email: 'student@university.edu',
    customer_name: 'Nguyen Bao Minh',
    plan_tier: 'ultra',
    plan_name: 'CITRA Ultra',
    billing_cycle: 'annual',
    subtotal_usd: 1920,
    discount_usd: 0,
    amount_usd: 1920,
    amount_vnd: 48000000,
    usd_to_vnd_rate: 25000,
    monthly_equivalent_usd: 160,
    annual_savings_usd: 480,
    currency: 'usd',
    vnpay_enabled: true,
    vnpay_mode: 'sandbox',
    features_en: [
      'Up to 100 MB & 500 pages',
      'Unlimited citations verified per document',
    ],
    features_vi: [
      'Tối đa 100 MB và 500 trang',
      'Không giới hạn số lượng trích dẫn trong mỗi tài liệu',
    ],
    ...overrides,
  };
}

function collectLocalePaths(
  obj: Record<string, unknown>,
  prefix = '',
): string[] {
  const out: string[] = [];
  for (const [k, v] of Object.entries(obj)) {
    const next = prefix ? `${prefix}.${k}` : k;
    if (v !== null && typeof v === 'object' && !Array.isArray(v)) {
      out.push(...collectLocalePaths(v as Record<string, unknown>, next));
    } else {
      out.push(next);
    }
  }
  return out;
}

describe('Stage B — Profile, Settings, VNPay Sandbox Checkout & Bilingual I18n', () => {
  beforeEach(async () => {
    vi.restoreAllMocks();
    localStorage.clear();
    await i18n.changeLanguage('en');
  });

  // -------------------------------------------------------------------------
  // 1. StripeDemoCheckoutPage & BillingSuccessPage (User Decision #3 + BILLING-01..05)
  // -------------------------------------------------------------------------
  describe('Billing & VNPay Sandbox Checkout ([BILLING-01..05], Decision #3)', () => {
    it('renders crisp SANDBOX badge + sandbox bank hint when vnpay_enabled=true and vnpay_mode is sandbox/simulated_sandbox', async () => {
      vi.spyOn(api, 'getCheckoutSessionDetails').mockResolvedValue(
        makeCheckoutSessionDetails({
          vnpay_enabled: true,
          vnpay_mode: 'sandbox',
        }),
      );
      vi.spyOn(api, 'createVNPayPaymentUrl').mockResolvedValue({
        session_id: 'cs_stage_b_001',
        payment_url: 'https://sandbox.vnpayment.vn/paymentv2/vpcpay.html',
        vnp_txn_ref: 'CITRASANDBOX01',
        vnp_amount: 4800000000,
        amount_vnd: 48000000,
        amount_usd: 1920,
        usd_to_vnd_rate: 25000,
        bank_code: 'NCB',
        tmn_code: 'CITRASBX',
        create_date: '20261203120000',
        expire_date: '20261203121500',
        order_info: 'CITRA Ultra annual',
        external_redirect: false,
        vnp_params: {},
        supported_banks: [],
        sandbox_test_cards: [],
      });

      renderWithProviders(
        <Routes>
          <Route path="/billing/checkout" element={<StripeDemoCheckoutPage />} />
        </Routes>,
        {
          user: makeUser('user', 'basic'),
          initialRoute: '/billing/checkout?session_id=cs_stage_b_001',
        },
      );

      const expressBtn = await screen.findByTestId('express-vnpay-btn');
      expect(expressBtn).toBeDefined();
      expect(screen.getByTestId('express-vnpay-sandbox-badge').textContent).toBe('SANDBOX');

      // Switch to VNPay tab
      fireEvent.click(screen.getByTestId('method-tab-vnpay'));
      expect(screen.getByTestId('vnpay-sandbox-badge').textContent).toBe('SANDBOX');
      expect(screen.getByTestId('vnpay-sandbox-hint').textContent).toContain('NCB');
      expect(screen.getByTestId('vnpay-sandbox-hint').textContent).toContain(
        '9704198526191432198',
      );

      // Launch VNPay gateway modal -> sandbox card helper is available even outside VITE_DEMO_MODE
      fireEvent.click(screen.getByTestId('vnpay-launch-gateway-btn'));
      expect(await screen.findByTestId('vnpay-gateway-modal')).toBeDefined();
      expect(screen.getByTestId('vnpay-testcard-00')).toBeDefined();
    });

    it('hides Express VNPay CTA and disables VNPay tab with Unavailable label when vnpay_enabled=false (never fires 503)', async () => {
      vi.spyOn(api, 'getCheckoutSessionDetails').mockResolvedValue(
        makeCheckoutSessionDetails({
          vnpay_enabled: false,
          vnpay_mode: 'disabled',
          supported_payment_methods: ['card', 'apple_pay', 'google_pay'],
        }),
      );
      const createUrlSpy = vi.spyOn(api, 'createVNPayPaymentUrl');

      const { unmount } = renderWithProviders(
        <Routes>
          <Route path="/billing/checkout" element={<StripeDemoCheckoutPage />} />
        </Routes>,
        {
          user: makeUser('user', 'basic'),
          initialRoute: '/billing/checkout?session_id=cs_stage_b_001',
        },
      );

      await screen.findByTestId('stripe-demo-checkout-page');
      expect(screen.queryByTestId('express-vnpay-btn')).toBeNull();

      const vnpayTab = screen.getByTestId('method-tab-vnpay') as HTMLButtonElement;
      expect(vnpayTab.disabled).toBe(true);
      expect(vnpayTab.getAttribute('aria-disabled')).toBe('true');
      expect(vnpayTab.textContent).toContain('Unavailable');

      fireEvent.click(vnpayTab);
      expect(screen.queryByTestId('vnpay-tab-panel')).toBeNull();
      expect(createUrlSpy).not.toHaveBeenCalled();
      unmount();

      // Vietnamese disabled label
      await i18n.changeLanguage('vi');
      renderWithProviders(
        <Routes>
          <Route path="/billing/checkout" element={<StripeDemoCheckoutPage />} />
        </Routes>,
        {
          user: makeUser('user', 'basic'),
          initialRoute: '/billing/checkout?session_id=cs_stage_b_001',
        },
      );

      await screen.findByTestId('stripe-demo-checkout-page');
      const viTab = screen.getByTestId('method-tab-vnpay') as HTMLButtonElement;
      expect(viTab.disabled).toBe(true);
      expect(viTab.textContent).toContain('Tạm ngưng');
    });

    it('omits SANDBOX badge/hint when vnpay_mode is live', async () => {
      const state = resolveVNPayCheckoutState(
        makeCheckoutSessionDetails({ vnpay_enabled: true, vnpay_mode: 'live' }),
        false,
      );
      expect(state).toEqual({ enabled: true, mode: 'live', isSandbox: false });

      vi.spyOn(api, 'getCheckoutSessionDetails').mockResolvedValue(
        makeCheckoutSessionDetails({ vnpay_enabled: true, vnpay_mode: 'live' }),
      );
      renderWithProviders(
        <Routes>
          <Route path="/billing/checkout" element={<StripeDemoCheckoutPage />} />
        </Routes>,
        {
          user: makeUser('user', 'basic'),
          initialRoute: '/billing/checkout?session_id=cs_stage_b_001',
        },
      );

      await screen.findByTestId('stripe-demo-checkout-page');
      expect(screen.queryByTestId('express-vnpay-sandbox-badge')).toBeNull();
      fireEvent.click(screen.getByTestId('method-tab-vnpay'));
      expect(screen.queryByTestId('vnpay-sandbox-badge')).toBeNull();
      expect(screen.queryByTestId('vnpay-sandbox-hint')).toBeNull();
    });

    it('[BILLING-02] clears stale card validation errors immediately when switching payment method tabs', async () => {
      vi.spyOn(api, 'getCheckoutSessionDetails').mockResolvedValue(
        makeCheckoutSessionDetails({
          vnpay_enabled: true,
          vnpay_mode: 'simulated_sandbox',
        }),
      );

      renderWithProviders(
        <Routes>
          <Route path="/billing/checkout" element={<StripeDemoCheckoutPage />} />
        </Routes>,
        {
          user: makeUser('user', 'basic'),
          initialRoute: '/billing/checkout?session_id=cs_stage_b_001',
        },
      );

      const cardInput = await screen.findByTestId('stripe-card-number-input');
      // Enter an invalid card number failing Luhn check and submit form
      fireEvent.change(cardInput, { target: { value: '4111 1111 1111 1112' } });
      fireEvent.change(screen.getByTestId('stripe-expiry-input'), { target: { value: '12/29' } });
      fireEvent.change(screen.getByTestId('stripe-cvc-input'), { target: { value: '123' } });
      fireEvent.change(screen.getByTestId('stripe-billing-zip-input'), { target: { value: '700000' } });
      fireEvent.submit(cardInput.closest('form')!);

      expect(await screen.findByTestId('checkout-error-banner')).toBeDefined();

      // Switch Card -> VNPay clears stale error immediately
      fireEvent.click(screen.getByTestId('method-tab-vnpay'));
      expect(screen.queryByTestId('checkout-error-banner')).toBeNull();

      // Switch back to Card -> trigger error again -> switch to Apple Pay -> cleared
      fireEvent.click(screen.getByTestId('method-tab-card'));
      fireEvent.submit(screen.getByTestId('stripe-card-number-input').closest('form')!);
      expect(await screen.findByTestId('checkout-error-banner')).toBeDefined();

      fireEvent.click(screen.getByTestId('method-tab-apple-pay'));
      expect(screen.queryByTestId('checkout-error-banner')).toBeNull();
    });

    it('[BILLING-03] replaces dishonest "Unlimited citations" copy with fair-use 2,000 citations cap and fixes dark-mode country select border', async () => {
      vi.spyOn(api, 'getCheckoutSessionDetails').mockResolvedValue(
        makeCheckoutSessionDetails(),
      );

      const { unmount } = renderWithProviders(
        <Routes>
          <Route path="/billing/checkout" element={<StripeDemoCheckoutPage />} />
        </Routes>,
        {
          user: makeUser('user', 'basic'),
          initialRoute: '/billing/checkout?session_id=cs_stage_b_001',
        },
      );

      const summaryEn = await screen.findByTestId('checkout-order-summary-panel');
      expect(summaryEn.textContent).toContain('Up to 2,000 citations / paper (fair-use cap)');
      expect(summaryEn.textContent).not.toMatch(/Unlimited citations/i);

      const countrySelect = screen.getByTestId('stripe-billing-country-select');
      expect(countrySelect.className).toContain('border-slate-300');
      expect(countrySelect.className).toContain('dark:border-slate-700');
      unmount();

      await i18n.changeLanguage('vi');
      renderWithProviders(
        <Routes>
          <Route path="/billing/checkout" element={<StripeDemoCheckoutPage />} />
        </Routes>,
        {
          user: makeUser('user', 'basic'),
          initialRoute: '/billing/checkout?session_id=cs_stage_b_001',
        },
      );

      const summaryVi = await screen.findByTestId('checkout-order-summary-panel');
      expect(summaryVi.textContent).toContain('Tối đa 2.000 trích dẫn / bài (hạn mức hợp lý)');
      expect(summaryVi.textContent).not.toContain('Không giới hạn số lượng trích dẫn');
    });

    it('BillingSuccessPage shows SANDBOX badge on VNPay sandbox receipt and payment date/invoice ID on Stripe receipt', async () => {
      const proUser = makeUser('user', 'pro');
      vi.spyOn(api, 'verifyCheckoutSession').mockResolvedValueOnce({
        status: 'succeeded',
        message: 'Paid',
        user: proUser,
        subscription: {
          plan_tier: 'pro',
          plan_name: 'Pro',
          billing_cycle: 'annual',
          subscription_status: 'active',
          cancel_at_period_end: false,
          current_period_start: '2026-12-01T00:00:00Z',
          current_period_end: '2027-12-01T00:00:00Z',
          quota: QUOTA_BY_TIER.pro,
        },
        transaction: {
          id: 42,
          user_id: proUser.id,
          stripe_session_id: 'cs_vnp_sbx_42',
          stripe_payment_intent_id: 'vnp_14900123',
          plan_tier: 'pro',
          plan_name: 'Pro',
          billing_cycle: 'annual',
          amount_usd: 192,
          amount_vnd: 4800000,
          currency: 'usd',
          status: 'succeeded',
          payment_mode: 'vnpay_sandbox',
          payment_method: 'vnpay',
          card_brand: 'ncb',
          card_last4: '2198',
          vnp_txn_ref: 'CITRA42SBX',
          vnp_bank_code: 'NCB',
          created_at: '2026-12-01T08:00:00Z',
          paid_at: '2026-12-01T08:02:00Z',
        },
      });

      const { unmount } = renderWithProviders(
        <Routes>
          <Route path="/billing/success" element={<BillingSuccessPage />} />
        </Routes>,
        {
          user: proUser,
          initialRoute: '/billing/success?session_id=cs_vnp_sbx_42',
        },
      );

      expect(await screen.findByTestId('receipt-vnpay-sandbox-badge')).toBeDefined();
      expect(screen.getByTestId('receipt-vnpay-sandbox-badge').textContent).toBe('SANDBOX');
      expect(screen.getByTestId('receipt-paid-date').textContent).toBeTruthy();
      unmount();

      // Stripe receipt shows invoice ID and no VNPay sandbox badge
      vi.spyOn(api, 'verifyCheckoutSession').mockResolvedValueOnce({
        status: 'succeeded',
        message: 'Paid',
        user: proUser,
        subscription: {
          plan_tier: 'pro',
          plan_name: 'Pro',
          billing_cycle: 'monthly',
          subscription_status: 'active',
          cancel_at_period_end: false,
          current_period_start: '2026-12-01T00:00:00Z',
          current_period_end: '2027-01-01T00:00:00Z',
          quota: QUOTA_BY_TIER.pro,
        },
        transaction: {
          id: 77,
          user_id: proUser.id,
          stripe_session_id: 'cs_stripe_77',
          stripe_payment_intent_id: 'pi_77',
          plan_tier: 'pro',
          plan_name: 'Pro',
          billing_cycle: 'monthly',
          amount_usd: 20,
          currency: 'usd',
          status: 'succeeded',
          payment_mode: 'stripe_test',
          payment_method: 'card',
          card_brand: 'visa',
          card_last4: '4242',
          created_at: '2026-12-01T08:00:00Z',
          paid_at: '2026-12-01T08:01:00Z',
        },
      });

      renderWithProviders(
        <Routes>
          <Route path="/billing/success" element={<BillingSuccessPage />} />
        </Routes>,
        {
          user: proUser,
          initialRoute: '/billing/success?session_id=cs_stripe_77',
        },
      );

      expect(await screen.findByTestId('receipt-invoice-id')).toBeDefined();
      expect(screen.getByTestId('receipt-invoice-id').textContent).toBe('INV-0077');
      expect(screen.queryByTestId('receipt-vnpay-sandbox-badge')).toBeNull();
    });
  });

  // -------------------------------------------------------------------------
  // 2. ProfilePage & AvatarUpload ([PROFILE-01..03], [I18N-04])
  // -------------------------------------------------------------------------
  describe('ProfilePage & AvatarUpload ([PROFILE-01..03], [I18N-04])', () => {
    it('[PROFILE-01] wraps Leave Class in ConfirmationModal with class name and never leaves on a single click', async () => {
      const enrolled: Class[] = [
        {
          id: 19,
          name: 'KLTN AI Research 2026',
          description: 'Capstone cohort',
          teacher_id: 2,
          teacher_username: 'prof_tran',
          created_at: '2026-10-01T00:00:00Z',
          student_count: 25,
          essay_count: 14,
        },
      ];
      vi.spyOn(api, 'listEnrolledClasses').mockResolvedValue(enrolled);
      const leaveSpy = vi
        .spyOn(api, 'leaveClass')
        .mockResolvedValue({ status: 'left', class_id: 19 });

      renderWithProviders(<ProfilePage />, {
        user: makeUser('user', 'pro'),
      });

      const leaveBtn = await screen.findByTestId('profile-leave-class-19');
      fireEvent.click(leaveBtn);

      // Must NOT leave immediately on first click
      expect(leaveSpy).not.toHaveBeenCalled();

      // Confirmation dialog names the class clearly
      const dialog = await screen.findByRole('dialog');
      expect(dialog.textContent).toContain('KLTN AI Research 2026');

      // Cancelling closes dialog and keeps class enrolled
      fireEvent.click(screen.getByTestId('confirmation-cancel-btn'));
      await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
      expect(leaveSpy).not.toHaveBeenCalled();
      expect(screen.getByTestId('profile-leave-class-19')).toBeDefined();

      // Re-open and confirm -> calls leaveClass(19) and removes class
      fireEvent.click(screen.getByTestId('profile-leave-class-19'));
      fireEvent.click(await screen.findByTestId('confirmation-confirm-btn'));

      await waitFor(() => expect(leaveSpy).toHaveBeenCalledWith(19));
      await waitFor(() =>
        expect(screen.queryByTestId('profile-enrolled-classes')).toBeNull(),
      );
    });

    it('[PROFILE-02] shows explicit inline validation when Full Name is cleared and never fakes Profile Updated toast', async () => {
      vi.spyOn(api, 'listEnrolledClasses').mockResolvedValue([]);
      const updateSpy = vi.spyOn(api, 'updateMe').mockResolvedValue(
        makeUser('user', 'pro', { full_name: 'Dr. Le Minh' }),
      );

      renderWithProviders(<ProfilePage />, {
        user: makeUser('user', 'pro', { full_name: 'Nguyen Van A' }),
      });

      const fullNameInput = screen.getByTestId('profile-fullname-input') as HTMLInputElement;
      expect(fullNameInput.value).toBe('Nguyen Van A');

      // Clear Full Name to whitespace and submit
      fireEvent.change(fullNameInput, { target: { value: '   ' } });
      fireEvent.submit(fullNameInput.closest('form')!);

      const inlineErr = await screen.findByTestId('profile-fullname-error');
      expect(inlineErr.getAttribute('role')).toBe('alert');
      // Only a single field-level alert should announce (no duplicate form-level alert)
      expect(screen.getAllByRole('alert')).toHaveLength(1);
      expect(fullNameInput.getAttribute('aria-invalid')).toBe('true');
      expect(updateSpy).not.toHaveBeenCalled();
      expect(screen.queryByText(/Profile Updated/i)).toBeNull();

      // Enter a valid Full Name -> error clears and updateMe receives trimmed full_name
      fireEvent.change(fullNameInput, { target: { value: '  Dr. Le Minh  ' } });
      expect(screen.queryByTestId('profile-fullname-error')).toBeNull();
      fireEvent.submit(fullNameInput.closest('form')!);

      await waitFor(() =>
        expect(updateSpy).toHaveBeenCalledWith(
          expect.objectContaining({ full_name: 'Dr. Le Minh' }),
        ),
      );
    });

    it('[PROFILE-03] & [I18N-04] AvatarUpload wires Remove photo to api.deleteMyAvatar, adds role="alert" on error, and localizes Zoom labels in EN/VI', async () => {
      const updatedUser = makeUser('user', 'pro', { avatar_url: null });
      const deleteSpy = vi
        .spyOn(api, 'deleteMyAvatar')
        .mockResolvedValue(updatedUser);
      const onSuccess = vi.fn();

      // Without avatar -> Remove photo button is not shown
      const { container: emptyContainer, unmount: uEmpty } = renderWithProviders(
        <AvatarUpload currentAvatarUrl={null} onSuccess={onSuccess} size="lg" />,
      );
      expect(screen.queryByTestId('avatar-remove-btn')).toBeNull();

      // Invalid file type -> renders error with role="alert"
      const emptyFileInput = emptyContainer.querySelector(
        'input[type="file"]',
      ) as HTMLInputElement;
      const badFile = new File(['hello'], 'notes.txt', { type: 'text/plain' });
      fireEvent.change(emptyFileInput, { target: { files: [badFile] } });
      const alertEl = await screen.findByTestId('avatar-error-alert');
      expect(alertEl.getAttribute('role')).toBe('alert');
      uEmpty();

      // With avatar in VI -> localized "Xóa ảnh" + localized Zoom aria-labels ("Thu nhỏ", "Phóng to", "Mức thu phóng")
      await i18n.changeLanguage('vi');
      renderWithProviders(
        <AvatarUpload
          currentAvatarUrl="/api/avatars/1.png"
          onSuccess={onSuccess}
          size="lg"
        />,
      );

      const removeBtn = screen.getByTestId('avatar-remove-btn');
      expect(removeBtn.textContent).toContain('Xóa ảnh');

      // Enter adjust mode to inspect localized zoom controls & dark-mode slider visibility
      fireEvent.click(screen.getByTestId('avatar-adjust-btn'));
      expect(screen.getByRole('button', { name: 'Thu nhỏ' })).toBeDefined();
      expect(screen.getByRole('button', { name: 'Phóng to' })).toBeDefined();
      const zoomSlider = screen.getByTestId('avatar-zoom-slider');
      expect(zoomSlider.getAttribute('aria-label')).toBe('Mức thu phóng');
      expect(zoomSlider.className).toContain('dark:accent-slate-100');
      expect(zoomSlider.className).not.toContain('accent-indigo-600');

      // Exit adjust mode and click Remove photo -> invokes api.deleteMyAvatar()
      fireEvent.click(screen.getByRole('button', { name: /Hủy/i }));
      fireEvent.click(screen.getByTestId('avatar-remove-btn'));

      await waitFor(() => {
        expect(deleteSpy).toHaveBeenCalledTimes(1);
        expect(onSuccess).toHaveBeenCalledWith(updatedUser);
      });
    });
  });

  // -------------------------------------------------------------------------
  // 3. SettingsPage ([SETTINGS-01..02], [ADMIN-14])
  // -------------------------------------------------------------------------
  describe('SettingsPage ([SETTINGS-01..02], [ADMIN-14])', () => {
    it('[SETTINGS-01] displays inline renewal date, formatted transaction dates & invoice IDs, and AA/AAA emerald Paid badges', async () => {
      vi.spyOn(api, 'getMySubscription').mockResolvedValue({
        subscription: {
          plan_tier: 'pro',
          plan_name: 'Pro',
          billing_cycle: 'annual',
          subscription_status: 'active',
          cancel_at_period_end: false,
          current_period_start: '2026-11-15T00:00:00Z',
          current_period_end: '2027-11-15T00:00:00Z',
          quota: QUOTA_BY_TIER.pro,
        },
        transactions: [
          {
            id: 58,
            user_id: 10,
            stripe_session_id: 'cs_pro_58',
            stripe_payment_intent_id: 'pi_pro_58',
            plan_tier: 'pro',
            plan_name: 'Pro',
            billing_cycle: 'annual',
            amount_usd: 192,
            currency: 'usd',
            status: 'succeeded',
            payment_mode: 'stripe_test',
            payment_method: 'card',
            card_brand: 'visa',
            card_last4: '4242',
            created_at: '2026-11-15T08:00:00Z',
            paid_at: '2026-11-15T08:02:00Z',
          },
          {
            id: 59,
            user_id: 10,
            stripe_session_id: 'cs_vnp_59',
            stripe_payment_intent_id: 'vnp_1490059',
            plan_tier: 'pro',
            plan_name: 'Pro',
            billing_cycle: 'monthly',
            amount_usd: 20,
            amount_vnd: 500000,
            currency: 'usd',
            status: 'succeeded',
            payment_mode: 'vnpay_sandbox',
            payment_method: 'vnpay',
            card_brand: 'ncb',
            card_last4: '2198',
            vnp_txn_ref: 'CITRA59VNP',
            vnp_bank_code: 'NCB',
            created_at: '2026-12-01T08:00:00Z',
            paid_at: '2026-12-01T08:05:00Z',
          },
        ],
      });
      vi.spyOn(api, 'listApiKeys').mockResolvedValue([]);

      renderWithProviders(<SettingsPage />, {
        user: makeUser('user', 'pro', {
          billing_cycle: 'annual',
          current_period_end: '2027-11-15T00:00:00Z',
        }),
      });

      const renewalEl = await screen.findByTestId('settings-renewal-date');
      expect(renewalEl.textContent).toContain('Renews');
      expect(renewalEl.textContent).toContain('Nov 15, 2027');

      // Active Pro tier badge uses semantic primary token (no dark-on-dark bg-indigo-600)
      const tierBadge = screen.getByTestId('settings-active-tier-badge');
      expect(tierBadge.className).toContain('bg-primary');
      expect(tierBadge.className).toContain('text-primary-foreground');
      expect(tierBadge.className).not.toContain('bg-indigo-600');

      // Recent Billing History rows include formatted dates, invoice/order IDs, and emerald Paid badge
      expect(screen.getByTestId('settings-tx-date-58').textContent).toContain('Nov 15, 2026');
      expect(screen.getByTestId('settings-tx-ref-58').textContent).toContain('INV-0058');
      expect(screen.getByTestId('settings-tx-date-59').textContent).toContain('Dec 1, 2026');
      expect(screen.getByTestId('settings-tx-ref-59').textContent).toContain('CITRA59VNP');

      const paidBadge = screen.getByTestId('settings-tx-status-58');
      expect(paidBadge.textContent).toBe('Paid');
      expect(paidBadge.className).toContain('bg-emerald-50');
      expect(paidBadge.className).toContain('text-emerald-700');
      expect(paidBadge.className).toContain('dark:bg-emerald-950/60');
      expect(paidBadge.className).toContain('dark:text-emerald-300');
    });

    it('[SETTINGS-02] adds top-right X close button and password show/hide eye toggle to delete-account-modal', async () => {
      vi.spyOn(api, 'getMySubscription').mockResolvedValue({
        subscription: {
          plan_tier: 'basic',
          plan_name: 'Basic',
          billing_cycle: null,
          subscription_status: 'active',
          cancel_at_period_end: false,
          current_period_start: null,
          current_period_end: null,
          quota: QUOTA_BY_TIER.basic,
        },
        transactions: [],
      });
      vi.spyOn(api, 'listApiKeys').mockResolvedValue([]);

      renderWithProviders(<SettingsPage />, {
        user: makeUser('user', 'basic', { has_password: true }),
      });

      fireEvent.click(await screen.findByTestId('settings-delete-account-btn'));
      expect(await screen.findByTestId('delete-account-modal')).toBeDefined();

      const pwInput = screen.getByTestId(
        'delete-account-password-input',
      ) as HTMLInputElement;
      const toggleBtn = screen.getByTestId('delete-account-password-toggle');
      expect(pwInput.type).toBe('password');
      expect(toggleBtn.getAttribute('aria-pressed')).toBe('false');

      fireEvent.click(toggleBtn);
      expect(pwInput.type).toBe('text');
      expect(toggleBtn.getAttribute('aria-pressed')).toBe('true');

      fireEvent.click(toggleBtn);
      expect(pwInput.type).toBe('password');

      // Top-right X button transitions .t-modal from is-open -> is-closing before unmount
      const globalFlags = globalThis as { __CITRA_ENABLE_TEST_MOTION__?: boolean };
      globalFlags.__CITRA_ENABLE_TEST_MOTION__ = true;
      try {
        const panel = screen.getByTestId('delete-account-dialog-panel');
        expect(panel.className).toContain('is-open');
        expect(panel.className).not.toContain('is-closing');

        fireEvent.click(screen.getByTestId('delete-account-close-btn'));
        expect(panel.className).toContain('is-closing');
        expect(panel.className).not.toContain('is-open');

        await waitFor(() =>
          expect(screen.queryByTestId('delete-account-modal')).toBeNull(),
        );
      } finally {
        globalFlags.__CITRA_ENABLE_TEST_MOTION__ = false;
      }
    });

    it('[ADMIN-14] shows sole-admin protection note and disables Delete Account danger button for admins', async () => {
      vi.spyOn(api, 'getMySubscription').mockResolvedValue({
        subscription: {
          plan_tier: 'ultra',
          plan_name: 'Ultra',
          billing_cycle: null,
          subscription_status: 'active',
          cancel_at_period_end: false,
          current_period_start: null,
          current_period_end: null,
          quota: QUOTA_BY_TIER.ultra,
        },
        transactions: [],
      });
      vi.spyOn(api, 'listApiKeys').mockResolvedValue([]);
      const deleteSpy = vi.spyOn(api, 'deleteMyAccount');

      renderWithProviders(<SettingsPage />, {
        user: makeUser('admin', 'ultra'),
      });

      const note = await screen.findByTestId('settings-admin-delete-note');
      expect(note.textContent).toMatch(/Administrator accounts are protected/i);

      const deleteBtn = screen.getByTestId(
        'settings-delete-account-btn',
      ) as HTMLButtonElement;
      expect(deleteBtn.disabled).toBe(true);

      fireEvent.click(deleteBtn);
      expect(screen.queryByTestId('delete-account-modal')).toBeNull();
      expect(deleteSpy).not.toHaveBeenCalled();
    });
  });

  // -------------------------------------------------------------------------
  // 4. Bilingual EN/VI Locale Parity & Terminology ([I18N-07/08/10])
  // -------------------------------------------------------------------------
  describe('Bilingual EN/VI Locale Parity & Terminology ([I18N-07/08/10])', () => {
    it('maintains 100% key parity and enforces unified VI terminology without machine-translated or colloquial phrases', () => {
      const enPaths = new Set(
        collectLocalePaths(enLocale as Record<string, unknown>),
      );
      const viPaths = new Set(
        collectLocalePaths(viLocale as Record<string, unknown>),
      );

      expect([...viPaths].filter((k) => !enPaths.has(k))).toEqual([]);
      expect([...enPaths].filter((k) => !viPaths.has(k))).toEqual([]);

      // Terminology consistency in VI
      expect(viLocale.nav.systemHealth).toBe('Trạng thái hệ thống');
      expect(viLocale.admin.systemHealth).toBe('Trạng thái hệ thống');
      expect(viLocale.nav.pendingReviews).toBe('Danh sách cần xem xét');
      expect(viLocale.teacher.pendingReviews).toBe('Danh sách cần xem xét');
      expect(viLocale.nav.auditLog).toBe('Nhật ký duyệt trích dẫn');
      expect(viLocale.admin.auditLog).toBe('Nhật ký duyệt trích dẫn');
      expect(viLocale.sharedReport.verdictDistributionTitle).toBe('Phân bố kết quả');
      expect(viLocale.admin.verdictsByLabel).toBe('Phân bố kết quả theo nhãn');

      const rawVi = JSON.stringify(viLocale);
      expect(rawVi).not.toContain('Phân bổ');
      expect(rawVi).not.toContain('Sức khỏe hệ thống');
      expect(rawVi).not.toContain('Xem phim');
      expect(rawVi).not.toContain('Nội dung trích dẫn trích từ bài');
      expect(rawVi).not.toContain('còn mở được không');
      expect(rawVi).not.toContain('gọn đẹp');

      // Synchronous i18n.t lookup works cleanly for both EN & VI
      expect(i18n.t('profile.removePhoto', { lng: 'en' })).toBe('Remove photo');
      expect(i18n.t('profile.removePhoto', { lng: 'vi' })).toBe('Xóa ảnh');
      expect(i18n.t('checkout.vnpaySandboxBadge', { lng: 'en' })).toBe('SANDBOX');
      expect(i18n.t('checkout.vnpayUnavailableBadge', { lng: 'vi' })).toBe('Tạm ngưng');
    });
  });
});
