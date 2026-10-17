import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { ManagerGoalProgressPanel } from './ManagerGoalProgressPanel';

const STORE = { id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', name: '성수점' };
const GOAL = 'cccccccc-cccc-4ccc-8ccc-cccccccccccc';
const C1 = 'bbbbbbb1-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const C2 = 'bbbbbbb2-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const AT = '2026-10-10T00:00:00Z';
function item(caseId: string, state: string, changes: Record<string, unknown> = {}) {
  return { case_id: caseId, state, updated_at: AT, kind: 'task', summary: '마감 점검을 확인합니다',
    result_recorded: false, owner_confirmed: false, rounds: null, ...changes };
}
const goal = { goal_id: GOAL, store_id: STORE.id, accepted_at: '2026-10-09T00:00:00Z', expires_at: '2026-10-20T00:00:00Z',
  item_count: 2, title: '마감 정리', own: true,
  counts: { done: 1, in_progress: 1, awaiting_decision: 0, stopped: 0, failed: 0 },
  items: [item(C1, 'done', { result_recorded: true }), item(C2, 'in_progress', { kind: 'responsibility', summary: '매일 확인합니다' })] };
const page = { goals: [goal], as_of: '2026-10-10T00:00:01Z' };
function json(body: unknown, status = 200) { return new Response(JSON.stringify(body), { status }); }
afterEach(() => { vi.unstubAllGlobals(); });

describe('goal progress panel', () => {
  it('requires a store before fetching and invents nothing', () => {
    const fetch = vi.fn(); vi.stubGlobal('fetch', fetch);
    render(<ManagerGoalProgressPanel store={null} />);
    expect(screen.getByText('목표 진척을 볼 매장을 선택해 주세요.')).toBeTruthy();
    expect(fetch).not.toHaveBeenCalled();
  });

  it('shows counts, the open list with a Case link, and no achievement claim', async () => {
    const fetch = vi.fn(async (_input: RequestInfo | URL) => json(page)); vi.stubGlobal('fetch', fetch);
    render(<ManagerGoalProgressPanel store={STORE} />);
    await screen.findByText('마감 정리');
    expect(screen.getByText('2개 중 1개 완료')).toBeTruthy();
    expect(screen.getByText('묶인 업무의 현재 상태예요. 목표를 이뤘는지는 판단하지 않아요.')).toBeTruthy();
    expect(screen.getByRole('link', { name: /매일 확인합니다/ }).getAttribute('href')).toBe(`/cases/${C2}`);
    expect(screen.getByText('회차 기록은 아직 연결되지 않았어요.')).toBeTruthy();
    expect(screen.queryByText(/달성|성공/)).toBeNull();
    expect(document.body.textContent).not.toContain(GOAL);
    expect(String(fetch.mock.calls[0]?.[0])).toContain(`store_id=${STORE.id}`);
  });

  it('shows the criteria, the stored verdict and the work the manager opened, never as a count of items', async () => {
    const outcome = {
      criteria_version: 2, statement: '품절을 줄이고 폐기는 늘리지 마', window_start: '2026-10-01',
      window_end: '2026-10-31',
      metrics: [{ key: 'stockout_days', label: '품절 일수', role: 'primary', direction: 'decrease_from_baseline',
        reference: '6', definition: '재고 원장에서 센 값' }],
      latest: { verdict: 'not_observed', criteria_version: 1, evaluated_at: AT, unobserved: ['stockout_days'],
        failed: [], current: false },
    };
    const D1 = 'ddddddd1-dddd-4ddd-8ddd-dddddddddddd';
    const withWork = { ...goal, outcome, plan_revision: 2, derived: [{ case_id: D1, feature_id: 'F05',
      summary: '원두 마진을 점검합니다', state: 'in_progress', updated_at: AT, plan_state: 'active', generation: 1 }] };
    vi.stubGlobal('fetch', vi.fn(async () => json({ ...page, goals: [withWork] })));
    render(<ManagerGoalProgressPanel store={STORE} />);
    await screen.findByText('품절을 줄이고 폐기는 늘리지 마');
    expect(screen.getByText('기준 2번째 판 · 2026-10-01부터 2026-10-31까지 지켜봐요')).toBeTruthy();
    expect(screen.getByText('아직 관측한 값이 없어서 판단할 수 없어요')).toBeTruthy();
    expect(screen.getByText('아직 관측한 값이 없는 지표: 품절 일수')).toBeTruthy();
    expect(screen.getByText('기준이 바뀌기 전(1번째 판)에 한 판정이에요.')).toBeTruthy();
    expect(screen.getByText(/매니저가 이 목표를 위해 연 업무 1개 · 계획 2번째 수정/)).toBeTruthy();
    expect(screen.getByRole('link', { name: '원두 마진을 점검합니다' }).getAttribute('href')).toBe(`/cases/${D1}`);
    // The progress sentence still counts only the accepted items.
    expect(screen.getByText('2개 중 1개 완료')).toBeTruthy();
    expect(document.body.textContent).not.toContain('stockout_days');
  });

  it('shows another manager\'s goal with its general metadata only', async () => {
    const other = { ...goal, own: false, title: null, item_count: 1,
      counts: { done: 0, in_progress: 1, awaiting_decision: 0, stopped: 0, failed: 0 },
      items: [item(C2, 'in_progress', { kind: null, summary: null, result_recorded: null, owner_confirmed: null })] };
    vi.stubGlobal('fetch', vi.fn(async () => json({ ...page, goals: [other] })));
    render(<ManagerGoalProgressPanel store={STORE} />);
    await screen.findByText('다른 관리자가 맡긴 목표');
    expect(screen.getByText('1개 중 0개 완료')).toBeTruthy();
    expect(screen.getByRole('link', { name: /업무 보기/ })).toBeTruthy();
  });

  it('says there is no goal yet when the page is empty', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => json({ goals: [], as_of: page.as_of })));
    render(<ManagerGoalProgressPanel store={STORE} />);
    await screen.findByText('아직 목표로 묶어 맡긴 일이 없어요.');
  });

  it('clears visible goals after a refusal and shows a fixed message for a malformed answer', async () => {
    let count = 0;
    vi.stubGlobal('fetch', vi.fn(async () => (++count === 1 ? json(page) : count === 2 ? json({}, 403) : json({ goals: [{ x: 1 }], as_of: page.as_of }))));
    render(<ManagerGoalProgressPanel store={STORE} />);
    await screen.findByText('마감 정리');
    fireEvent.click(screen.getByRole('button', { name: '목표 진척 다시 확인하기' }));
    await screen.findByRole('alert');
    expect(screen.queryByText('마감 정리')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: '목표 진척 다시 확인하기' }));
    await waitFor(() => expect(count).toBe(3));
    expect((await screen.findByRole('alert')).textContent).toContain('목표 진척을 불러오지 못했어요');
    expect(screen.queryByText('마감 정리')).toBeNull();
  });
});
