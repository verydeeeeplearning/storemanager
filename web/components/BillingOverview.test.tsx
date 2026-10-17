/**
 * 결제 패널 - 점주가 구독 상태, 다음 청구 예정일, 최근 청구 결과를 보고
 * 결제수단 변경과 해지를 직접 요청할 수 있는가 (L3, PAY-01).
 *
 * 서버가 이미 `planRef`, `hasPaymentMethod`, `nextBillingAt`을 내려주는데 화면 경계가 버려
 * 점주는 플랜도 다음 청구일도 볼 수 없었고, 결제가 활성인 점주에게는 카드를 바꿀 방법이 없었다.
 * 또 가입 응답이 유실되어 결과가 UNKNOWN인 점주는 '확인하고 있습니다'만 보고 다시 등록할
 * 방법이 없었다(UNKNOWN은 스스로 풀리지 않는다).
 */
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { BillingPanel } from './BillingPanel';
import type { BillingDetails } from '@/lib/billing-details';

const { refresh } = vi.hoisted(() => ({ refresh: vi.fn() }));
vi.mock('next/navigation', () => ({ useRouter: () => ({ refresh }) }));

afterEach(() => { vi.unstubAllGlobals(); vi.unstubAllEnvs(); vi.clearAllMocks(); });

const base: BillingDetails = {
  state: 'PAYMENT_ACTIVE', billableStores: 3, billingRevision: 2, operationKind: 'SUBSCRIPTION_REGISTER',
  operationState: 'SUCCEEDED', pendingChargeCount: 0, adjustmentRequiredCount: 0,
  planRef: 'plan_standard', hasPaymentMethod: true, nextBillingAt: '2027-01-01T00:00:00Z',
  recentCharges: [{
    chargeId: 'c2', billingPeriod: '2026-10', billingRevision: 2, status: 'DECLINED', billableStores: 3,
    amountMinor: 33000, currency: 'KRW', adjustmentRequired: false,
  }, {
    chargeId: 'c1', billingPeriod: '2026-09', billingRevision: 2, status: 'SUCCEEDED', billableStores: 3,
    amountMinor: 33000, currency: 'KRW', adjustmentRequired: false,
  }],
};

function renderPanel(details: BillingDetails, state = details.state) {
  return render(<BillingPanel state={state} billableStores={details.billableStores} subscription={details} />);
}

describe('구독 요약', () => {
  it('플랜, 결제수단, 다음 청구 예정일, 최근 청구 결과를 한곳에 보여준다', () => {
    renderPanel(base);
    const summary = screen.getByRole('region', { name: '구독 요약' });
    expect(within(summary).getByText('표준')).toBeTruthy();
    expect(within(summary).getByText('카드 등록됨')).toBeTruthy();
    expect(within(summary).getByText('2027년 1월 1일')).toBeTruthy();
    // 가장 최근 청구가 먼저다. 지난 성공이 아니라 방금 거절된 것을 보여준다.
    expect(within(summary).getByText(/2026-10 · 청구 거절/)).toBeTruthy();
  });

  it('승인된 청구 일정이 없으면 날짜를 지어내지 않고 미정이라고 말한다', () => {
    renderPanel({ ...base, nextBillingAt: null });
    const summary = screen.getByRole('region', { name: '구독 요약' });
    expect(within(summary).getByText(/다음 청구 예정일/)).toBeTruthy();
    expect(within(summary).getByText(/미정/)).toBeTruthy();
    expect(within(summary).queryByText(/\d{4}년/)).toBeNull();
  });

  it('해지된 구독은 청구 예정이 없다고 말한다', () => {
    renderPanel({ ...base, state: 'CANCELLED', nextBillingAt: null, hasPaymentMethod: false });
    const summary = screen.getByRole('region', { name: '구독 요약' });
    expect(within(summary).getByText(/청구 예정이 없습니다/)).toBeTruthy();
    expect(within(summary).getByText('카드 없음')).toBeTruthy();
  });

  it('청구 기록이 없으면 없다고 말한다', () => {
    renderPanel({ ...base, recentCharges: [] });
    const summary = screen.getByRole('region', { name: '구독 요약' });
    expect(within(summary).getByText('아직 청구 기록이 없습니다')).toBeTruthy();
  });

  it('모르는 플랜 값은 그대로 보여주고 플랜이 없으면 선택 전이라고 말한다', () => {
    const { unmount } = renderPanel({ ...base, planRef: 'plan_custom_7' });
    expect(screen.getByText('plan_custom_7')).toBeTruthy();
    unmount();
    renderPanel({ ...base, planRef: null });
    expect(screen.getByText('선택 전')).toBeTruthy();
  });

  it('상세를 못 읽었을 때는 요약을 그리지 않는다', () => {
    render(<BillingPanel state="PAYMENT_ACTIVE" billableStores={3} subscription={null} />);
    expect(screen.queryByRole('region', { name: '구독 요약' })).toBeNull();
  });
});

describe('결제수단 변경', () => {
  it('활성 구독에서는 결제 연동이 없으면 막혀 있음을 말하고 눌러지는 버튼을 주지 않는다', () => {
    renderPanel(base);
    expect(screen.queryByRole('button', { name: '결제수단 변경' })).toBeNull();
    expect(screen.queryByRole('button', { name: '개발용 모의 결제수단 변경' })).toBeNull();
    expect(screen.getByText(/결제수단을 바꾸려면 결제 연동이 필요합니다/)).toBeTruthy();
  });

  it('개발용 모의 결제가 켜져 있으면 결제수단 변경 요청을 새 토큰으로 보낸다', async () => {
    vi.stubEnv('NEXT_PUBLIC_MOCK_BILLING', '1');
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({
      state: 'PAYMENT_ACTIVE', hasPaymentMethod: true, declineReason: null,
    })));
    vi.stubGlobal('fetch', fetchMock);
    renderPanel(base);

    fireEvent.click(screen.getByRole('button', { name: '개발용 모의 결제수단 변경' }));
    await waitFor(() => expect(refresh).toHaveBeenCalled());
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe('/api/billing/payment-methods');
    expect(init.method).toBe('POST');
    const body = JSON.parse(init.body as string);
    expect(body.paymentMethodToken).toMatch(/^tok_ok_dev_mock_/);
    expect(body).not.toHaveProperty('planRef'); // 구독을 새로 만드는 요청이 아니다.
  });

  it('결제수단 변경이 거절되면 거절이라고 말하고 활성 상태는 그대로 둔다', async () => {
    vi.stubEnv('NEXT_PUBLIC_MOCK_BILLING', '1');
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({
      state: 'PAYMENT_ACTIVE', hasPaymentMethod: true, declineReason: 'mock_declined',
    }))));
    renderPanel(base);
    fireEvent.click(screen.getByRole('button', { name: '개발용 모의 결제수단 변경' }));
    await waitFor(() => expect(screen.getByText(/카드사가 새 카드를 거절했습니다/)).toBeTruthy());
    expect(screen.getByRole('button', { name: '구독 해지' })).toBeTruthy();
  });

  it('결제수단 변경은 결과를 확인하는 중에는 다시 누를 수 없다', () => {
    vi.stubEnv('NEXT_PUBLIC_MOCK_BILLING', '1');
    renderPanel({ ...base, operationKind: 'METHOD_REGISTER', operationState: 'PENDING' });
    expect(screen.queryByRole('button', { name: '개발용 모의 결제수단 변경' })).toBeNull();
  });

  it('해지된 구독에는 결제수단 변경 대신 다시 등록을 안내한다', () => {
    vi.stubEnv('NEXT_PUBLIC_MOCK_BILLING', '1');
    renderPanel({ ...base, state: 'CANCELLED', nextBillingAt: null });
    expect(screen.queryByRole('button', { name: '개발용 모의 결제수단 변경' })).toBeNull();
    expect(screen.getByRole('button', { name: '개발용 모의 결제로 진행' })).toBeTruthy();
  });
});

describe('가입 결과를 확인하지 못한 경우', () => {
  const unknownRegistration: BillingDetails = {
    ...base, state: 'PAYMENT_PENDING', hasPaymentMethod: false, planRef: null, nextBillingAt: null,
    recentCharges: [], operationKind: 'SUBSCRIPTION_REGISTER', operationState: 'UNKNOWN',
  };

  it('결과가 UNKNOWN이면 다시 등록할 수 있다 (스스로 풀리지 않는다)', () => {
    vi.stubEnv('NEXT_PUBLIC_MOCK_BILLING', '1');
    renderPanel(unknownRegistration);
    expect(screen.getByText(/등록 결과를 확인하지 못했습니다/)).toBeTruthy();
    expect(screen.getByText(/다시 등록하면 이전 요청은 사용되지 않습니다/)).toBeTruthy();
    expect(screen.getByRole('button', { name: '개발용 모의 결제로 진행' })).toBeTruthy();
  });

  it('결과를 기다리는 중(PENDING)이면 중복 등록을 막는다', () => {
    vi.stubEnv('NEXT_PUBLIC_MOCK_BILLING', '1');
    renderPanel({ ...unknownRegistration, operationState: 'PENDING' });
    expect(screen.getByText(/카드 등록 결과를 확인하고 있습니다/)).toBeTruthy();
    expect(screen.queryByRole('button', { name: '개발용 모의 결제로 진행' })).toBeNull();
  });

  it('해지 결과가 UNKNOWN이어도 해지 문구는 그대로이고 등록 안내는 나오지 않는다', () => {
    renderPanel({ ...base, state: 'CANCELLED', operationKind: 'SUBSCRIPTION_CANCEL', operationState: 'UNKNOWN' });
    expect(screen.getByText(/해지는 적용됐고, 결제사 확인이 남아 있습니다/)).toBeTruthy();
    expect(screen.queryByText(/등록 결과를 확인하지 못했습니다/)).toBeNull();
  });
});
