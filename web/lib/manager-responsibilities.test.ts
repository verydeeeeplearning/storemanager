import { describe, expect, it } from 'vitest';
import {
  conditionLabel, parseResponsibilities, parseResponsibility, recurrenceLabel, visibleConditions,
  responsibilitiesQuery, responsibilityStopMutation,
} from './manager-responsibilities';

const STORE = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const ID = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const CASE = 'cccccccc-cccc-4ccc-8ccc-cccccccccccc';
const base = {
  responsibility_id: ID, store_id: STORE, feature_id: 'F06', state: 'active', phase: 'running', version: 1,
  stop_epoch: 0, starts_at: '2026-10-10T00:00:00Z', ends_at: '2026-10-12T00:00:00Z', recurrence_seconds: 3600,
  created_at: '2026-10-10T00:00:00Z', next_round_at: '2026-10-10T01:00:00Z', last_round_at: null, stopped_at: null,
  rounds: [], can_view_review: false, review: null,
};
const round = { round_id: ID, ordinal: 1, slot_at: '2026-10-10T01:00:00Z', business_date: '2026-10-10',
  child_case_id: CASE, child_lifecycle: 'monitoring' };

describe('responsibility BFF checks', () => {
  it('accepts only one explicit store and nothing else in the query', () => {
    expect(responsibilitiesQuery(new URLSearchParams({ store_id: STORE.toUpperCase() }))).toEqual({ store_id: STORE });
    expect(responsibilitiesQuery(new URLSearchParams(`store_id=${STORE}&actor_id=${ID}`))).toBeNull();
    expect(responsibilitiesQuery(new URLSearchParams(`store_id=${STORE}&store_id=${STORE}`))).toBeNull();
    expect(responsibilitiesQuery(new URLSearchParams())).toBeNull();
  });

  it('rebuilds the stop body and moves the key to the header value', () => {
    const raw = { store_id: STORE.toUpperCase(), expected_version: 2, expected_stop_epoch: 0,
      idempotency_key: 'responsibility-stop-0001' };
    expect(responsibilityStopMutation(raw)).toEqual({
      body: { store_id: STORE, expected_version: 2, expected_stop_epoch: 0 }, idempotencyKey: 'responsibility-stop-0001' });
    for (const change of [{ actor_id: ID }, { expected_version: 0 }, { expected_version: '2' },
      { expected_stop_epoch: -1 }, { idempotency_key: 'short' }]) {
      expect(responsibilityStopMutation({ ...raw, ...change })).toBeNull();
    }
    expect(responsibilityStopMutation({ store_id: STORE, expected_version: 1 })).toBeNull();
  });
});

describe('responsibility response parsing', () => {
  it('keeps the exact shared metadata and rejects any extra identity field', () => {
    expect(parseResponsibility(base, STORE)?.responsibility_id).toBe(ID);
    expect(parseResponsibility({ ...base, accepted_by: ID }, STORE)).toBeNull();
    expect(parseResponsibility({ ...base, snapshot_id: ID }, STORE)).toBeNull();
    expect(parseResponsibility({ ...base, store_id: ID }, STORE)).toBeNull();
  });

  it('shows review text only when the server says the viewer is the acceptor', () => {
    const review = { work_summary: '매시간 원가를 확인합니다.', completion_conditions: ['fact:cost'] };
    expect(parseResponsibility({ ...base, can_view_review: true, review }, STORE)?.review).toEqual(review);
    expect(parseResponsibility({ ...base, can_view_review: false, review }, STORE)).toBeNull();
  });

  it('keeps state, phase and stop time consistent', () => {
    const stopped = { ...base, state: 'stopped', phase: 'stopped', version: 2, stop_epoch: 1,
      next_round_at: null, stopped_at: '2026-10-10T02:00:00Z' };
    expect(parseResponsibility(stopped, STORE)?.phase).toBe('stopped');
    expect(parseResponsibility({ ...stopped, stopped_at: null }, STORE)).toBeNull();
    expect(parseResponsibility({ ...stopped, phase: 'running' }, STORE)).toBeNull();
    expect(parseResponsibility({ ...base, stopped_at: '2026-10-10T02:00:00Z' }, STORE)).toBeNull();
  });

  it('validates rounds and list shape without duplicate responsibilities', () => {
    expect(parseResponsibility({ ...base, rounds: [round] }, STORE)?.rounds).toHaveLength(1);
    expect(parseResponsibility({ ...base, rounds: [{ ...round, extra: 1 }] }, STORE)).toBeNull();
    expect(parseResponsibility({ ...base, rounds: [{ ...round, business_date: 'today' }] }, STORE)).toBeNull();
    expect(parseResponsibilities({ items: [base] }, STORE)).toHaveLength(1);
    expect(parseResponsibilities({ items: [base, base] }, STORE)).toBeNull();
    expect(parseResponsibilities({ items: [], next: 1 }, STORE)).toBeNull();
  });
});

describe('responsibility labels', () => {
  it('reads the interval and completion conditions in plain Korean', () => {
    expect(recurrenceLabel(3600)).toBe('1시간마다');
    expect(recurrenceLabel(86400 * 2)).toBe('2일마다');
    expect(recurrenceLabel(900)).toBe('15분마다');
    expect(conditionLabel('fact:cost')).toBe('확인할 자료 · cost');
    expect(conditionLabel('unknown')).toBe('unknown');
  });

  it('never tells the owner that a round waits for their confirmation', () => {
    // 회차는 자식 업무가 해결되면 완료다. 예전 snapshot의 확인 조건이 와도 보여 주지 않는다.
    const shown = visibleConditions(['fact:cost', 'human_attestation', 'approval:menu']);
    expect(shown).toEqual(['확인할 자료 · cost', '승인 · menu']);
    expect(shown.join(' ')).not.toContain('점주 확인');
    expect(visibleConditions(['human_attestation'])).toEqual([]);
  });
});
