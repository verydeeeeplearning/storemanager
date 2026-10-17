import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { ManagerResponsibilitiesSurface } from './ManagerResponsibilitiesSurface';

const STORE = { id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', name: '성수점' };
const ID = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const CASE = 'cccccccc-cccc-4ccc-8ccc-cccccccccccc';
const item = {
  responsibility_id: ID, store_id: STORE.id, feature_id: 'F06', state: 'active', phase: 'running', version: 2,
  stop_epoch: 0, starts_at: '2026-10-10T00:00:00Z', ends_at: '2026-10-12T00:00:00Z', recurrence_seconds: 3600,
  created_at: '2026-10-10T00:00:00Z', next_round_at: '2026-10-10T02:00:00Z', last_round_at: '2026-10-10T01:00:00Z',
  stopped_at: null, rounds: [], can_view_review: false, review: null,
};
const withRound = { ...item, rounds: [{ round_id: ID, ordinal: 1, slot_at: '2026-10-10T01:00:00Z',
  business_date: '2026-10-10', child_case_id: CASE, child_lifecycle: 'monitoring' }] };
const stopped = { ...withRound, state: 'stopped', phase: 'stopped', version: 3, stop_epoch: 1, next_round_at: null,
  stopped_at: '2026-10-10T03:00:00Z' };
const reply = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe('manager responsibilities surface', () => {
  it('lists the store responsibilities and has no resume control', async () => {
    const fetch = vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) => reply({ items: [item] }));
    vi.stubGlobal('fetch', fetch);
    render(<ManagerResponsibilitiesSurface store={STORE} />);
    await screen.findByText(/1시간마다 확인합니다/);
    expect(String(fetch.mock.calls[0][0])).toBe(`/api/manager/responsibilities?store_id=${STORE.id}`);
    expect(screen.queryByRole('button', { name: /다시 시작|재개/ })).toBeNull();
    expect(screen.getByText(/다시 시작할 수 없고, 새로 맡겨야 합니다/)).toBeTruthy();
  });

  it('shows the review when the detail carries it for the acceptor', async () => {
    const review = { work_summary: '매시간 원가를 확인합니다.', completion_conditions: ['fact:cost'] };
    let call = 0;
    vi.stubGlobal('fetch', vi.fn(async () => ++call === 1 ? reply({ items: [item] })
      : reply({ ...withRound, can_view_review: true, review })));
    render(<ManagerResponsibilitiesSurface store={STORE} />);
    fireEvent.click(await screen.findByRole('button', { name: '자세히 보기' }));
    await screen.findByText('매시간 원가를 확인합니다.');
    expect(screen.getByText('확인할 자료 · cost')).toBeTruthy();
    expect(screen.getByRole('link', { name: '업무 보기' }).getAttribute('href')).toBe(`/cases/${CASE}?from=work`);
  });

  it('does not say a round waits for the owner, even if an older review still names a confirmation', async () => {
    const review = { work_summary: '매시간 원가를 확인합니다.', completion_conditions: ['fact:cost', 'human_attestation'] };
    let call = 0;
    vi.stubGlobal('fetch', vi.fn(async () => ++call === 1 ? reply({ items: [item] })
      : reply({ ...withRound, can_view_review: true, review })));
    render(<ManagerResponsibilitiesSurface store={STORE} />);
    fireEvent.click(await screen.findByRole('button', { name: '자세히 보기' }));
    await screen.findByText('확인할 자료 · cost');
    expect(screen.queryByText(/점주 확인|human_attestation/)).toBeNull();
  });

  it('explains why the review is absent for another manager', async () => {
    let call = 0;
    vi.stubGlobal('fetch', vi.fn(async () => ++call === 1 ? reply({ items: [item] }) : reply(withRound)));
    render(<ManagerResponsibilitiesSurface store={STORE} />);
    fireEvent.click(await screen.findByRole('button', { name: '자세히 보기' }));
    await screen.findByText(/맡긴 분이 아니라서/);
    expect(screen.queryByText('매시간 원가를 확인합니다.')).toBeNull();
  });

  it('stops only after an explicit confirmation, with the observed version and one key', async () => {
    const fetch = vi.fn(async (input: RequestInfo | URL, _init?: RequestInit) =>
      String(input).endsWith('/stop') ? reply(stopped) : reply({ items: [item] }));
    vi.stubGlobal('fetch', fetch);
    render(<ManagerResponsibilitiesSurface store={STORE} />);
    fireEvent.click(await screen.findByRole('button', { name: '반복 중지하기' }));
    expect(fetch.mock.calls.filter(([url]) => String(url).endsWith('/stop'))).toHaveLength(0);
    fireEvent.click(screen.getByRole('button', { name: '반복 중지 확정' }));
    await screen.findByText(/반복 책임을 중지했습니다/);
    const [url, init] = fetch.mock.calls.find(([target]) => String(target).endsWith('/stop'))!;
    expect(String(url)).toBe(`/api/manager/responsibilities/${ID}/stop`);
    const body = JSON.parse(String(init?.body));
    expect(body).toMatchObject({ store_id: STORE.id, expected_version: 2, expected_stop_epoch: 0 });
    expect(body.idempotency_key).toMatch(/^responsibility-stop-/);
    expect(screen.queryByRole('button', { name: '반복 중지하기' })).toBeNull();
    expect(screen.getByText(/새로 맡겨 주세요/)).toBeTruthy();
  });

  it('reloads the latest state on a 409 instead of retrying the stale stop', async () => {
    let lists = 0;
    const fetch = vi.fn(async (input: RequestInfo | URL, _init?: RequestInit) => {
      if (String(input).endsWith('/stop')) return reply({ detail: 'responsibility_conflict' }, 409);
      lists += 1;
      return reply({ items: [lists === 1 ? item : { ...item, version: 3 }] });
    });
    vi.stubGlobal('fetch', fetch);
    render(<ManagerResponsibilitiesSurface store={STORE} />);
    fireEvent.click(await screen.findByRole('button', { name: '반복 중지하기' }));
    fireEvent.click(screen.getByRole('button', { name: '반복 중지 확정' }));
    await waitFor(() => expect(lists).toBe(2));
    expect(screen.queryByText(/반복 책임을 중지했습니다/)).toBeNull();
    expect(fetch.mock.calls.filter(([url]) => String(url).endsWith('/stop'))).toHaveLength(1);
  });

  it('makes no read without a selected store', () => {
    const fetch = vi.fn(); vi.stubGlobal('fetch', fetch);
    render(<ManagerResponsibilitiesSurface store={null} />);
    expect(fetch).not.toHaveBeenCalled();
    expect(screen.getByText('반복 책임을 볼 매장을 선택해 주세요.')).toBeTruthy();
  });
});
