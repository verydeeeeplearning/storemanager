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
  expect(screen.getByText(/합성 은행 · deposit-1/, { selector: 'p' })).toBeTruthy();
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

it('hides an earlier report when the next read exceeds its limit and allows a retry', async () => {
  let reads = 0;
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    if (url.includes('settlement-settings')) return new Response(JSON.stringify({ store_id: SETTLEMENT_STORE, business_day_cutoff_hour: 0 }));
    reads += 1;
    return reads === 2
      ? new Response(JSON.stringify({ detail: { code: 'settlement_rejected', reason: 'read_limit_exceeded' } }), { status: 422 })
      : new Response(JSON.stringify(SETTLEMENT_FIXTURE));
  }));
  render(<SettlementWorkspace {...props} />);
  const compare = screen.getByRole('button', { name: '정산·입금 비교' });
  fireEvent.click(compare);
  await screen.findByText('일부 입금');
  await waitFor(() => expect((compare as HTMLButtonElement).disabled).toBe(false));
  fireEvent.click(compare);
  expect((await screen.findByRole('alert')).textContent).toContain('전체 내역을 확인하지 못했습니다');
  expect(screen.queryByText('일부 입금')).toBeNull();
  expect(screen.queryByText('선택한 기간의 정산서가 없습니다.')).toBeNull();
  expect((screen.getByLabelText('시작 영업일') as HTMLInputElement).value).toBe('2026-09-01');
  fireEvent.click(compare);
  await screen.findByText('일부 입금');
  expect(screen.queryByRole('alert')).toBeNull();
});

it('keeps correction controls hidden for a read-only identity', async () => {
  setup(); render(<SettlementWorkspace {...props} canWrite={false} />);
  fireEvent.click(screen.getByRole('button', { name: '정산·입금 비교' }));
  await screen.findByText('일부 입금');
  expect(screen.queryByText('기록 정정·철회')).toBeNull();
});

it('withdraws a statement with its current id and a reason, then reloads the ledger', async () => {
  const fetch = setup(); render(<SettlementWorkspace {...props} />);
  fireEvent.click(screen.getByRole('button', { name: '정산·입금 비교' }));
  await screen.findByText('일부 입금');
  fireEvent.click(screen.getAllByText('기록 정정·철회')[0]);
  const group = await screen.findByRole('group', { name: '합성 카드사 · statement-1 정정·철회' });
  fireEvent.change(group.querySelector('select')!, { target: { value: 'void' } });
  fireEvent.change(group.querySelector('input[name="reason"]')!, { target: { value: '다른 기간의 정산서' } });
  fireEvent.click(screen.getByRole('button', { name: '기록 철회' }));
  await screen.findByText('정정·철회를 기록했습니다. 원본은 이력에 보존합니다.');
  const post = fetch.mock.calls.find(([url]) => url.endsWith('settlement-corrections'));
  expect(JSON.parse(String(post?.[1]?.body))).toEqual({ store_id: SETTLEMENT_STORE,
    entry_id: SETTLEMENT_FIXTURE.lines[0].expectation_id, reason: '다른 기간의 정산서', replacement: null });
});

it('keeps a conflicting deposit correction and its reason for a safe retry', async () => {
  const fetch = setup();
  fetch.mockImplementation(async (url, init) => new Response(JSON.stringify(url.endsWith('settlement-corrections')
    ? { detail: 'conflict' } : url.includes('settlement-settings')
      ? { store_id: SETTLEMENT_STORE, business_day_cutoff_hour: 0 } : SETTLEMENT_FIXTURE),
    { status: init?.method === 'POST' ? 409 : 200 }));
  render(<SettlementWorkspace {...props} />);
  fireEvent.click(screen.getByRole('button', { name: '정산·입금 비교' }));
  await screen.findByText('일부 입금');
  fireEvent.click(screen.getByText('정산서와 입금 근거'));
  fireEvent.click(screen.getAllByText('기록 정정·철회')[1]);
  const group = await screen.findByRole('group', { name: '합성 은행 · deposit-1 정정·철회' });
  const reason = group.querySelector('input[name="reason"]') as HTMLInputElement;
  fireEvent.change(reason, { target: { value: '입금 증빙 확인' } });
  fireEvent.change(group.querySelector('input[name="amount"]')!, { target: { value: '9250' } });
  fireEvent.click(group.querySelector('button')!);
  await screen.findByRole('alert');
  expect(group.querySelector('[role="alert"]')?.textContent).toContain('같은 참조');
  expect(reason.value).toBe('입금 증빙 확인');
  expect((group.querySelector('input[name="amount"]') as HTMLInputElement).value).toBe('9250');
  const post = fetch.mock.calls.find(([url]) => url.endsWith('settlement-corrections'));
  expect(JSON.parse(String(post?.[1]?.body)).replacement).toMatchObject({ amount_minor: 9250,
    source_ref: 'deposit-1', deposited_at: SETTLEMENT_FIXTURE.lines[0].deposits[0].deposited_at,
    settles_label: '합성 카드사', settles_ref: 'statement-1' });
});

it('keeps expanded evidence mounted during a successful correction reload', async () => {
  let reads = 0;
  let finishReload: ((response: Response) => void) | undefined;
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    if (url.includes('settlement-settings')) return new Response(JSON.stringify({ store_id: SETTLEMENT_STORE, business_day_cutoff_hour: 0 }));
    if (init?.method === 'POST') return new Response('{}', { status: 201 });
    if (++reads === 2) return new Promise<Response>((resolve) => { finishReload = resolve; });
    return new Response(JSON.stringify(SETTLEMENT_FIXTURE));
  }));
  render(<SettlementWorkspace {...props} />);
  fireEvent.click(screen.getByRole('button', { name: '정산·입금 비교' }));
  await screen.findByText('일부 입금');
  const summary = screen.getByText('정산서와 입금 근거');
  const evidence = summary.closest('details')!;
  fireEvent.click(summary);
  expect(evidence.open).toBe(true);
  fireEvent.click(screen.getAllByText('기록 정정·철회')[1]);
  const group = await screen.findByRole('group', { name: '합성 은행 · deposit-1 정정·철회' });
  fireEvent.change(group.querySelector('input[name="reason"]')!, { target: { value: '증빙 대조' } });
  fireEvent.click(group.querySelector('button')!);
  await waitFor(() => expect(finishReload).toBeTypeOf('function'));
  const duringReload = screen.queryByText('정산서와 입금 근거');
  finishReload!(new Response(JSON.stringify(SETTLEMENT_FIXTURE)));
  await screen.findByText('정정·철회를 기록했습니다. 원본은 이력에 보존합니다.');
  expect(duringReload).not.toBeNull();
  expect(screen.getByText('정산서와 입금 근거').closest('details')).toBe(evidence);
  expect(evidence.open).toBe(true);
});

it('shows a reload refusal after the saved correction form is removed', async () => {
  let reads = 0;
  const fetch = vi.fn(async (url: string, init?: RequestInit) => {
    if (url.includes('settlement-settings')) return new Response(JSON.stringify({ store_id: SETTLEMENT_STORE, business_day_cutoff_hour: 0 }));
    if (init?.method === 'POST') return new Response('{}', { status: 201 });
    return ++reads === 1 ? new Response(JSON.stringify(SETTLEMENT_FIXTURE))
      : new Response(JSON.stringify({ detail: { code: 'settlement_rejected', reason: 'read_limit_exceeded' } }), { status: 422 });
  });
  vi.stubGlobal('fetch', fetch);
  render(<SettlementWorkspace {...props} />);
  fireEvent.click(screen.getByRole('button', { name: '정산·입금 비교' }));
  await screen.findByText('일부 입금');
  fireEvent.click(screen.getAllByText('기록 정정·철회')[0]);
  const group = await screen.findByRole('group', { name: '합성 카드사 · statement-1 정정·철회' });
  fireEvent.change(group.querySelector('input[name="reason"]')!, { target: { value: '증빙 대조' } });
  fireEvent.click(group.querySelector('button')!);
  expect((await screen.findByRole('alert')).textContent).toContain('전체 내역을 확인하지 못했습니다');
  expect(screen.queryByText('일부 입금')).toBeNull();
  expect(group.isConnected).toBe(false);
  expect(fetch.mock.calls.filter(([, init]) => init?.method === 'POST')).toHaveLength(1);
});
