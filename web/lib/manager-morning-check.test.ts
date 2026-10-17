import { describe, expect, it } from 'vitest';
import {
  MORNING_BASIS_STATEMENT, buildSubmission, checkTimeOptions, draftState, failureMessage, formatDay, formatWon, initialDraft,
  morningCheckMutation, morningCheckQuery, parseBudgetInput, parseMorningCheck, savedMessage,
  type MorningCheck,
} from './manager-morning-check';

const STORE = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const LIMITS = { earliest_time: '05:00', latest_time: '11:30', step_minutes: 30, max_monthly_budget_krw: 300000 };
const OFF: MorningCheck = {
  store_id: STORE, configured: false, state: 'off', version: 0, epoch: 0, check_time: null, next_check_time: null,
  next_check_from: null, starts_on: null, monthly_budget_krw: null, spent_krw: 0, last_check: null,
  changed_at: null, changed_by_role: null, changed_by_self: false, basis_confirmed_at: null,
  basis_confirmed_role: null, basis_confirmed_by_self: false, can_change: true, feature_available: true, limits: LIMITS,
};
const ON: MorningCheck = {
  ...OFF, configured: true, state: 'on', version: 2, epoch: 1, check_time: '09:30', monthly_budget_krw: 30000,
  changed_at: '2026-10-10T01:00:00Z', changed_by_role: 'owner', changed_by_self: true,
  basis_confirmed_at: '2026-10-10T01:00:00Z', basis_confirmed_role: 'owner', basis_confirmed_by_self: true,
};
const draft = (change = {}) => ({ ...initialDraft(OFF), ...change });

describe('morning check parser', () => {
  it('accepts exactly the server shape for an unconfigured and a configured store', () => {
    expect(parseMorningCheck(OFF, STORE)).toEqual(OFF);
    expect(parseMorningCheck(ON, STORE)).toEqual(ON);
  });

  it.each([
    ['an extra key', { ...ON, actor_id: 'x' }],
    ['another store', { ...ON, store_id: 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb' }],
    ['a state outside the vocabulary', { ...ON, state: 'paused' }],
    ['a negative version', { ...ON, version: -1 }],
    ['an unconfigured row with a version', { ...OFF, version: 1 }],
    ['an unconfigured row that is on', { ...OFF, state: 'on' }],
    ['an on row without a time', { ...ON, check_time: null }],
    ['an on row without a limit', { ...ON, monthly_budget_krw: null }],
    ['an on row without a confirmation', { ...ON, basis_confirmed_at: null }],
    ['a pending time without its day', { ...ON, next_check_time: '11:00' }],
    ['a time that is not HH:MM', { ...ON, check_time: '9:30' }],
    ['a limit of zero', { ...ON, monthly_budget_krw: 0 }],
    ['a role outside owner or head office', { ...ON, changed_by_role: 'staff' }],
    ['a bad last check', { ...ON, last_check: { business_date: '2026-10-10', outcome: 'ran' } }],
    ['a limits block with a stray key', { ...ON, limits: { ...LIMITS, extra: 1 } }],
  ])('drops the whole response for %s', (_name, raw) => {
    expect(parseMorningCheck(raw, STORE)).toBeNull();
  });
});

describe('morning check BFF validators', () => {
  it('accepts one explicit store and nothing else in the query', () => {
    expect(morningCheckQuery(new URLSearchParams(`store_id=${STORE.toUpperCase()}`))).toEqual({ store_id: STORE });
    expect(morningCheckQuery(new URLSearchParams(`store_id=${STORE}&x=1`))).toBeNull();
    expect(morningCheckQuery(new URLSearchParams())).toBeNull();
  });

  it('keeps the key out of the body', () => {
    const mutation = morningCheckMutation({ store_id: STORE, enabled: true, check_time: '09:30',
      monthly_budget_krw: 30000, basis_confirmed: true, expected_version: 0, expected_epoch: 0,
      idempotency_key: 'morning-check-0001' });
    expect(mutation?.idempotencyKey).toBe('morning-check-0001');
    expect(mutation?.body).not.toHaveProperty('idempotency_key');
  });
});

describe('morning check input rules', () => {
  it('offers the half hours the server allows and nothing else', () => {
    const options = checkTimeOptions(LIMITS);
    expect(options[0]).toBe('05:00');
    expect(options.at(-1)).toBe('11:30');
    expect(options).toHaveLength(14);
    expect(options).toContain('09:30');
    expect(options).not.toContain('09:15');
  });

  it('reads the limit as a whole amount within the ceiling the server announced', () => {
    expect(parseBudgetInput('30,000', LIMITS)).toBe(30000);
    expect(parseBudgetInput(' 300000 ', LIMITS)).toBe(300000);
    for (const bad of ['0', '300001', '1.5', '-1', 'abc', '', '１２３']) expect(parseBudgetInput(bad, LIMITS)).toBeNull();
  });

  it('formats money and days for the screen', () => {
    expect(formatWon(300000)).toBe('300,000원');
    expect(formatWon(30)).toBe('30원');
    expect(formatDay('2026-10-05')).toBe('10월 5일');
  });
});

describe('morning check draft', () => {
  it('starts from the saved values and never pre-checks the confirmation', () => {
    expect(initialDraft(OFF)).toEqual({ enabled: false, checkTime: '', budgetText: '', basisConfirmed: false });
    expect(initialDraft(ON)).toEqual({ enabled: true, checkTime: '09:30', budgetText: '30000', basisConfirmed: false });
    expect(initialDraft({ ...ON, next_check_time: '11:00', next_check_from: '2026-10-11' }).checkTime).toBe('11:00');
  });

  it('cannot turn on without a time, a limit and the confirmation, and says which is missing', () => {
    const empty = draftState(OFF, draft({ enabled: true }));
    expect(empty.kind).toBe('turn_on');
    expect(empty.canSave).toBe(false);
    expect(Object.keys(empty.errors).sort()).toEqual(['basis', 'budget', 'time']);
    const noBasis = draftState(OFF, draft({ enabled: true, checkTime: '09:30', budgetText: '30000' }));
    expect(Object.keys(noBasis.errors)).toEqual(['basis']);
    const ready = draftState(OFF, draft({ enabled: true, checkTime: '09:30', budgetText: '30000', basisConfirmed: true }));
    expect(ready.canSave).toBe(true);
  });

  it('refuses a limit above the ceiling or a time off the list even when turning on', () => {
    const over = draftState(OFF, draft({ enabled: true, checkTime: '09:30', budgetText: '300001', basisConfirmed: true }));
    expect(over.canSave).toBe(false);
    expect(over.errors.budget).toContain('300,000원');
    const off = draftState(OFF, draft({ enabled: true, checkTime: '09:15', budgetText: '1000', basisConfirmed: true }));
    expect(off.errors.time).toBeTruthy();
  });

  it('turns off without asking for anything, and does nothing when nothing changed', () => {
    expect(draftState(ON, { ...initialDraft(ON), enabled: false })).toMatchObject({ kind: 'turn_off', canSave: true });
    expect(draftState(ON, initialDraft(ON))).toMatchObject({ kind: 'none', canSave: false });
    expect(draftState(OFF, initialDraft(OFF))).toMatchObject({ kind: 'none', canSave: false });
  });

  it('saves a new time or limit of a running check without a new confirmation', () => {
    const changed = draftState(ON, { ...initialDraft(ON), checkTime: '11:00' });
    expect(changed).toMatchObject({ kind: 'update', canSave: true });
    expect(changed.errors.basis).toBeUndefined();
    expect(draftState(ON, { ...initialDraft(ON), budgetText: '0' }).canSave).toBe(false);
  });

  it('lets an off store keep half-filled values for later', () => {
    expect(draftState(OFF, draft({ checkTime: '09:30' }))).toMatchObject({ kind: 'update', canSave: true });
  });

  it('sends the confirmation only with a turn-on and nothing but the identity with a turn-off', () => {
    const on = buildSubmission(OFF, draft({ enabled: true, checkTime: '09:30', budgetText: '30,000', basisConfirmed: true }), 'k'.repeat(12));
    expect(on).toEqual({ store_id: STORE, enabled: true, check_time: '09:30', monthly_budget_krw: 30000,
      basis_confirmed: true, expected_version: 0, expected_epoch: 0, idempotency_key: 'k'.repeat(12) });
    const off = buildSubmission(ON, { ...initialDraft(ON), enabled: false }, 'k'.repeat(12));
    expect(off).toMatchObject({ enabled: false, check_time: null, monthly_budget_krw: null, basis_confirmed: false,
      expected_version: 2, expected_epoch: 1 });
    const update = buildSubmission(ON, { ...initialDraft(ON), budgetText: '50000', basisConfirmed: true }, 'k'.repeat(12));
    expect(update.basis_confirmed).toBe(false);
    expect(update.monthly_budget_krw).toBe(50000);
  });
});

describe('morning check messages', () => {
  it('tells the owner when the first check will happen', () => {
    expect(savedMessage({ ...ON, starts_on: '2026-10-11' }, 'turn_on')).toContain('10월 11일부터 시작');
    expect(savedMessage(ON, 'turn_on')).toContain('오늘 점검이 시작');
    expect(savedMessage({ ...ON, next_check_time: '11:00', next_check_from: '2026-10-11' }, 'update')).toContain('10월 11일부터 적용');
    expect(savedMessage(OFF, 'turn_off')).toContain('껐습니다');
  });

  it('maps fixed refusal codes to a reason and other failures to a generic line', () => {
    expect(failureMessage(422, 'morning_check_budget_required')).toContain('비용 한도');
    expect(failureMessage(409, 'morning_check_feature_unavailable')).toContain('제공하지 않아');
    expect(failureMessage(403, null)).toContain('점주나 본사 관리자');
    expect(failureMessage(0, null)).toContain('다시 보내');
  });
});

describe('morning check consent statement', () => {
  it('is the exact sentence the owner confirms, and a change needs a new server basis version', () => {
    // 서버는 문구가 아니라 문구 버전(`MORNING_BASIS_REF`, 지금은 .v1)을 기록한다. 이 문장을 바꾸면 서버의
    // 버전도 올려서 이전 확인이 새 문장에 대한 확인으로 읽히지 않게 해야 한다.
    expect(MORNING_BASIS_STATEMENT).toBe('이 매장에서 자동 아침 점검을 쓰는 것에 대한 근거와 동의를 확인했습니다.');
  });
});
