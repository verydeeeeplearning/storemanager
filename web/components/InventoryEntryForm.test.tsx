/**
 * 재고·발주 규칙 **입력 화면** (PLAN_54 C8 Phase 4 · x4 하네스).
 *
 * 🔴 지키는 사실 셋: **버전을 읽기에서 가져온다**(지어내면 두 번째 저장부터 전부 409),
 *    **품목을 바꾸면 단위와 버전이 함께 따라온다**(앞 품목 값이 남으면 환산 불가나
 *    409), 그리고 **재고가 없으면 규칙 폼을 열지 않는다**(없는 품목에 건 규칙은 어떤
 *    계산에도 쓰이지 않는데 저장에는 성공한다).
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { InventoryEntryForm } from './InventoryEntryForm';

vi.mock('next/navigation', () => ({ useRouter: () => ({ refresh: () => {} }) }));

afterEach(() => {
  vi.unstubAllGlobals();
});

const STORE = '22222222-2222-4222-8222-222222222222';

const INVENTORY = {
  items: [
    { sku: '원두-1kg', unit: 'kg', policyVersion: 0 },
    { sku: '우유-1L', unit: 'L', policyVersion: 4 },
  ],
};

type Call = { url: string; method: string; body: Record<string, unknown> };

function stubFetch(status = 201) {
  const calls: Call[] = [];
  vi.stubGlobal('fetch', async (url: string, init: RequestInit) => {
    calls.push({
      url,
      method: String(init.method),
      body: JSON.parse(String(init.body)) as Record<string, unknown>,
    });
    return {
      ok: status < 400,
      status,
      json: async () => (status < 400 ? { status: 'created', item: { sku: 'x' } } : {}),
    } as Response;
  });
  return calls;
}

describe('재고 적기', () => {
  function fill() {
    fireEvent.click(screen.getByRole('button', { name: '재고 적기' }));
    fireEvent.change(screen.getByLabelText('품목 1'), { target: { value: '원두-1kg' } });
    fireEvent.change(screen.getByLabelText('단위'), { target: { value: 'kg' } });
    fireEvent.change(screen.getByLabelText('지금 남은 수량'), { target: { value: '4' } });
    fireEvent.change(screen.getByLabelText('하루에 쓰는 양'), { target: { value: '0.5' } });
    fireEvent.change(screen.getByLabelText('단위당 원가 (원)'), { target: { value: '1,000' } });
  }

  it('🔴 손으로 넣었다는 사실을 그대로 기록한다', async () => {
    const calls = stubFetch();
    render(<InventoryEntryForm storeId={STORE} inventory={INVENTORY} />);
    fill();
    fireEvent.click(screen.getByRole('button', { name: '재고 기록하기' }));

    await waitFor(() => expect(calls).toHaveLength(1));
    expect(calls[0].url).toBe('/api/inventory/snapshots');
    expect(calls[0].method).toBe('POST');
    expect(calls[0].body.sourceMode).toBe('USER_INPUT');
    expect((calls[0].body.lines as Record<string, unknown>[])[0].unitCostKrw).toBe(1000);
  });

  it('🔒 덜 적은 채로는 보낼 수 없고, 무엇이 남았는지 말한다', () => {
    const calls = stubFetch();
    render(<InventoryEntryForm storeId={STORE} inventory={INVENTORY} />);
    fireEvent.click(screen.getByRole('button', { name: '재고 적기' }));
    expect(screen.getByRole('button', { name: '재고 기록하기' }).hasAttribute('disabled')).toBe(
      true,
    );
    // 회색 버튼만 두면 왜 못 누르는지 알 수 없다.
    expect(screen.getByText(/1번째 줄/)).toBeTruthy();
    expect(calls).toHaveLength(0);
  });

  it('🔴 실패는 재고 말로 말한다 — "사고" 가 나오면 무슨 사고인지 찾으러 간다', async () => {
    stubFetch(503);
    render(<InventoryEntryForm storeId={STORE} inventory={INVENTORY} />);
    fill();
    fireEvent.click(screen.getByRole('button', { name: '재고 기록하기' }));

    await waitFor(() => expect(screen.getByRole('status')).toBeTruthy());
    expect(screen.getByRole('status').textContent).not.toContain('사고');
  });

  it('응답 유실 뒤 재시도는 같은 실사 시각·이동 기준·요청 키를 사용한다', async () => {
    const bodies: unknown[] = [];
    vi.stubGlobal('fetch', async (_url: string, init: RequestInit) => {
      bodies.push(JSON.parse(String(init.body)));
      if (bodies.length === 1) throw new Error('response lost');
      return { ok: true, status: 201, json: async () => ({ item: { snapshot_id: 'count' } }) } as Response;
    });
    render(<InventoryEntryForm storeId={STORE} inventory={{ ...INVENTORY, ledgerRevision: 3 }} />);
    fill();
    fireEvent.change(screen.getByLabelText('지금 남은 수량'), { target: { value: '0.999999999' } });
    fireEvent.click(screen.getByRole('button', { name: '재고 기록하기' }));
    await waitFor(() => expect(screen.getByRole('button', { name: '재고 기록하기' }).hasAttribute('disabled')).toBe(false));
    fireEvent.click(screen.getByRole('button', { name: '재고 기록하기' }));
    await waitFor(() => expect(bodies).toHaveLength(2));
    expect(bodies[1]).toEqual(bodies[0]);
    expect(bodies[0]).toMatchObject({ snapshotBasis: 'physical_count', expectedLedgerRevision: 3,
      lines: [{ quantity: '0.999999999' }] });
  });
});

describe('발주 규칙 정하기', () => {
  it('🔴 고른 품목의 버전을 그대로 보낸다 — 지어내면 두 번째 저장부터 전부 409 다', async () => {
    const calls = stubFetch();
    render(<InventoryEntryForm storeId={STORE} inventory={INVENTORY} />);
    fireEvent.click(screen.getByRole('button', { name: '발주 규칙 정하기' }));
    fireEvent.change(screen.getByLabelText('어디서 받나요'), { target: { value: '동네 유통' } });
    fireEvent.click(screen.getByRole('button', { name: '발주 규칙 저장' }));

    await waitFor(() => expect(calls).toHaveLength(1));
    expect(calls[0].method).toBe('PUT');
    expect(calls[0].url).toBe(`/api/inventory/policies/${encodeURIComponent('원두-1kg')}`);
    expect(calls[0].body.expectedVersion).toBe(0);
  });

  it('🔴 품목을 바꾸면 단위와 버전이 함께 따라온다', async () => {
    const calls = stubFetch();
    render(<InventoryEntryForm storeId={STORE} inventory={INVENTORY} />);
    fireEvent.click(screen.getByRole('button', { name: '발주 규칙 정하기' }));
    fireEvent.change(screen.getByLabelText('어떤 품목'), { target: { value: '우유-1L' } });
    fireEvent.change(screen.getByLabelText('어디서 받나요'), { target: { value: '동네 유통' } });
    fireEvent.click(screen.getByRole('button', { name: '발주 규칙 저장' }));

    await waitFor(() => expect(calls).toHaveLength(1));
    // 🔒 앞 품목의 단위(kg)가 남으면 서버가 환산을 거부하고, 그 품목은 규칙이
    //    있는데도 판단 불가가 된다.
    expect(calls[0].body.unit).toBe('L');
    expect(calls[0].body.expectedVersion).toBe(4);
  });

  it('🔒 재고가 없으면 규칙 폼을 열지 않는다', () => {
    render(<InventoryEntryForm storeId={STORE} inventory={undefined} />);
    fireEvent.click(screen.getByRole('button', { name: '발주 규칙 정하기' }));
    expect(screen.queryByRole('button', { name: '발주 규칙 저장' })).toBeNull();
    expect(screen.getByText(/먼저 재고를 한 번 적어/)).toBeTruthy();
  });

  it('🔒 공급처가 없으면 보낼 수 없다', () => {
    const calls = stubFetch();
    render(<InventoryEntryForm storeId={STORE} inventory={INVENTORY} />);
    fireEvent.click(screen.getByRole('button', { name: '발주 규칙 정하기' }));
    expect(screen.getByRole('button', { name: '발주 규칙 저장' }).hasAttribute('disabled')).toBe(
      true,
    );
    expect(calls).toHaveLength(0);
  });
});

describe('입력이 필요하다는 사실', () => {
  it('🔒 POS 연동이 없다는 것을 숨기지 않는다 — 목록이 비어 있는 진짜 이유다', () => {
    render(<InventoryEntryForm storeId={STORE} inventory={undefined} />);
    expect(screen.getByText(/POS 에서 재고가 자동으로 넘어오지 않습니다/)).toBeTruthy();
  });
});
