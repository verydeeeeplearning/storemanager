import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { InventoryOrderDemandForm } from './InventoryOrderDemandForm';

vi.mock('next/navigation', () => ({ useRouter: () => ({ refresh: () => {} }) }));
afterEach(() => vi.unstubAllGlobals());

it('현재 매장의 수요를 골라 불변 발주 판과 연결하고 응답 유실 뒤 같은 본문을 쓴다', async () => {
  const storeId = '22222222-2222-4222-8222-222222222222';
  const demandId = '33333333-3333-4333-8333-333333333333';
  const proposalId = '44444444-4444-4444-8444-444444444444';
  const posts: { url: string; body: Record<string, unknown> }[] = [];
  const reads: string[] = [];
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    if (init?.method === 'POST') {
      posts.push({ url, body: JSON.parse(String(init.body)) });
      if (posts.length === 1) throw new Error('response lost');
      return new Response(JSON.stringify({ item: { demand_id: demandId } }), { status: 201 });
    }
    reads.push(url);
    return new Response(JSON.stringify({ items: [{ demand_id: demandId, sku: '원두', unit: 'kg',
      quantity: '7', effective_room_quantity: '7', needed_until: '2026-10-18T10:00:00Z' }] }));
  }));
  render(<InventoryOrderDemandForm storeId={storeId} proposalId={proposalId} order={{
    proposalVersion: 2, lines: [{ sku: '원두', unit: 'kg', quantity: 7, unitCostKrw: 1000 }],
    attested: false, exported: false, arrived: false,
  }} />);
  fireEvent.click(screen.getByRole('button', { name: '연결할 수요 불러오기' }));
  await screen.findByRole('option', { name: /원두 · 7 kg · 마감/ });
  expect(reads[0]).toContain(`storeId=${storeId}`);
  fireEvent.change(screen.getByLabelText('채울 수요'), { target: { value: demandId } });
  fireEvent.change(screen.getByLabelText('연결할 발주 품목'), { target: { value: '원두' } });
  fireEvent.change(screen.getByLabelText('공급받을 예정 시각'), { target: { value: '2026-10-17T10:00' } });
  fireEvent.click(screen.getByRole('button', { name: '발주 물량 연결하기' }));
  await screen.findByRole('alert');
  fireEvent.click(screen.getByRole('button', { name: '발주 물량 연결하기' }));
  await waitFor(() => expect(posts).toHaveLength(2));
  expect(posts[0]).toEqual(posts[1]);
  expect(posts[0].url).toBe(`/api/inventory/demands/${demandId}/order-lines`);
  expect(posts[0].body).toMatchObject({ proposalId, proposalVersion: 2, sku: '원두' });
  expect(posts[0].body).not.toHaveProperty('quantity');
});
