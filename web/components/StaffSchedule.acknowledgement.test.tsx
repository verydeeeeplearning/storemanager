import { configure, fireEvent, getConfig, render, screen, within } from '@testing-library/react';
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from 'vitest';

import { StaffSchedule } from '@/components/StaffSchedule';

const store = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const confirmation = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const cycle = 'cccccccc-cccc-4ccc-8ccc-cccccccccccc';
const receiptId = 'dddddddd-dddd-4ddd-8ddd-dddddddddddd';
const hash = 'a'.repeat(64);
function target(overrides: Record<string, unknown> = {}) {
  return { confirmation_id: confirmation, cycle_id: cycle, store_id: store, week_start: '2026-10-05',
    draft_version: 6, content_sha256: hash,
    own_shifts: [{ assignment_id: 'own', start_at: '2026-10-09T00:00:00Z', end_at: '2026-10-09T04:00:00Z', break_minutes: 0, role: null }],
    acknowledgement: null, ...overrides };
}
function receipt(overrides: Record<string, unknown> = {}) {
  return { receipt_id: receiptId, confirmation_id: confirmation, cycle_id: cycle, store_id: store,
    draft_version: 6, content_sha256: hash, acknowledged_at: '2026-10-05T22:00:00Z', ...overrides };
}
const json = (value: unknown, status = 200) => new Response(JSON.stringify(value), { status, headers: { 'content-type': 'application/json' } });
function stub(options: { page?: () => Response; post?: (call: number, body: string) => Promise<Response> } = {}) {
  let posts = 0;
  const bodies: string[] = [];
  const fn = vi.fn(async (url: RequestInfo | URL, init?: RequestInit) => {
    const path = String(url);
    if (path === '/api/stores') return json({ items: [{ id: store, name: '본인 매장' }], default_store_id: store });
    if (init?.method === 'POST') { posts += 1; bodies.push(String(init.body)); return options.post ? options.post(posts, String(init.body)) : json(receipt()); }
    if (path.includes('/confirmations/me?')) return options.page ? options.page() : json({ items: [target()] });
    return json({ data: { cycle_state: 'published', shifts: [], vacancies: [], availability: [] } });
  });
  vi.stubGlobal('fetch', fn);
  return { fn, bodies, posts: () => posts };
}
afterEach(() => vi.unstubAllGlobals());
// 화면은 /api/stores, /api/schedules/me, /api/schedules/confirmations/me 를 차례로 읽은 뒤에야 확인 버튼을 그린다.
// 기본 대기(1000ms)는 CPU 가 바쁜 기계에서 첫 시험이 이 세 번의 읽기와 첫 렌더를 끝내기에 모자랐다(측정 442~1854ms).
// 기대값은 그대로 두고 '데이터가 온 뒤 버튼이 보인다'를 기다리는 상한만 늘린다. 시험 자체 상한은 그보다 길게 둔다.
const SLOW_MACHINE_WAIT_MS = 8_000;
const SLOW_MACHINE_TEST_MS = 20_000;
const defaultWait = getConfig().asyncUtilTimeout;
beforeAll(() => configure({ asyncUtilTimeout: SLOW_MACHINE_WAIT_MS }));
afterAll(() => configure({ asyncUtilTimeout: defaultWait }));
const area = () => screen.getByRole('region', { name: '확정 근무표 내용 확인' });

describe('U08 explicit own published schedule acknowledgement', { timeout: SLOW_MACHINE_TEST_MS }, () => {
  it('reads exact participant times and never writes ACK by GET or visibility', async () => {
    const state = stub(); render(<StaffSchedule />);
    await screen.findByRole('button', { name: '이 근무표 내용 확인' });
    expect(within(area()).getByText(/확정 버전 6/)).toBeTruthy();
    expect(within(area()).getByText(/09:00 – 13:00/)).toBeTruthy();
    expect(state.posts()).toBe(0);
    expect(screen.queryByText('이 버전의 근무 내용을 확인했습니다.')).toBeNull();
  });
  it('writes only after explicit click and accepts the exact bound immutable receipt', async () => {
    const state = stub(); render(<StaffSchedule />);
    fireEvent.click(await screen.findByRole('button', { name: '이 근무표 내용 확인' }));
    await screen.findByText('이 버전의 근무 내용을 확인했습니다.');
    expect(state.posts()).toBe(1);
    expect(JSON.parse(state.bodies[0])).toMatchObject({ expected_draft_version: 6, expected_content_sha256: hash });
    expect(Object.keys(JSON.parse(state.bodies[0])).sort()).toEqual(['expected_content_sha256', 'expected_draft_version', 'idempotency_key']);
  });
  it('keeps the same exact command after response loss and does not automatically resubmit', async () => {
    const state = stub({ post: async (call) => { if (call === 1) throw new Error('synthetic response loss'); return json(receipt()); } });
    render(<StaffSchedule />);
    fireEvent.click(await screen.findByRole('button', { name: '이 근무표 내용 확인' }));
    await screen.findByText(/확인 결과를 받지 못했습니다/);
    expect(state.posts()).toBe(1);
    fireEvent.click(screen.getByRole('button', { name: '이 근무표 내용 확인' }));
    await screen.findByText('이 버전의 근무 내용을 확인했습니다.');
    expect(state.bodies[1]).toBe(state.bodies[0]);
  });
  it('requires refreshed content and another explicit action after version conflict', async () => {
    let newer = false;
    const newId = 'eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee';
    const state = stub({ page: () => json({ items: [newer ? target({ confirmation_id: newId, draft_version: 7 }) : target()] }),
      post: async (call) => call === 1 ? json({ detail: 'schedule_acknowledgement_conflict' }, 409) : json(receipt({ confirmation_id: newId, draft_version: 7 })) });
    render(<StaffSchedule />);
    fireEvent.click(await screen.findByRole('button', { name: '이 근무표 내용 확인' }));
    await screen.findByText(/근무표나 확인 권한이 바뀌었습니다/);
    expect((screen.getByRole('button', { name: '이 근무표 내용 확인' }) as HTMLButtonElement).disabled).toBe(true);
    newer = true;
    fireEvent.click(screen.getByRole('button', { name: '현재 확인 상태 다시 불러오기' }));
    await screen.findByText(/확정 버전 7/);
    expect(state.posts()).toBe(1);
    fireEvent.click(screen.getByRole('button', { name: '이 근무표 내용 확인' }));
    await screen.findByText('이 버전의 근무 내용을 확인했습니다.');
    expect(JSON.parse(state.bodies[1]).expected_draft_version).toBe(7);
    expect(JSON.parse(state.bodies[1]).idempotency_key).not.toBe(JSON.parse(state.bodies[0]).idempotency_key);
  });
  it('does not claim success for an unbound server receipt', async () => {
    const state = stub({ post: async () => json(receipt({ content_sha256: 'b'.repeat(64) })) });
    render(<StaffSchedule />);
    fireEvent.click(await screen.findByRole('button', { name: '이 근무표 내용 확인' }));
    await screen.findByText(/확인 결과를 검증하지 못했습니다/);
    expect(screen.queryByText('이 버전의 근무 내용을 확인했습니다.')).toBeNull();
    expect(state.posts()).toBe(1);
  });
  it('does not show a confirmation action when the companion read is denied', async () => {
    const state = stub({ page: () => json({ detail: 'forbidden' }, 403) }); render(<StaffSchedule />);
    await screen.findByText('현재 계정으로 근무표 내용을 확인할 수 없습니다.');
    expect(screen.queryByRole('button', { name: '이 근무표 내용 확인' })).toBeNull();
    expect(state.posts()).toBe(0);
  });
  it('refuses cross-store targets instead of converting them into empty confirmed work', async () => {
    stub({ page: () => json({ items: [target({ store_id: 'ffffffff-ffff-4fff-8fff-ffffffffffff' })] }) }); render(<StaffSchedule />);
    await screen.findByText('근무표 확인 상태를 불러오지 못했습니다.');
    expect(screen.queryByRole('button', { name: '이 근무표 내용 확인' })).toBeNull();
  });
  it('restores an existing receipt on a fresh read without another POST', async () => {
    const state = stub({ page: () => json({ items: [target({ acknowledgement: receipt() })] }) }); render(<StaffSchedule />);
    await screen.findByText('이 버전의 근무 내용을 확인했습니다.');
    expect(screen.queryByRole('button', { name: '이 근무표 내용 확인' })).toBeNull();
    expect(state.posts()).toBe(0);
  });
});
