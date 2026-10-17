import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { hydrateRoot, type Root } from 'react-dom/client';
import { renderToString } from 'react-dom/server';
import { afterEach, expect, it, vi } from 'vitest';
import { InventoryDemandSection } from './InventoryDemandSection';

vi.mock('next/navigation', () => ({ useRouter: () => ({ refresh: () => {} }) }));
afterEach(() => vi.unstubAllGlobals());
const storeId = '22222222-2222-4222-8222-222222222222';
const item = { demand_id: '33333333-3333-4333-8333-333333333333', sku: '원두', unit: 'kg',
  quantity: '7', received_quantity: '2', confirmed_pending_quantity: '0', potential_pending_quantity: '5',
  unallocated_supply_quantity: '0', effective_room_quantity: '0', fulfilled: false,
  needed_from: '2026-10-17T00:00:00Z', needed_until: '2026-10-17T09:00:00Z',
  allocations: [{ allocation_id: '44444444-4444-4444-8444-444444444444', quantity: '7', received: '2', released: '0' }] };

it('하위 수요의 초기 배분과 두 재이동 이력의 방향을 현재 수요 기준으로 표시한다', async () => {
  const physical = '55555555-5555-4555-8555-555555555555';
  const target = '66666666-6666-4666-8666-666666666666';
  const history = (id: string, demandId: string, quantity: string) => ({ id,
    source_demand_id: physical, demand_id: demandId, quantity,
    expected_arrival: '2026-10-20T00:00:00Z', source_ref: `합성 배분 ${id}` });
  vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ items: [{ ...item,
    pending_reallocations: [history('initial', item.demand_id, '5'),
      history('move-one', target, '2'), history('move-two', target, '3')],
  }] }))));
  render(<InventoryDemandSection storeId={storeId} />);
  fireEvent.click(screen.getByRole('button', { name: '수요 기록 새로 불러오기' }));
  await screen.findByText(/합성 배분 initial/);
  expect(screen.getAllByText(/^이전 기간 수요에서 옮겨 온 미입고 잔량/)).toHaveLength(1);
  expect(screen.getAllByText(/^뒤 기간 수요로 옮긴 미입고 잔량/)).toHaveLength(2);
});

it('첫 조회는 최근 20건으로 좁히고 같은 품목의 이전 수요도 더 불러온다', async () => {
  const urls: URL[] = [];
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    urls.push(new URL(url, 'http://localhost'));
    return new Response(JSON.stringify({ items: [item], truncated: true }));
  }));
  render(<InventoryDemandSection storeId={storeId} />);
  fireEvent.click(screen.getByRole('button', { name: '수요 기록 새로 불러오기' }));
  await screen.findByText('입고 2 · 수락한 미입고 0 · 확인 전 미입고 5 kg');
  expect(urls[0].searchParams.get('limit')).toBe('20');
  fireEvent.change(screen.getByLabelText('기록을 찾을 품목'), { target: { value: ' 원두 ' } });
  fireEvent.click(screen.getByRole('button', { name: '이 품목의 수요 찾기' }));
  await waitFor(() => expect(urls).toHaveLength(2));
  expect(urls[1].searchParams.get('sku')).toBe('원두');
  expect(urls[1].searchParams.get('limit')).toBe('20');
  await waitFor(() => expect((screen.getByRole('button', { name: '최근 수요 더 보기' }) as HTMLButtonElement).disabled).toBe(false));
  fireEvent.click(screen.getByRole('button', { name: '최근 수요 더 보기' }));
  await waitFor(() => expect(urls).toHaveLength(3));
  expect(urls[2].searchParams.get('sku')).toBe('원두');
  expect(urls[2].searchParams.get('limit')).toBe('40');
});

it('먼저 시작한 조회가 늦게 끝나도 새 매장 조회를 덮어쓰지 않는다', async () => {
  let finishOld: (value: Response) => void = () => {};
  const old = new Promise<Response>(resolve => { finishOld = resolve; });
  const fetcher = vi.fn().mockReturnValueOnce(old).mockResolvedValue(new Response(JSON.stringify({
    items: [{ ...item, sku: '새 원두' }], truncated: false,
  })));
  vi.stubGlobal('fetch', fetcher);
  const { rerender } = render(<InventoryDemandSection storeId={storeId} />);
  fireEvent.click(screen.getByRole('button', { name: '수요 기록 새로 불러오기' }));
  rerender(<InventoryDemandSection storeId="55555555-5555-4555-8555-555555555555" />);
  // A refresh in the new store replaces the pending read from the old store.
  await waitFor(() => expect((screen.getByRole('button', { name: '수요 기록 새로 불러오기' }) as HTMLButtonElement).disabled).toBe(false));
  fireEvent.click(screen.getByRole('button', { name: '수요 기록 새로 불러오기' }));
  await screen.findByRole('region', { name: '새 원두 물량 수요' });
  await act(async () => { finishOld(new Response(JSON.stringify({ items: [item] }))); });
  expect(screen.queryByRole('region', { name: '원두 물량 수요' })).toBeNull();
  expect(screen.queryByRole('region', { name: '새 원두 물량 수요' })).not.toBeNull();
});

it('화면 연결 전에 상세를 열어도 연결 뒤 수요 조회를 이어간다', async () => {
  const fetcher = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ items: [item] }) });
  vi.stubGlobal('fetch', fetcher);
  const container = document.createElement('div');
  document.body.append(container);
  container.innerHTML = renderToString(<InventoryDemandSection storeId={storeId} />);
  container.querySelector('details')!.open = true;
  await new Promise(resolve => setTimeout(resolve, 0));
  let root: Root | undefined;
  try {
    await act(async () => { root = hydrateRoot(container, <InventoryDemandSection storeId={storeId} />); });
    await waitFor(() => expect(fetcher).toHaveBeenCalled());
    expect(container.textContent).toContain('입고 2 · 수락한 미입고 0 · 확인 전 미입고 5');
  } finally {
    await act(async () => { root?.unmount(); });
    container.remove();
  }
});

it('수락한 물량도 수요 마감 이후 도착하면 부족량과 구별해 보여준다', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, json: async () => ({ items: [{
    ...item, confirmed_pending_quantity: '5', potential_pending_quantity: '0',
    demand_timing: { confirmed_by_deadline_quantity: '0', potential_by_deadline_quantity: '0',
      after_deadline_quantity: '5', arrival_unknown_quantity: '0', overdue_quantity: '0',
      missing_received_quantity: '5', uncovered_by_confirmed_deadline_quantity: '5' },
  }] }) }));
  render(<InventoryDemandSection storeId={storeId} />);
  fireEvent.click(screen.getByText('필요한 물량·공급 확인', { exact: true }));
  expect(await screen.findByText('마감 후 예정 5 · 예정일 미확인 0 · 예정 시각 경과 0 kg')).toBeTruthy();
  expect(screen.getByText('실제 입고 부족 5 · 마감 전 수락 물량을 제외한 부족 5 kg')).toBeTruthy();
  expect(screen.getByText('예정 물량은 입고가 보장되지 않습니다. 늦거나 미확인인 물량도 기존 배정은 유지합니다.')).toBeTruthy();
});

it('옮긴 공급의 수락 사실은 원래 주문에 기록한다', async () => {
  const root = '55555555-5555-4555-8555-555555555555';
  const urls: string[] = [];
  const current = { ...item, allocations: [{ ...item.allocations[0], order: {
    source_allocation_id: root, proposal_id: 'order', proposal_version: 1, sku: '원두', unit: 'kg',
    quantity: '7', proposal_quantity: '7', quantity_basis: 'manual_order', supplier_id: '합성 공급처',
  } }] };
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    if (init?.method === 'POST') {
      urls.push(url);
      return new Response(JSON.stringify({ item: { id: 'source-fact' } }), { status: 201 });
    }
    return new Response(JSON.stringify({ items: [current] }));
  }));
  render(<InventoryDemandSection storeId={storeId} />);
  fireEvent.click(screen.getByRole('button', { name: '수요 기록 새로 불러오기' }));
  await screen.findByText(/공급자·납기 확인은 원래 주문 전체/);
  fireEvent.change(screen.getByLabelText('확인한 시각'), { target: { value: '2026-10-16T10:20' } });
  fireEvent.change(screen.getByLabelText('공급자 확인 근거'), { target: { value: '원래 주문 전체의 수락' } });
  fireEvent.click(screen.getByRole('button', { name: '공급자 확인 기록하기' }));
  await waitFor(() => expect(urls).toEqual([`/api/inventory/allocations/${root}/supplier-events`]));
});

it('처음 예상한 시각과 주문 예정일, 최근 미확인 사실을 구별한다', async () => {
  const current = { ...item, allocations: [{ ...item.allocations[0],
    available_at: '2026-10-17T00:00:00Z', order: {
      proposal_id: 'order', proposal_version: 1, sku: '원두', unit: 'kg', quantity: '7',
      proposal_quantity: '7', quantity_basis: 'manual_order', supplier_id: '합성 공급처',
      expected_arrival: '2026-10-27T00:00:00Z', expected_arrival_basis: 'manual_order',
      current_delivery_promise: { id: 'promise', allocation_id: item.allocations[0].allocation_id,
        expected_arrival: null, occurred_at: '2026-10-16T01:00:00Z', source_ref: '일정 미확인',
        provider_receipt: false, quantity_acceptance: false },
    },
  }] };
  vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ items: [current] }))));
  render(<InventoryDemandSection storeId={storeId} />);
  fireEvent.click(screen.getByRole('button', { name: '수요 기록 새로 불러오기' }));
  await screen.findByText(/연결 당시 예상 시각/);
  expect(screen.getByText(/주문 기록의 입고 예정일/).textContent).toContain('10월 27일');
  expect(screen.getByText(/연결 당시 예상 시각/).textContent).toContain('10월 17일');
  expect(screen.getByText(/가장 최근 납기 확인/).textContent).toContain('입고 예정일 미확인');
});

it('수요와 공급 수락을 입고 완료로 표시하지 않고 응답 유실 뒤 같은 확인을 재시도한다', async () => {
  const bodies: Record<string, unknown>[] = [];
  vi.stubGlobal('fetch', vi.fn(async (_url: string, init?: RequestInit) => {
    if (init?.method === 'POST') {
      bodies.push(JSON.parse(String(init.body)));
      if (bodies.length === 1) throw new Error('response lost');
      return new Response(JSON.stringify({ item: { id: 'event' }, demand: item }), { status: 201 });
    }
    return new Response(JSON.stringify({ items: [item] }));
  }));
  render(<InventoryDemandSection storeId={storeId} />);
  fireEvent.click(screen.getByRole('button', { name: '수요 기록 새로 불러오기' }));
  await screen.findByText('필요한 입고량을 아직 채우지 못했습니다.');
  expect(screen.getByText(/입고 2 · 수락한 미입고 0 · 확인 전 미입고 5/)).toBeTruthy();
  fireEvent.change(screen.getByLabelText('확인한 시각'), { target: { value: '2026-10-16T10:20' } });
  fireEvent.change(screen.getByLabelText('공급자 확인 근거'), { target: { value: '공급자 통화 기록' } });
  fireEvent.click(screen.getByRole('button', { name: '공급자 확인 기록하기' }));
  await screen.findByRole('alert');
  fireEvent.click(screen.getByRole('button', { name: '공급자 확인 기록하기' }));
  await waitFor(() => expect(bodies).toHaveLength(2));
  expect(bodies[0]).toEqual(bodies[1]);
  expect(bodies[0]).not.toHaveProperty('quantity');
  expect(bodies[0]).toMatchObject({ kind: 'accepted', sourceRef: '공급자 통화 기록' });
});

it('부분 수락의 누적 수량을 보내고 응답 유실 뒤 같은 사실만 재시도한다', async () => {
  const bodies: Record<string, unknown>[] = [];
  vi.stubGlobal('fetch', vi.fn(async (_url: string, init?: RequestInit) => {
    if (init?.method === 'POST') {
      bodies.push(JSON.parse(String(init.body)));
      if (bodies.length === 1) throw new Error('response lost');
      return new Response(JSON.stringify({ item: { id: 'partial-event' }, demand: item }), { status: 201 });
    }
    const current = bodies.length > 1 ? { ...item, confirmed_pending_quantity: '1', potential_pending_quantity: '4' } : item;
    return new Response(JSON.stringify({ items: [current] }));
  }));
  render(<InventoryDemandSection storeId={storeId} />);
  fireEvent.click(screen.getByRole('button', { name: '수요 기록 새로 불러오기' }));
  await screen.findByText('필요한 입고량을 아직 채우지 못했습니다.');
  fireEvent.change(screen.getByLabelText(/수락한 전체 수량/), { target: { value: '3' } });
  fireEvent.change(screen.getByLabelText('확인한 시각'), { target: { value: '2026-10-16T10:20' } });
  fireEvent.change(screen.getByLabelText('공급자 확인 근거'), { target: { value: '부분 수락 메시지' } });
  fireEvent.click(screen.getByRole('button', { name: '공급자 확인 기록하기' }));
  await screen.findByRole('alert');
  fireEvent.click(screen.getByRole('button', { name: '공급자 확인 기록하기' }));
  await waitFor(() => expect(bodies).toHaveLength(2));
  expect(bodies[0]).toEqual(bodies[1]);
  expect(bodies[0]).toMatchObject({ kind: 'accepted', quantity: '3', unit: 'kg' });
  await screen.findByText(/입고 2 · 수락한 미입고 1 · 확인 전 미입고 4/);
});
