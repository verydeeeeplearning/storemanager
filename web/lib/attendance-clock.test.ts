import { describe, expect, it } from 'vitest';

import { canUseClock, clockLoad, nextClockAction, parseClockToday } from './attendance-clock';

/**
 * 직원 출퇴근 판정 (PLAN_49 직원 웹 표면 · 첫 슬라이스).
 *
 * 🔒 여기서 고정하는 가장 중요한 것: **"불러오지 못함"을 "미출근"으로 그리지 않는다.**
 *    둘을 같게 그리면 이미 출근한 직원에게 출근 버튼이 보이고, 직원은 그것을 누른다.
 *    근태는 되돌리기 어렵다 — 정정 요청·승인을 거쳐야 한다.
 */

const envelope = (session: unknown) => ({ status: 'ok', session });

describe('parseClockToday', () => {
  it('세 가지 상태를 그대로 읽는다', () => {
    expect(parseClockToday(envelope({ state: 'not_clocked_in', work_date: '2026-08-17' }))?.state)
      .toBe('not_clocked_in');
    expect(parseClockToday(envelope({
      state: 'clocked_in', work_date: '2026-08-17', actual_in: '2026-08-17T00:02:00Z',
      actual_out: null, break_minutes: 0,
    }))?.state).toBe('clocked_in');
    expect(parseClockToday(envelope({
      state: 'clocked_out', work_date: '2026-08-17', actual_in: '2026-08-17T00:02:00Z',
      actual_out: '2026-08-17T09:00:00Z', break_minutes: 30,
    }))?.state).toBe('clocked_out');
  });

  it('시각과 휴게시간을 읽는다', () => {
    const parsed = parseClockToday(envelope({
      state: 'clocked_in', work_date: '2026-08-17', actual_in: '2026-08-17T00:02:00Z',
      actual_out: null, break_minutes: 45,
    }));
    expect(parsed?.actualIn).toBe('2026-08-17T00:02:00Z');
    expect(parsed?.actualOut).toBeNull();
    expect(parsed?.breakMinutes).toBe(45);
  });

  it('🔒 봉투가 아니거나 상태를 모르면 null 이다 — 미출근으로 접지 않는다', () => {
    expect(parseClockToday(null)).toBeNull();
    expect(parseClockToday({ status: 'ok' })).toBeNull();
    expect(parseClockToday(envelope({ state: '출근' }))).toBeNull();
    expect(parseClockToday(envelope({}))).toBeNull();
    // 🔒 특히 이것: 서버가 형태를 바꿔도 "미출근"으로 떨어지면 안 된다.
    expect(parseClockToday(envelope({ status: 'not_clocked_in' }))).toBeNull();
  });

  it('휴게시간이 없거나 이상하면 0 으로 두되 상태는 유지한다', () => {
    const parsed = parseClockToday(envelope({ state: 'clocked_in', break_minutes: -5 }));
    expect(parsed?.state).toBe('clocked_in');
    expect(parsed?.breakMinutes).toBe(0);
  });
});

describe('nextClockAction', () => {
  it('미출근이면 출근을 제안한다', () => {
    const action = nextClockAction({ state: 'not_clocked_in', workDate: null, actualIn: null, actualOut: null, breakMinutes: 0 });
    expect(action.kind).toBe('clock-in');
  });

  it('근무 중이면 퇴근을 제안한다', () => {
    const action = nextClockAction({ state: 'clocked_in', workDate: '2026-08-17', actualIn: '2026-08-17T00:02:00Z', actualOut: null, breakMinutes: 0 });
    expect(action.kind).toBe('clock-out');
  });

  it('🔒 퇴근을 마쳤으면 아무것도 제안하지 않는다 — 다시 출근하면 세션이 둘이 된다', () => {
    const action = nextClockAction({ state: 'clocked_out', workDate: '2026-08-17', actualIn: '2026-08-17T00:02:00Z', actualOut: '2026-08-17T09:00:00Z', breakMinutes: 30 });
    expect(action.kind).toBe('none');
    // 🔒 막기만 하고 끝내지 않는다 — 되돌릴 수 있는 경로(근태 정정)를 알려 준다.
    expect(action.kind === 'none' && action.reason).toMatch(/정정/);
    // 🔒 상태 문구를 되풀이하지 않는다. 같은 카드에서 같은 말이 두 번 나오면 읽는 사람은
    //    둘이 다른 뜻인 줄 안다(E2E 가 strict mode 위반으로 이걸 잡아 줬다).
    expect(action.kind === 'none' && action.reason).not.toMatch(/근무를 마쳤/);
  });
});

describe('canUseClock', () => {
  it('🔒 출퇴근은 직원 전용이다 — 백엔드 `_CLOCK_ROLES` 가 {staff} 다', () => {
    expect(canUseClock('staff')).toBe(true);
    // 점주·매니저가 누르면 403 이다. 버튼을 주지 않는다.
    for (const role of ['owner', 'hq_admin', 'store_manager', 'auditor']) {
      expect(canUseClock(role), `${role} 은 출퇴근할 수 없다`).toBe(false);
    }
  });

  it('🔒 모름은 허용이 아니다', () => {
    expect(canUseClock(null)).toBe(false);
    expect(canUseClock('')).toBe(false);
    expect(canUseClock('STAFF')).toBe(false);
  });
});

/**
 * 🔴 점주가 `/work` 를 열면 무엇을 보는가 (PLAN_54 C4 Phase 7 · M5 Exit ③).
 *
 * 백엔드 `_CLOCK_ROLES = {staff}` 라 점주·매니저에게는 **403** 이다. 그런데 화면은 그것을
 * 일반 장애로 접어 이렇게 말하고 있었다:
 *
 *     확인하지 못했습니다.
 *     지금 근무 상태를 읽지 못해 출퇴근 버튼을 잠갔습니다.  [다시 확인]
 *
 * **그 "다시 확인" 은 영원히 실패한다.** 역할이 바뀌지 않는 한 403 은 계속 403 이다.
 *
 * 🔴 정작 옳은 문구(*"출퇴근은 직원 계정에서만…"*)는 **`ok` 갈래 안**에 있었다 — 즉
 *    그것을 봐야 할 역할은 그 갈래에 도달할 수 없다. 도달할 수 없는 설명은 없는 설명이다.
 */
describe('근무 상태 로드 판정', () => {
  it('403 을 장애와 구별한다', () => {
    // 🔒 영구 차단과 일시 장애는 다른 사실이다 — 하나는 재시도가 답이고 하나는 아니다.
    expect(clockLoad(403, { detail: 'forbidden' }).kind).toBe('forbidden');
  });

  it('진짜 장애는 여전히 장애다 — 양성 대조', () => {
    expect(clockLoad(500, null).kind).toBe('failed');
    expect(clockLoad(200, null).kind).toBe('failed');
  });

  it('정상 응답은 그대로 읽는다', () => {
    const load = clockLoad(200, {
      session: {
        state: 'clocked_in',
        work_date: '2026-03-02',
        actual_in: '2026-03-02T09:00:00+09:00',
        actual_out: null,
        break_minutes: 0,
      },
    });

    expect(load.kind).toBe('ok');
    // 🔒 200 이라도 **읽지 못하면** 장애다 — 위 `clockLoad(200, null)` 대조와 짝이다.
    expect(load.kind === 'ok' && load.data.state).toBe('clocked_in');
  });
});
