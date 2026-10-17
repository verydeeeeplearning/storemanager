import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { InventoryReceivedStockForm } from './InventoryReceivedStockForm';
import type { InventoryDemand } from '@/lib/inventory-demand';

afterEach(() => vi.unstubAllGlobals());
const storeId = '22222222-2222-4222-8222-222222222222';
const receipt = { id: '44444444-4444-4444-8444-444444444444', sku: 'beans', unit: 'kg',
  assignable_quantity: '5', source_ref: '합성 납품서', arrived_at: '2026-10-16T10:00:00+09:00', source_precision_limited: false };
const demand: InventoryDemand = { demand_id: '33333333-3333-4333-8333-333333333333', sku: 'beans', unit: 'kg',
  quantity: '7', allowed_surplus: '0', received_quantity: '2', potential_pending_quantity: '0', confirmed_pending_quantity: '0',
  unallocated_quantity: '5', unallocated_supply_quantity: '5', effective_room_quantity: '0', fulfilled: false,
  needed_from: '2026-10-16T09:00:00+09:00', needed_until: '2026-10-16T18:00:00+09:00', allocations: [] };

it('전표 여유가 있어도 현재 재고 미확인이면 선택을 막고 사유를 보여준다', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ items: [{ ...receipt,
    assignable_quantity: '0', receipt_quantity_limit: '5', physical_available_quantity: null,
    physical_capacity_status: 'unverified' }] }))));
  render(<InventoryReceivedStockForm storeId={storeId} demand={demand} onApplied={async () => {}} />);
  fireEvent.click(screen.getByRole('button', { name: '여유 입고 새로 불러오기' }));
  const option = await screen.findByRole('option', { name: /현재 재고 미확인/ });
  expect(option).toHaveProperty('disabled', true);
  expect(screen.getByRole('button', { name: '기존 입고 배정하기' })).toHaveProperty('disabled', true);
});

it('서버가 마감 경과를 알린 수요에 새로 배정하지 않는다', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ items: [receipt] }))));
  render(<InventoryReceivedStockForm storeId={storeId} demand={{ ...demand, expired: true }} onApplied={async () => {}} />);
  fireEvent.click(screen.getByRole('button', { name: '여유 입고 새로 불러오기' }));
  await screen.findByRole('option', { name: /합성 납품서/ });
  fireEvent.change(screen.getByLabelText('기록된 입고 근거'), { target: { value: receipt.id } });
  fireEvent.change(screen.getByLabelText('배정할 입고 수량 (kg)'), { target: { value: '5' } });
  expect(screen.getByRole('button', { name: '기존 입고 배정하기' })).toHaveProperty('disabled', true);
});

it.each([null, 'state:inventory_reservations:55555555-5555-4555-8555-555555555555'])('저장된 예약 근거 %s가 있을 때만 예약 완료를 안내한다', async reservation => {
  vi.stubGlobal('fetch', vi.fn(async (_url: string, init?: RequestInit) => new Response(JSON.stringify(
    init?.method === 'POST' ? { item: { id: 'assignment', reservation_ref: reservation } } : { items: [receipt] },
  ), { status: init?.method === 'POST' ? 201 : 200 })));
  render(<InventoryReceivedStockForm storeId={storeId} demand={demand} onApplied={async () => {}} />);
  fireEvent.click(screen.getByRole('button', { name: '여유 입고 새로 불러오기' }));
  await screen.findByRole('option', { name: /합성 납품서/ });
  fireEvent.change(screen.getByLabelText('기록된 입고 근거'), { target: { value: receipt.id } });
  fireEvent.change(screen.getByLabelText('배정할 입고 수량 (kg)'), { target: { value: '5' } });
  fireEvent.click(screen.getByRole('button', { name: '기존 입고 배정하기' }));
  await waitFor(() => expect(screen.getAllByRole('status').some(node => node.textContent?.includes('배정했습니다'))).toBe(true));
  expect(!!screen.queryByText(/이 수요에 쓰도록 예약했습니다/)).toBe(!!reservation);
});

it('기존 입고의 수량을 추정하지 않고 초과량을 막으며 응답 유실 뒤 같은 키로 배정한다', async () => {
  const posts: Record<string, unknown>[] = [];
  vi.stubGlobal('fetch', vi.fn(async (_url: string, init?: RequestInit) => {
    if (init?.method === 'POST') {
      posts.push(JSON.parse(String(init.body)));
      if (posts.length === 1) throw new Error('response lost');
      return new Response(JSON.stringify({ item: { id: 'assignment' }, demand }), { status: 201 });
    }
    return new Response(JSON.stringify({ items: [receipt] }));
  }));
  render(<InventoryReceivedStockForm storeId={storeId} demand={demand} onApplied={async () => {}} />);
  fireEvent.click(screen.getByRole('button', { name: '여유 입고 새로 불러오기' }));
  await screen.findByRole('option', { name: /합성 납품서/ });
  fireEvent.change(screen.getByLabelText('기록된 입고 근거'), { target: { value: receipt.id } });
  expect(screen.getByLabelText('배정할 입고 수량 (kg)')).toHaveProperty('value', '');
  fireEvent.change(screen.getByLabelText('배정할 입고 수량 (kg)'), { target: { value: '5.000000001' } });
  expect(screen.getByRole('button', { name: '기존 입고 배정하기' })).toHaveProperty('disabled', true);
  fireEvent.change(screen.getByLabelText('배정할 입고 수량 (kg)'), { target: { value: '5' } });
  fireEvent.click(screen.getByRole('button', { name: '기존 입고 배정하기' }));
  await screen.findByRole('alert');
  fireEvent.click(screen.getByRole('button', { name: '기존 입고 배정하기' }));
  await waitFor(() => expect(posts).toHaveLength(2));
  expect(posts[0]).toEqual(posts[1]);
  expect(posts[0]).toMatchObject({ sourceReceiptId: receipt.id, quantity: '5', unit: 'kg' });
});
