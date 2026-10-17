import { describe, expect, it } from 'vitest';
import { goalProgressQuery, parseGoalProgress } from './manager-goal-progress';

const STORE = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const GOAL = 'cccccccc-cccc-4ccc-8ccc-cccccccccccc';
const C1 = 'bbbbbbb1-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const C2 = 'bbbbbbb2-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const C3 = 'bbbbbbb3-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const AT = '2026-10-10T00:00:00Z';

function item(caseId: string, state: string, changes: Record<string, unknown> = {}) {
  return {
    case_id: caseId, state, updated_at: AT, kind: 'task', summary: '마감 점검을 확인합니다',
    result_recorded: false, owner_confirmed: false, rounds: null, ...changes,
  };
}
const ownGoal = {
  goal_id: GOAL, store_id: STORE, accepted_at: '2026-10-09T00:00:00Z', expires_at: '2026-10-20T00:00:00Z',
  item_count: 3, title: '마감 정리', own: true,
  counts: { done: 1, in_progress: 1, awaiting_decision: 1, stopped: 0, failed: 0 },
  items: [item(C1, 'done', { result_recorded: true, owner_confirmed: true }), item(C2, 'in_progress',
    { kind: 'responsibility', summary: '매일 확인합니다' }), item(C3, 'awaiting_decision')],
};
const otherGoal = {
  ...ownGoal, own: false, title: null, item_count: 1,
  counts: { done: 1, in_progress: 0, awaiting_decision: 0, stopped: 0, failed: 0 },
  items: [item(C1, 'done', { kind: null, summary: null, result_recorded: null, owner_confirmed: null })],
};
const page = { goals: [ownGoal], as_of: '2026-10-10T00:00:01Z' };
const D1 = 'ddddddd1-dddd-4ddd-8ddd-dddddddddddd';
const D2 = 'ddddddd2-dddd-4ddd-8ddd-dddddddddddd';
const D3 = 'ddddddd3-dddd-4ddd-8ddd-dddddddddddd';

function metricOf(key: string, role: string) {
  return {
    key, label: key === 'stockout_days' ? '품절 일수' : '폐기 비용', role,
    direction: role === 'primary' ? 'decrease_from_baseline' : 'not_increase_from_baseline',
    reference: role === 'primary' ? '6' : '120000.5', definition: '재고 원장에서 센 값',
  };
}
function verdict(changes: Record<string, unknown> = {}) {
  return {
    verdict: 'not_achieved', criteria_version: 2, evaluated_at: AT, unobserved: [], failed: ['waste_cost_krw'],
    current: true, ...changes,
  };
}
function outcomeOf(changes: Record<string, unknown> = {}) {
  return {
    criteria_version: 2, statement: '품절을 줄이고 폐기는 늘리지 마', window_start: '2026-10-01',
    window_end: '2026-10-31', metrics: [metricOf('stockout_days', 'primary'), metricOf('waste_cost_krw', 'guard')],
    latest: verdict(), ...changes,
  };
}
function derivedOf(caseId: string, changes: Record<string, unknown> = {}) {
  return {
    case_id: caseId, feature_id: 'F05', summary: '원두 마진을 점검합니다', state: 'in_progress', updated_at: AT,
    plan_state: 'active', generation: 1, ...changes,
  };
}
function withOutcome(changes: Record<string, unknown> = {}) {
  return {
    ...ownGoal,
    outcome: outcomeOf(changes),
    plan_revision: 3,
    derived: [
      derivedOf(D1),
      derivedOf(D2, { feature_id: 'F03', summary: '근무표를 확인합니다', plan_state: null, generation: null }),
      derivedOf(D3, { feature_id: 'F06', summary: '공고를 다시 봅니다', state: 'stopped', plan_state: 'cancelled', generation: 2 }),
    ],
  };
}

describe('goal progress query', () => {
  it('needs exactly one store and admits no injected authority', () => {
    expect(goalProgressQuery(new URLSearchParams(`store_id=${STORE}`))).toEqual({ store_id: STORE, limit: '20' });
    for (const q of ['', `store_id=${STORE}&tenant_id=${STORE}`, `store_id=${STORE}&store_id=${STORE}`,
      `store_id=${STORE}&limit=51`, 'store_id=nope']) {
      expect(goalProgressQuery(new URLSearchParams(q))).toBeNull();
    }
  });
});

describe('goal progress parser', () => {
  it('states counts as facts and never says the goal was achieved', () => {
    const view = parseGoalProgress(page, STORE);
    expect(view).not.toBeNull();
    const goal = view!.goals[0];
    expect(goal.heading).toBe('마감 정리');
    expect(goal.progressLabel).toBe('3개 중 1개 완료');
    expect(goal.openItems.map((i) => i.key)).toEqual([C2, C3]);
    expect(goal.closedItems.map((i) => i.key)).toEqual([C1]);
    // The only sentence about the goal itself is the fixed disclaimer, which denies a judgement.
    const text = JSON.stringify(view, (key, value) => (key === 'disclaimer' ? undefined : value));
    expect(text).not.toMatch(/달성|성공|이뤘/);
    expect(goal.disclaimer).toBe('묶인 업무의 현재 상태예요. 목표를 이뤘는지는 판단하지 않아요.');
  });

  it('labels kinds and states in Korean and never prints ids or english refs', () => {
    const goal = parseGoalProgress(page, STORE)!.goals[0];
    const recurring = goal.openItems[0];
    expect(recurring.kindLabel).toBe('반복 책임');
    expect(recurring.stateLabel).toBe('진행 중이에요');
    expect(goal.openItems[1].stateLabel).toBe('판단을 기다려요');
    expect(goal.openItems[1].kindLabel).toBe('업무');
    expect(recurring.href).toBe(`/cases/${C2}`);
    const shown = JSON.stringify(goal, (key, value) => (['key', 'href', 'state'].includes(key) ? undefined : value));
    expect(shown).not.toContain(GOAL);
    expect(shown).not.toMatch(/manager-goal|in_progress|awaiting_decision/);
  });

  it('says honestly that recurring rounds are not connected yet, and shows them when present', () => {
    const goal = parseGoalProgress(page, STORE)!.goals[0];
    expect(goal.openItems[0].roundsLabel).toBe('회차 기록은 아직 연결되지 않았어요.');
    expect(goal.openItems[1].roundsLabel).toBeNull();
    const withRounds = structuredClone(page);
    withRounds.goals[0].items[1].rounds = { recorded: 3, completed: 2 } as never;
    expect(parseGoalProgress(withRounds, STORE)!.goals[0].openItems[0].roundsLabel).toBe('회차 3번 기록 · 2번 완료');
    // 연결은 되었지만 회차가 아직 없으면 '0번 기록'으로 꾸미지 않고, 연결 안 됨과도 구별해 보인다.
    const none = structuredClone(withRounds);
    none.goals[0].items[1].rounds = { recorded: 0, completed: 0 } as never;
    expect(parseGoalProgress(none, STORE)!.goals[0].openItems[0].roundsLabel).toBe('아직 열린 회차가 없어요.');
  });

  it('shows result and owner confirmation only as recorded facts', () => {
    const done = parseGoalProgress(page, STORE)!.goals[0].closedItems[0];
    expect(done.resultLabel).toBe('결과 기록 있음');
    expect(done.confirmationLabel).toBe('점주님이 완료를 확인했어요.');
    const open = parseGoalProgress(page, STORE)!.goals[0].openItems[1];
    expect(open.resultLabel).toBe('결과 기록 아직 없음');
    expect(open.confirmationLabel).toBeNull();
  });

  it('shows another manager\'s goal with general metadata only', () => {
    const view = parseGoalProgress({ ...page, goals: [otherGoal] }, STORE)!;
    const goal = view.goals[0];
    expect(goal.heading).toBe('다른 관리자가 맡긴 목표');
    expect(goal.progressLabel).toBe('1개 중 1개 완료');
    expect(goal.closedItems[0].kindLabel).toBe('업무');
    expect(goal.closedItems[0].summary).toBeNull();
    expect(goal.closedItems[0].resultLabel).toBeNull();
  });

  it('shows the owner\'s criteria, the stored verdict and the work the manager opened, apart from the item counts', () => {
    const view = parseGoalProgress({ ...page, goals: [withOutcome()] }, STORE)!;
    const goal = view.goals[0];
    expect(goal.outcome!.statement).toBe('품절을 줄이고 폐기는 늘리지 마');
    expect(goal.outcome!.versionLabel).toBe('기준 2번째 판');
    expect(goal.outcome!.windowLabel).toBe('2026-10-01부터 2026-10-31까지 지켜봐요');
    expect(goal.outcome!.metrics.map((m) => [m.label, m.roleLabel, m.directionLabel, m.reference])).toEqual([
      ['품절 일수', '이루려는 것', '기준값보다 줄어야 해요', '6'],
      ['폐기 비용', '지켜야 할 것', '기준값보다 늘면 안 돼요', '120000.5'],
    ]);
    expect(goal.outcome!.verdict).toBe('not_achieved');
    expect(goal.outcome!.verdictLabel).toBe('관측한 값이 기준에 못 미쳤어요');
    expect(goal.outcome!.verdictDetail).toBe('기준에 못 미친 지표: 폐기 비용');
    expect(goal.outcome!.staleNote).toBeNull();
    expect(goal.planLabel).toBe('계획 3번째 수정');
    expect(goal.derived.map((d) => [d.summary, d.featureLabel, d.planLabel])).toEqual([
      ['원두 마진을 점검합니다', '마진 점검', '계획에 들어 있어요'],
      ['근무표를 확인합니다', '근무 일정', '계획 밖에서 직접 열었어요'],
      ['공고를 다시 봅니다', '지원사업', '계획에서 뺐어요'],
    ]);
    expect(goal.derived[0].href).toBe(`/cases/${D1}`);
    // The derived work does not change the item counts or the progress sentence.
    expect(goal.progressLabel).toBe('3개 중 1개 완료');
    expect(goal.openItems.length + goal.closedItems.length).toBe(3);
  });

  it('marks a verdict made against an older criteria version and says when there is none', () => {
    const old = withOutcome({ latest: verdict({ criteria_version: 1, current: false }) });
    const stale = parseGoalProgress({ ...page, goals: [old] }, STORE)!.goals[0].outcome!;
    expect(stale.staleNote).toBe('기준이 바뀌기 전(1번째 판)에 한 판정이에요.');
    const none = parseGoalProgress({ ...page, goals: [withOutcome({ latest: null })] }, STORE)!.goals[0].outcome!;
    expect(none.verdict).toBeNull();
    expect(none.verdictLabel).toBe('아직 판정한 적이 없어요.');
    expect(none.verdictAt).toBeNull();
  });

  it('keeps each stored verdict in plain words without computing anything', () => {
    const label = (changes: Record<string, unknown>) =>
      parseGoalProgress({ ...page, goals: [withOutcome({ latest: verdict(changes) })] }, STORE)!.goals[0].outcome!;
    expect(label({ verdict: 'achieved', failed: [] }).verdictLabel).toBe('관측한 값이 기준을 채웠어요');
    expect(label({ verdict: 'needs_owner_confirmation', failed: [] }).verdictLabel)
      .toBe('측정 방법이 바뀌어 점주님 확인이 필요해요');
    const unobserved = label({ verdict: 'not_observed', failed: [], unobserved: ['stockout_days'] });
    expect(unobserved.verdictLabel).toBe('아직 관측한 값이 없어서 판단할 수 없어요');
    expect(unobserved.verdictDetail).toBe('아직 관측한 값이 없는 지표: 품절 일수');
  });

  it('accepts a response that predates the new fields', () => {
    const goal = parseGoalProgress(page, STORE)!.goals[0];
    expect(goal.outcome).toBeNull();
    expect(goal.planLabel).toBeNull();
    expect(goal.derived).toEqual([]);
  });

  it('rejects an outcome, plan or derived work on another manager\'s goal and every malformed shape', () => {
    const bad = (changes: Record<string, unknown>) =>
      parseGoalProgress({ ...page, goals: [{ ...withOutcome(), ...changes }] }, STORE);
    expect(bad({})).not.toBeNull();
    for (const leak of [{ outcome: outcomeOf() }, { plan_revision: 1 }, { derived: [derivedOf(D1)] }]) {
      expect(parseGoalProgress({ ...page, goals: [{ ...otherGoal, ...leak }] }, STORE)).toBeNull();
    }
    expect(bad({ outcome: outcomeOf({ extra: 1 }) })).toBeNull();
    expect(bad({ outcome: outcomeOf({ criteria_version: 0 }) })).toBeNull();
    expect(bad({ outcome: outcomeOf({ statement: ' ' }) })).toBeNull();
    expect(bad({ outcome: outcomeOf({ window_start: '2026-10-31', window_end: '2026-10-01' }) })).toBeNull();
    expect(bad({ outcome: outcomeOf({ window_end: '2026-02-30' }) })).toBeNull();
    expect(bad({ outcome: outcomeOf({ metrics: [] }) })).toBeNull();
    expect(bad({ outcome: outcomeOf({ metrics: [metricOf('waste_cost_krw', 'guard')] }) })).toBeNull();
    expect(bad({ outcome: outcomeOf({ metrics: [metricOf('a', 'primary'), metricOf('a', 'guard')] }) })).toBeNull();
    expect(bad({ outcome: outcomeOf({ metrics: [{ ...metricOf('a', 'primary'), role: 'boss' }] }) })).toBeNull();
    expect(bad({ outcome: outcomeOf({ metrics: [{ ...metricOf('a', 'primary'), reference: 'many' }] }) })).toBeNull();
    expect(bad({ outcome: outcomeOf({ latest: verdict({ verdict: 'done' }) }) })).toBeNull();
    // A verdict must list the metrics that explain it, name only metrics of this goal, and not be from the future.
    expect(bad({ outcome: outcomeOf({ latest: verdict({ failed: [] }) }) })).toBeNull();
    expect(bad({ outcome: outcomeOf({ latest: verdict({ verdict: 'achieved', failed: ['waste_cost_krw'] }) }) })).toBeNull();
    expect(bad({ outcome: outcomeOf({ latest: verdict({ failed: ['ghost'] }) }) })).toBeNull();
    expect(bad({ outcome: outcomeOf({ latest: verdict({ criteria_version: 3, current: false }) }) })).toBeNull();
    // `current` cannot contradict the version numbers.
    expect(bad({ outcome: outcomeOf({ latest: verdict({ current: false }) }) })).toBeNull();
    expect(bad({ outcome: outcomeOf({ latest: verdict({ criteria_version: 1, current: true }) }) })).toBeNull();
    expect(bad({ plan_revision: -1 })).toBeNull();
    expect(bad({ plan_revision: 1.5 })).toBeNull();
    expect(bad({ derived: [derivedOf(D1, { plan_state: 'active', generation: null })] })).toBeNull();
    expect(bad({ derived: [derivedOf(D1, { plan_state: null, generation: 1 })] })).toBeNull();
    expect(bad({ derived: [derivedOf(D1, { plan_state: 'paused', generation: 1 })] })).toBeNull();
    expect(bad({ derived: [derivedOf(D1, { feature_id: 'F99' })] })).toBeNull();
    expect(bad({ derived: [derivedOf(D1, { state: 'achieved' })] })).toBeNull();
    expect(bad({ derived: [derivedOf(D1, { actor_id: C2 })] })).toBeNull();
    // A Case appears once under its goal: not twice as derived work, not also as an accepted item.
    expect(bad({ derived: [derivedOf(D1), derivedOf(D1)] })).toBeNull();
    expect(bad({ derived: [derivedOf(C1)] })).toBeNull();
    const many = Array.from({ length: 51 }, (_, i) => derivedOf(`ddddddd0-dddd-4ddd-8ddd-${i.toString().padStart(12, '0')}`));
    expect(bad({ derived: many.slice(0, 50) })).not.toBeNull();
    expect(bad({ derived: many })).toBeNull();
  });

  it('reports items that are not matched to a visible Case instead of hiding them', () => {
    const fewer = { ...ownGoal, item_count: 5 };
    expect(parseGoalProgress({ ...page, goals: [fewer] }, STORE)!.goals[0].unmatchedLabel)
      .toBe('아직 확인되지 않은 항목이 2개 있어요.');
    expect(parseGoalProgress(page, STORE)!.goals[0].unmatchedLabel).toBeNull();
  });

  it('rejects leaked fields, wrong stores, wrong counts and private data on another manager\'s goal', () => {
    const bad = (goal: Record<string, unknown>) => parseGoalProgress({ ...page, goals: [goal] }, STORE);
    expect(bad({ ...ownGoal, achieved: true })).toBeNull();
    expect(bad({ ...ownGoal, store_id: C1 })).toBeNull();
    expect(bad({ ...ownGoal, counts: { ...ownGoal.counts, done: 2 } })).toBeNull();
    expect(bad({ ...ownGoal, own: false })).toBeNull();
    expect(bad({ ...otherGoal, title: '비공개 제목' })).toBeNull();
    expect(bad({ ...otherGoal, items: [item(C1, 'done')] })).toBeNull();
    expect(bad({ ...ownGoal, items: [item(C1, 'done', { state: 'achieved' })] })).toBeNull();
    expect(bad({ ...ownGoal, items: [item(C1, 'done', { actor_id: C2 })] })).toBeNull();
    expect(bad({ ...ownGoal, items: [item(C1, 'done', { case_id: 'nope' })] })).toBeNull();
    expect(bad({ ...ownGoal, items: [item(C1, 'done'), item(C1, 'done')], item_count: 2,
      counts: { ...ownGoal.counts, done: 2, in_progress: 0, awaiting_decision: 0 } })).toBeNull();
    expect(bad({ ...ownGoal, items: [item(C1, 'done', { kind: 'task', rounds: { recorded: 1, completed: 1 } })] })).toBeNull();
    expect(parseGoalProgress({ ...page, as_of: 'tomorrow' }, STORE)).toBeNull();
    expect(parseGoalProgress({ ...page, extra: 1 }, STORE)).toBeNull();
    expect(parseGoalProgress(page, C1)).toBeNull();
  });
});
