import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { SETTLEMENT_FIXTURE, SETTLEMENT_STORE } from '@/test/settlement-fixture';
import { SettlementWorkspace } from './SettlementWorkspace';

afterEach(() => vi.unstubAllGlobals());
const props = { stores: [{ id: SETTLEMENT_STORE, name: '가게' }], selectedStoreId: SETTLEMENT_STORE, today: '2026-10-13', canWrite: true };

it('starts from the shared selected store instead of the first authorized store', async () => {
  const second = 'dddddddd-dddd-4ddd-8ddd-dddddddddddd';
  const fetch = vi.fn(async (url: string) => new Response(JSON.stringify({
    store_id: new URL(url, 'http://localhost').searchParams.get('store_id'), business_day_cutoff_hour: 0,
  })));
  vi.stubGlobal('fetch', fetch);
  render(<SettlementWorkspace {...props} selectedStoreId={second} stores={[...props.stores, { id: second, name: '선택한 매장' }]} />);
  expect((screen.getByLabelText('대상 매장') as HTMLSelectElement).value).toBe(second);
  await waitFor(() => expect(fetch.mock.calls[0][0]).toContain(second));
});

function setup() {
  const fetch = vi.fn(async (url: string, init?: RequestInit) => {
    if (init?.method === 'PATCH') return new Response(JSON.stringify({ detail: 'conflict' }), { status: 409 });
    return new Response(JSON.stringify(url.includes('settlement-settings')
      ? { store_id: SETTLEMENT_STORE, business_day_cutoff_hour: 0 } : SETTLEMENT_FIXTURE));
  });
  vi.stubGlobal('fetch', fetch); return fetch;
}
it('shows partial deposits, evidence and differences without claiming settlement completion', async () => {
  setup(); render(<SettlementWorkspace {...props} />);
  fireEvent.click(screen.getByRole('button', { name: '정산·입금 비교' }));
  await screen.findByText('일부 입금');
  expect(screen.getAllByText(/4,250/).length).toBeGreaterThan(0);
  expect(screen.getByText(/합성 은행 · deposit-1/)).toBeTruthy();
  expect(screen.queryByText('정산 완료')).toBeNull();
  fireEvent.change(screen.getByLabelText('시작 영업일'), { target: { value: '2026-09-02' } });
  expect(screen.queryByText('일부 입금')).toBeNull();
});
it('keeps a conflicting cutoff edit and explains the conflict', async () => {
  const fetch = setup(); render(<SettlementWorkspace {...props} />);
  await waitFor(() => expect((screen.getByLabelText('새 영업일 시작 시각') as HTMLSelectElement).disabled).toBe(false));
  fireEvent.change(screen.getByLabelText('새 영업일 시작 시각'), { target: { value: '5' } });
  fireEvent.click(screen.getByRole('button', { name: '마감 시각 저장' }));
  await screen.findByRole('alert');
  expect((screen.getByLabelText('새 영업일 시작 시각') as HTMLSelectElement).value).toBe('5');
  const patch = fetch.mock.calls.find(([, init]) => init?.method === 'PATCH');
  expect(JSON.parse(String(patch?.[1]?.body))).toEqual({ store_id: SETTLEMENT_STORE, business_day_cutoff_hour: 5, expected_cutoff_hour: 0 });
});
it('keeps unavailable data distinct from an empty ledger', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('{}', { status: 503 })));
  render(<SettlementWorkspace {...props} canWrite={false} />);
  await screen.findByRole('alert');
  expect(screen.queryByText('선택한 기간의 정산서가 없습니다.')).toBeNull();
  expect(screen.queryByRole('button', { name: '입금 기록' })).toBeNull();
});
