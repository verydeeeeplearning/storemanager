/**
 * 토스 결제창에서 돌아온 뒤 - 이미 결제가 활성인 점주의 카드 변경 (L3, PAY-01).
 *
 * 활성 구독에서 카드를 바꿀 때 구독 등록(`POST /subscriptions`)으로 보내면 구독 revision이
 * 계약 변경으로 올라가, 이미 승인된 청구 주기가 `billing_revision_changed`로 전송되지 못한다.
 * 카드만 바꾸는 요청(`POST /payment-methods`)은 청구 승인을 막지 않는다
 * (`test_billing_method_replacement_admission_pg.py`). 그래서 서버가 알려준 현재 상태가
 * 활성이면 결제수단 변경 경로로 보낸다.
 */
import { render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { TossBillingReturn } from './TossBillingReturn';

const { replace, refresh } = vi.hoisted(() => ({ replace: vi.fn(), refresh: vi.fn() }));
vi.mock('next/navigation', () => ({
  useRouter: () => ({ replace, refresh }),
  useSearchParams: () => new URLSearchParams('authKey=test-auth&customerKey=test-customer'),
}));

afterEach(() => { vi.unstubAllGlobals(); vi.clearAllMocks(); });

type Json = Record<string, unknown>;

/** 주소와 메서드로 응답을 고르는 가짜 fetch. 호출 순서는 `calls`에 남는다. */
function stubBackend(routes: {
  current: Json[];
  subscriptions?: Json;
  paymentMethods?: Json;
}) {
  const calls: { url: string; method: string; body: Json | null }[] = [];
  const currents = [...routes.current];
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? 'GET';
    calls.push({ url, method, body: init?.body ? JSON.parse(init.body as string) : null });
    if (url === '/api/billing/subscriptions/current') {
      return new Response(JSON.stringify(currents.length > 1 ? currents.shift() : currents[0]));
    }
    if (url === '/api/billing/subscriptions') {
      return new Response(JSON.stringify(routes.subscriptions ?? {}));
    }
    if (url === '/api/billing/payment-methods') {
      return new Response(JSON.stringify(routes.paymentMethods ?? {}));
    }
    return new Response('{}', { status: 404 });
  }));
  return calls;
}

const active = { state: 'PAYMENT_ACTIVE', paymentCustomerKey: 'test-customer', operationState: 'SUCCEEDED' };

describe('활성 구독의 카드 변경 복귀', () => {
  it('결제수단 변경 경로로 인증값만 보내고 성공이면 결제 화면으로 돌아간다', async () => {
    const calls = stubBackend({
      current: [active, { ...active, operationKind: 'METHOD_REGISTER', operationState: 'SUCCEEDED' }],
      paymentMethods: { state: 'PAYMENT_ACTIVE', hasPaymentMethod: true, declineReason: null },
    });
    render(<TossBillingReturn />);
    await waitFor(() => expect(replace).toHaveBeenCalledWith('/settings/billing'));

    const post = calls.filter((call) => call.method === 'POST');
    expect(post).toHaveLength(1);
    expect(post[0].url).toBe('/api/billing/payment-methods');
    expect(post[0].body).toEqual({ paymentMethodToken: 'test-auth' });
    expect(calls.some((call) => call.url === '/api/billing/subscriptions')).toBe(false);
  });

  it('새 카드가 거절되면 거절이라고 말하고 이동하지 않는다', async () => {
    stubBackend({
      current: [active, { ...active, operationKind: 'METHOD_REGISTER', operationState: 'DECLINED' }],
      paymentMethods: { state: 'PAYMENT_ACTIVE', hasPaymentMethod: true, declineReason: 'REJECT_CARD_COMPANY' },
    });
    render(<TossBillingReturn />);
    await waitFor(() => expect(screen.getByText(/카드사가 새 카드를 거절했습니다/)).toBeTruthy());
    expect(screen.getByText(/기존 카드는 그대로 사용됩니다/)).toBeTruthy();
    expect(replace).not.toHaveBeenCalled();
  });

  it('결과를 확인하지 못했으면 성공으로 말하지 않고 상태 확인을 안내한다', async () => {
    stubBackend({
      current: [active, { ...active, operationKind: 'METHOD_REGISTER', operationState: 'UNKNOWN' }],
      paymentMethods: { state: 'PAYMENT_ACTIVE', hasPaymentMethod: true, declineReason: null },
    });
    render(<TossBillingReturn />);
    await waitFor(() => expect(screen.getByText(/카드 변경 결과를 확인하지 못했습니다/)).toBeTruthy());
    expect(replace).not.toHaveBeenCalled();
  });

  it('요청 자체가 실패하면 중복 요청을 하지 말고 상태를 확인하라고 안내한다', async () => {
    vi.stubGlobal('fetch', vi.fn(async (url: string) => {
      if (url === '/api/billing/subscriptions/current') return new Response(JSON.stringify(active));
      throw new Error('response lost');
    }));
    render(<TossBillingReturn />);
    await waitFor(() => expect(screen.getByText(/등록 요청 결과를 확인하지 못했습니다/)).toBeTruthy());
    expect(replace).not.toHaveBeenCalled();
  });

  it('활성이 아니면 지금처럼 구독 등록 경로로 보낸다', async () => {
    const calls = stubBackend({
      current: [{ state: 'PAYMENT_PENDING', paymentCustomerKey: 'test-customer', operationState: 'IDLE' }],
      subscriptions: { state: 'PAYMENT_ACTIVE', operationState: 'SUCCEEDED', declineReason: null },
    });
    render(<TossBillingReturn />);
    await waitFor(() => expect(replace).toHaveBeenCalledWith('/settings/billing'));
    const post = calls.filter((call) => call.method === 'POST');
    expect(post).toHaveLength(1);
    expect(post[0].url).toBe('/api/billing/subscriptions');
    expect(post[0].body).toEqual({ paymentMethodToken: 'test-auth', planRef: 'plan_standard' });
  });
});
