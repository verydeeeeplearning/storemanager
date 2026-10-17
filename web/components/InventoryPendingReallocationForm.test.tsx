import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import type { InventoryDemand } from '@/lib/inventory-demand';
import { InventoryPendingReallocationForm } from './InventoryPendingReallocationForm';

afterEach(() => vi.unstubAllGlobals());

it.each([['0', '3'], ['2', '1']])('이미 배분한 잔량 %skg 해제 뒤 %skg은 현재 할당 ID로 다시 옮긴다', async (released, remaining) => {
  const original: InventoryDemand = { demand_id: 'assigned-demand', sku: 'beans', unit: 'kg', quantity: '7',
    allowed_surplus: '0', needed_from: '2026-10-20T00:00:00Z', needed_until: '2026-10-21T00:00:00Z',
    received_quantity: '2', potential_pending_quantity: remaining, confirmed_pending_quantity: '0',
    unallocated_quantity: '2', unallocated_supply_quantity: '0', effective_room_quantity: '2', fulfilled: false,
    allocations: [{ allocation_id: 'assigned-share', quantity: '5', received: '2', released, state: 'potential',
      source_ref: 'inventory-pending:first', pending_quantity: remaining, order: { source_allocation_id: 'physical-root',
        proposal_id: 'proposal', proposal_version: 1, sku: 'beans', quantity: '7', unit: 'kg', supplier_id: 'supplier',
        proposal_quantity: '7', quantity_basis: 'manual_order', reallocatable_pending_quantity: remaining } }] };
  const target = { ...original, demand_id: 'later', needed_from: '2026-10-24T00:00:00Z', needed_until: '2026-10-25T00:00:00Z' };
  const requests: { url: string; body: Record<string, unknown> }[] = [];
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    requests.push({ url, body: JSON.parse(String(init?.body)) });
    return new Response(JSON.stringify({ item: { id: 'retargeted' } }), { status: 201 });
  }));
  render(<InventoryPendingReallocationForm demand={original} allocation={original.allocations[0]}
    demands={[target]} onApplied={async () => {}} />);
  fireEvent.change(screen.getByLabelText('배분받을 수요'), { target: { value: 'later' } });
  fireEvent.change(screen.getByLabelText('배분 근거'), { target: { value: '이미 배분한 주문의 추가 납기 지연' } });
  fireEvent.click(screen.getByRole('button', { name: '미입고 잔량 옮기기' }));
  await waitFor(() => expect(requests).toHaveLength(1));
  expect(requests[0].url).toBe('/api/inventory/allocations/assigned-share/reallocations');
  expect(requests[0].body.expectedPendingQuantity).toBe(remaining);
  expect(requests[0].body).not.toHaveProperty('receivedQuantity');
});

it.each([null, '0'])('다시 늦어진 잔량이 %s이면 이전 배분을 다시 옮기는 폼을 열지 않는다', (remaining) => {
  const original: InventoryDemand = { demand_id: 'assigned-demand', sku: 'beans', unit: 'kg', quantity: '7',
    allowed_surplus: '0', needed_from: '2026-10-20T00:00:00Z', needed_until: '2026-10-21T00:00:00Z',
    received_quantity: '0', potential_pending_quantity: '5', confirmed_pending_quantity: '0',
    unallocated_quantity: '2', unallocated_supply_quantity: '0', effective_room_quantity: '2', fulfilled: false,
    allocations: [{ allocation_id: 'assigned-share', quantity: '5', received: '0', released: '0',
      source_ref: 'inventory-pending:first', state: 'potential', pending_quantity: '5',
      order: { source_allocation_id: 'physical-root', proposal_id: 'proposal', proposal_version: 1,
        sku: 'beans', quantity: '7', unit: 'kg', supplier_id: 'supplier', proposal_quantity: '7',
        quantity_basis: 'manual_order', reallocatable_pending_quantity: remaining } }] };
  render(<InventoryPendingReallocationForm demand={original} allocation={original.allocations[0]}
    demands={[]} onApplied={async () => {}} />);
  expect(screen.queryByText('미입고 잔량을 다른 기간에 배분하기')).toBeNull();
});

it.each([['2', '5', '7', '0'], ['7', '0', '2', '0'], ['2', '4', '6', '1'], ['2', '0', '1', '5']])('입고 %skg·미입고 %skg·주문 잔량 %skg·기존 해제 %skg을 구별한다', async (received, occupiedPending, orderPending, released) => {
  const original = { demand_id: 'original', sku: 'beans', unit: 'kg', quantity: '7',
    allowed_surplus: '0', needed_from: '2026-10-17T00:00:00Z', needed_until: '2026-10-18T00:00:00Z',
    received_quantity: received, potential_pending_quantity: occupiedPending, confirmed_pending_quantity: '0',
    unallocated_quantity: occupiedPending, unallocated_supply_quantity: String(Number(orderPending) - Number(occupiedPending)), effective_room_quantity: '0', fulfilled: received === '7',
    allocations: [{ allocation_id: 'allocation', quantity: '7', received, released, state: 'potential',
      source_ref: 'original-order', pending_quantity: occupiedPending, order: { source_allocation_id: 'allocation',
        proposal_id: 'proposal', proposal_version: 1, sku: 'beans', quantity: '9', unit: 'kg', supplier_id: 'supplier',
        proposal_quantity: '7', quantity_basis: 'manual_order', reallocatable_pending_quantity: orderPending } }] } as InventoryDemand;
  const target = { ...original, demand_id: 'future', needed_from: '2026-10-20T00:00:00Z', needed_until: '2026-10-21T00:00:00Z' };
  const bodies: Record<string, unknown>[] = [];
  vi.stubGlobal('fetch', vi.fn(async (_url: string, init?: RequestInit) => {
    bodies.push(JSON.parse(String(init?.body)));
    return new Response(JSON.stringify({ item: { id: 'moved' } }), { status: 201 });
  }));
  render(<InventoryPendingReallocationForm demand={original} allocation={original.allocations[0]}
    demands={[target]} onApplied={async () => {}} />);
  expect(screen.queryByText(new RegExp(`잔량 전체 ${orderPending} kg`))).not.toBeNull();
  fireEvent.change(screen.getByLabelText('배분받을 수요'), { target: { value: 'future' } });
  fireEvent.change(screen.getByLabelText('배분 근거'), { target: { value: '추가 주문 포함' } });
  fireEvent.change(screen.getByLabelText('이번 배분량'), { target: { value: '1' } });
  fireEvent.click(screen.getByRole('button', { name: '미입고 잔량 옮기기' }));
  await waitFor(() => expect(bodies).toHaveLength(1));
  expect(bodies[0].expectedPendingQuantity).toBe(orderPending);
  expect(bodies[0].transferQuantity).toBe('1');
});

it.each([['2', true], ['3', false]])('주문 정정 해제 2kg과 현재 해제 %skg을 대조한다', (released, allowed) => {
  const original: InventoryDemand = { demand_id: 'original', sku: 'beans', unit: 'kg', quantity: '7',
    allowed_surplus: '0', needed_from: '2026-10-17T00:00:00Z', needed_until: '2026-10-18T00:00:00Z',
    received_quantity: '2', potential_pending_quantity: '2', confirmed_pending_quantity: '1',
    unallocated_quantity: '2', unallocated_supply_quantity: '0', effective_room_quantity: '2', fulfilled: false,
    allocations: [{ allocation_id: 'allocation', quantity: '7', received: '2', released, state: 'confirmed',
      source_ref: 'original-order', pending_quantity: '3', order: { source_allocation_id: 'allocation',
        proposal_id: 'proposal', proposal_version: 1, sku: 'beans', quantity: '5', unit: 'kg', supplier_id: 'supplier',
        proposal_quantity: '7', quantity_basis: 'manual_order', reconciled_released_quantity: '2' } }] };
  render(<InventoryPendingReallocationForm demand={original} allocation={original.allocations[0]}
    demands={[]} onApplied={async () => {}} />);
  expect(!!screen.queryByText('미입고 잔량을 다른 기간에 배분하기')).toBe(allowed);
  if (allowed) expect(screen.getByText(/실제 주문이 발주안보다 줄어든 수량 2 kg/)).toBeTruthy();
});

it('뒤 기간을 골라 전체 잔량을 옮기며 응답 유실 뒤 같은 내용과 키로 재시도한다', async () => {
  const original: InventoryDemand = { demand_id: 'original', sku: 'beans', unit: 'kg', quantity: '7',
    allowed_surplus: '0', needed_from: '2026-10-17T00:00:00Z', needed_until: '2026-10-18T00:00:00Z',
    received_quantity: '2', potential_pending_quantity: '4', confirmed_pending_quantity: '1',
    unallocated_quantity: '0', unallocated_supply_quantity: '0', effective_room_quantity: '0', fulfilled: false,
    allocations: [{ allocation_id: 'allocation', quantity: '7', received: '2', released: '0', state: 'confirmed',
      source_ref: 'original-order', pending_quantity: '5', order: { source_allocation_id: 'allocation',
        proposal_id: 'proposal', proposal_version: 1, sku: 'beans', quantity: '7', unit: 'kg', supplier_id: 'supplier',
        proposal_quantity: '7', quantity_basis: 'manual_order' } }] };
  const target = { ...original, demand_id: 'future', needed_from: '2026-10-20T00:00:00Z', needed_until: '2026-10-21T00:00:00Z' };
  const bodies: Record<string, unknown>[] = [];
  const onApplied = vi.fn(async () => {});
  vi.stubGlobal('fetch', vi.fn(async (_url: string, init?: RequestInit) => {
    bodies.push(JSON.parse(String(init?.body)));
    if (bodies.length === 1) throw new Error('response lost');
    return new Response(JSON.stringify({ item: { id: 'moved' } }), { status: 201 });
  }));
  render(<InventoryPendingReallocationForm demand={original} allocation={original.allocations[0]}
    demands={[original, target, { ...target, demand_id: 'other-sku', sku: 'decaf' }]} onApplied={onApplied} />);
  expect(screen.getAllByRole('option')).toHaveLength(2);
  fireEvent.change(screen.getByLabelText('배분받을 수요'), { target: { value: 'future' } });
  fireEvent.change(screen.getByLabelText('배분 근거'), { target: { value: '납기 변경으로 다음 행사에 배분' } });
  fireEvent.click(screen.getByRole('button', { name: '미입고 잔량 옮기기' }));
  await screen.findByRole('alert');
  fireEvent.click(screen.getByRole('button', { name: '미입고 잔량 옮기기' }));
  await waitFor(() => expect(onApplied).toHaveBeenCalledOnce());
  expect(bodies).toHaveLength(2);
  expect(bodies[0]).toEqual(bodies[1]);
  expect(bodies[0]).toMatchObject({ targetDemandId: 'future', expectedPendingQuantity: '5', unit: 'kg' });
  expect(bodies[0]).not.toHaveProperty('receivedQuantity');
});
