import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { BillingPanel } from './BillingPanel';
import { TossBillingReturn } from './TossBillingReturn';

const { replace, refresh } = vi.hoisted(() => ({ replace: vi.fn(), refresh: vi.fn() }));
vi.mock('next/navigation', () => ({
  useRouter: () => ({ replace, refresh }),
  useSearchParams: () => new URLSearchParams('authKey=test-auth&customerKey=test-customer'),
}));

afterEach(() => { vi.unstubAllGlobals(); vi.clearAllMocks(); });

const subscription = {
  state: 'CANCELLED', billableStores: 5, billingRevision: 6,
  planRef: 'plan_standard', hasPaymentMethod: false, nextBillingAt: null,
  operationKind: 'SUBSCRIPTION_CANCEL', operationState: 'UNKNOWN',
  pendingChargeCount: 1, adjustmentRequiredCount: 1,
  recentCharges: [{
    chargeId: 'charge-1', billingPeriod: '2026-08', billingRevision: 4,
    status: 'SUCCEEDED', billableStores: 3, amountMinor: 330, currency: 'KRW',
    adjustmentRequired: true,
  }],
};

describe('billing recovery facts', () => {
  it('keeps cancellation separate from pending provider confirmation and money collected', () => {
    render(<BillingPanel state="CANCELLED" billableStores={5} subscription={subscription} />);
    expect(screen.getByText(/해지는 적용됐고, 결제사 확인이 남아 있습니다/)).toBeTruthy();
    expect(screen.getByText(/확인이 필요한 청구 1건/)).toBeTruthy();
    expect(screen.getByText(/환불·정산 검토가 필요한 청구 1건/)).toBeTruthy();
    expect(screen.getByText(/당시 과금 대상 3곳/)).toBeTruthy();
    expect(screen.getByText(/330/)).toBeTruthy();
    expect(screen.getByText('수금 완료')).toBeTruthy();
  });

  it('refreshes after a lost cancellation response without claiming failure', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('response lost')));
    render(<BillingPanel state="PAYMENT_ACTIVE" billableStores={3} />);
    fireEvent.click(screen.getByRole('button', { name: '구독 해지' }));
    fireEvent.click(screen.getByRole('button', { name: '해지하겠습니다' }));
    await waitFor(() => expect(refresh).toHaveBeenCalled());
    expect(screen.getByText(/해지 결과를 확인하지 못했습니다/)).toBeTruthy();
  });

  it('does not call an UNKNOWN registration a decline or a completed registration', async () => {
    vi.stubGlobal('fetch', vi.fn()
      .mockResolvedValueOnce(new Response(JSON.stringify({ paymentCustomerKey: 'test-customer' })))
      .mockResolvedValueOnce(new Response(JSON.stringify({
        state: 'PAYMENT_ACTIVE', operationState: 'UNKNOWN', declineReason: null,
      }))));
    render(<TossBillingReturn />);
    await waitFor(() => expect(screen.getByText(/등록 결과를 확인하고 있습니다/)).toBeTruthy());
    expect(replace).not.toHaveBeenCalled();
    expect(screen.queryByText(/카드사가 등록을 거절/)).toBeNull();
  });
});
