import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { hydrateRoot, type Root } from 'react-dom/client';
import { renderToString } from 'react-dom/server';
import { afterEach, expect, it, vi } from 'vitest';
import { StockReservationSection } from './StockReservationSection';

vi.mock('next/navigation', () => ({ useRouter: () => ({ refresh: () => {} }) }));
afterEach(() => vi.unstubAllGlobals());
const storeId = '22222222-2222-4222-8222-222222222222';
const inventory = { items: [{ sku: '원두', unit: 'kg', policyVersion: 1 }] };
const hold = { id: '33333333-3333-4333-8333-333333333333', sku: '원두', unit: 'kg',
  quantity: '1', reserved_quantity: '0.999999999999', consumed_quantity: '0.000000000001',
  released_quantity: '0', source_ref: '주문 1번', expires_at: '2099-01-01T00:00:00Z' };

it('화면 연결 전에 연 예약 상세도 연결 뒤 기존 예약을 읽는다', async () => {
  const fetcher = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ items: [hold] }) });
  vi.stubGlobal('fetch', fetcher);
  const container = document.createElement('div');
  document.body.append(container);
  container.innerHTML = renderToString(<StockReservationSection storeId={storeId} inventory={inventory} />);
  container.querySelector('details')!.open = true;
  await new Promise(resolve => setTimeout(resolve, 0));
  let root: Root | undefined;
  try {
    await act(async () => { root = hydrateRoot(container, <StockReservationSection storeId={storeId} inventory={inventory} />); });
    await waitFor(() => expect(fetcher).toHaveBeenCalled());
    expect(container.textContent).toContain('예약 중 0.999999999999 kg');
    expect(container.querySelector('input')!.matches(':disabled')).toBe(false);
  } finally {
    await act(async () => { root?.unmount(); });
    container.remove();
  }
});

it('응답을 잃은 예약은 같은 만료 시각과 요청 키로 다시 보낸다', async () => {
  const bodies: Record<string, unknown>[] = [];
  vi.stubGlobal('fetch', vi.fn(async (_url: string, init?: RequestInit) => {
    if (init?.method === 'POST') {
      bodies.push(JSON.parse(String(init.body)));
      if (bodies.length === 1) throw new Error('response lost');
      return new Response(JSON.stringify({ item: hold }), { status: 201 });
    }
    return new Response(JSON.stringify({ items: [hold] }));
  }));
  render(<StockReservationSection storeId={storeId} inventory={inventory} />);
  fireEvent.change(screen.getByLabelText('예약할 품목'), { target: { value: '원두' } });
  fireEvent.change(screen.getByLabelText('예약 수량 (kg)'), { target: { value: '0.000000001' } });
  fireEvent.change(screen.getByLabelText('예약할 주문·업무 근거'), { target: { value: '주문 1번' } });
  fireEvent.click(screen.getByRole('button', { name: '재고 예약하기' }));
  await screen.findByRole('alert');
  fireEvent.click(screen.getByRole('button', { name: '재고 예약하기' }));
  await waitFor(() => expect(bodies).toHaveLength(2));
  expect(bodies[0]).toEqual(bodies[1]);
  expect(bodies[0].quantity).toBe('0.000000001');
});

it('사용량을 추정하지 않고 남은 예약 소수 12자리를 그대로 해제한다', async () => {
  const bodies: Record<string, unknown>[] = [];
  vi.stubGlobal('fetch', vi.fn(async (_url: string, init?: RequestInit) => {
    if (init?.method === 'POST') {
      bodies.push(JSON.parse(String(init.body)));
      return new Response(JSON.stringify({ item: hold }), { status: 201 });
    }
    return new Response(JSON.stringify({ items: [hold] }));
  }));
  render(<StockReservationSection storeId={storeId} inventory={inventory} />);
  fireEvent.click(screen.getByRole('button', { name: '예약 기록 새로 불러오기' }));
  await screen.findByLabelText('예약 처리');
  expect(screen.getByLabelText('처리 수량')).toHaveProperty('value', '');
  expect(screen.getByRole('button', { name: '예약 처리 기록하기' })).toHaveProperty('disabled', true);
  fireEvent.change(screen.getByLabelText('예약 처리'), { target: { value: 'release' } });
  expect(screen.getByLabelText('처리 수량')).toHaveProperty('value', '0.999999999999');
  fireEvent.change(screen.getByLabelText('사용·해제 근거'), { target: { value: '주문 취소' } });
  fireEvent.click(screen.getByRole('button', { name: '예약 처리 기록하기' }));
  await waitFor(() => expect(bodies).toHaveLength(1));
  expect(bodies[0]).toMatchObject({ kind: 'release', quantity: '0.999999999999', unit: 'kg' });
});
