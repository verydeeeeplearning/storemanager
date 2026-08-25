/**
 * 발주안 쓰기 화면 (PLAN_54 C8 Phase 6 · x4 하네스).
 *
 * 🔴 지키는 사실 셋: **판이 없으면 문을 열지 않는다**(눌러 봐야 전부 422),
 *    **단위는 판의 것이 간다**(손으로 적게 두면 100% 422), **주문 기록 전에는 도착을
 *    열지 않는다**(순서가 뒤집히면 무엇을 받았는지 설명할 근거가 없다).
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { OrderProposalActions } from './OrderProposalActions';
import type { OrderProposalContext } from '@/lib/order-actions';

vi.mock('next/navigation', () => ({ useRouter: () => ({ refresh: () => {} }) }));

afterEach(() => {
  vi.unstubAllGlobals();
});

const PROPOSAL = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';

const ORDER: OrderProposalContext = {
  proposalVersion: 2,
  lines: [{ sku: '원두-1kg', unit: 'kg', quantity: 40, unitCostKrw: 1000 }],
  exported: false,
  attested: false,
  arrived: false,
};

type Call = { url: string; body: Record<string, unknown> };

function stubFetch(status = 201) {
  const calls: Call[] = [];
  vi.stubGlobal('fetch', async (url: string, init: RequestInit) => {
    calls.push({ url, body: JSON.parse(String(init.body)) as Record<string, unknown> });
    return {
      ok: status < 400,
      status,
      json: async () => (status < 400 ? { status: 'created', item: {} } : {}),
    } as Response;
  });
  return calls;
}

describe('문이 열리는 조건', () => {
  it('🔴 판이 없으면 조치를 열지 않고, 왜 못 하는지 말한다', () => {
    render(
      <OrderProposalActions
        proposalId={PROPOSAL}
        order={{ ...ORDER, proposalVersion: null, lines: [] }}
      />,
    );
    expect(screen.queryByRole('button', { name: '주문했다고 적기' })).toBeNull();
    expect(screen.getByText(/근거가 남는 발주안 판이 없어서/)).toBeTruthy();
  });

  it('🔒 주문했다고 적기 전에는 도착이 없고, 그 순서를 말한다', () => {
    render(<OrderProposalActions proposalId={PROPOSAL} order={ORDER} />);
    expect(screen.queryByRole('button', { name: '받았다고 적기' })).toBeNull();
    expect(screen.getByText(/주문했다고 적으신 뒤에/)).toBeTruthy();
  });

  it('🔒 공급사에 아무것도 안 간다는 사실을 조치 옆에 둔다', () => {
    render(<OrderProposalActions proposalId={PROPOSAL} order={ORDER} />);
    expect(screen.getByText(/공급사에는 아무것도 보내지 않습니다/)).toBeTruthy();
  });
});

describe('네 문이 실제로 나간다', () => {
  it('🔴 발주서 만들기', async () => {
    const calls = stubFetch();
    render(<OrderProposalActions proposalId={PROPOSAL} order={ORDER} />);
    fireEvent.click(screen.getByRole('button', { name: /표 파일/ }));

    await waitFor(() => expect(calls).toHaveLength(1));
    expect(calls[0].url).toBe(`/api/order-proposals/${PROPOSAL}/export`);
    expect(calls[0].body.format).toBe('csv');
    expect(calls[0].body.proposalVersion).toBe(2);
  });

  it('🔴 새 판 — 단위와 원가는 판의 것이 그대로 간다', async () => {
    const calls = stubFetch();
    render(<OrderProposalActions proposalId={PROPOSAL} order={ORDER} />);
    fireEvent.click(screen.getByRole('button', { name: '수량 고치기' }));
    // 🔒 라벨이 `원두-1kg (kg)` → `원두-1kg 수량` 으로 바뀌었다 (PLAN_55 C5).
    //    단위는 이제 표의 **자기 열**이라 라벨에 이어 붙일 이유가 없다. 계약(단위·원가가
    //    판의 것 그대로 나간다)은 그대로다 — 아래 단언이 그것을 진짜로 검사하는 자리다.
    fireEvent.change(screen.getByLabelText('원두-1kg 수량'), { target: { value: '50' } });
    fireEvent.click(screen.getByRole('button', { name: '새 판 만들기' }));

    await waitFor(() => expect(calls).toHaveLength(1));
    expect(calls[0].url).toBe(`/api/order-proposals/${PROPOSAL}/versions`);
    expect(calls[0].body.expectedVersion).toBe(2);
    expect((calls[0].body.itemLines as Record<string, unknown>[])[0]).toEqual({
      sku: '원두-1kg',
      unit: 'kg',
      quantity: 50,
      unitCostKrw: 1000,
    });
  });

  it('🔴 주문 기록 — 참조가 없으면 보낼 수 없다', async () => {
    const calls = stubFetch();
    render(<OrderProposalActions proposalId={PROPOSAL} order={ORDER} />);
    fireEvent.click(screen.getByRole('button', { name: '주문했다고 적기' }));
    expect(screen.getByRole('button', { name: '기록하기' }).hasAttribute('disabled')).toBe(true);

    fireEvent.change(screen.getByLabelText('어디에 어떻게 주문하셨나요'), {
      target: { value: '카톡 주문' },
    });
    fireEvent.change(screen.getByLabelText('언제 주문하셨나요'), {
      target: { value: '2026-08-23T14:00' },
    });
    fireEvent.click(screen.getByRole('button', { name: '기록하기' }));

    await waitFor(() => expect(calls).toHaveLength(1));
    expect(calls[0].url).toBe(`/api/order-proposals/${PROPOSAL}/manual-order-attestations`);
    expect(calls[0].body.reference).toBe('카톡 주문');
  });

  it('🔴 도착 기록 — 주문 기록이 있을 때만 열리고, 단위는 판의 것이 간다', async () => {
    const calls = stubFetch();
    render(
      <OrderProposalActions proposalId={PROPOSAL} order={{ ...ORDER, attested: true }} />,
    );
    fireEvent.click(screen.getByRole('button', { name: '받았다고 적기' }));
    fireEvent.change(screen.getByLabelText('언제 받으셨나요'), {
      target: { value: '2026-08-25T09:00' },
    });
    fireEvent.change(screen.getByLabelText('무엇을 보고 확인하셨나요'), {
      target: { value: '거래명세서' },
    });
    fireEvent.click(screen.getByRole('button', { name: '기록하기' }));

    await waitFor(() => expect(calls).toHaveLength(1));
    expect(calls[0].url).toBe(`/api/order-proposals/${PROPOSAL}/arrival-events`);
    expect((calls[0].body.receivedLines as Record<string, unknown>[])[0]).toEqual({
      sku: '원두-1kg',
      unit: 'kg',
      quantity: 40,
    });
  });
});

describe('실패를 발주 말로 말한다', () => {
  it('🔴 "사고" 가 나오면 무슨 사고인지 찾으러 간다', async () => {
    stubFetch(409);
    render(<OrderProposalActions proposalId={PROPOSAL} order={ORDER} />);
    fireEvent.click(screen.getByRole('button', { name: /표 파일/ }));

    await waitFor(() => expect(screen.getByRole('status')).toBeTruthy());
    const said = screen.getByRole('status').textContent ?? '';
    expect(said).not.toContain('사고');
    expect(said).toContain('발주안');
  });
});
