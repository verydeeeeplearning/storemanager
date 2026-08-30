/**
 * 근무표 매트릭스 (PLAN_55 Phase C4).
 *
 * 🔴 **시간대 경계가 이 파일의 존재 이유다.** 이 레포는 2026-08-21~23 에 UTC/KST 경계
 *    결함을 **여덟 자리**에서 겪었고, 테스트가 못 잡은 이유는 매번 같았다 —
 *    **주입한 시계가 일치 구간(UTC 03·09·12시)에 있었다.** 그래서 여기서는 경계를
 *    직접 찌른다: `UTC 15:00` 앞뒤 1초가 서울에서 서로 다른 날이다.
 */
import { describe, expect, it } from 'vitest';

import {
  buildScheduleMatrix,
  cellState,
  dayLabel,
  hoursLabel,
  matrixTotals,
  seoulTime,
  shiftLabel,
  touchesNight,
  weekStrip,
  type ScheduleAssignment,
} from './schedule-matrix';

function shift(overrides: Partial<ScheduleAssignment> = {}): ScheduleAssignment {
  return {
    id: 'a-1',
    staffId: 'staff-1',
    startAt: '2026-08-25T00:00:00Z', // 서울 09:00
    endAt: '2026-08-25T09:00:00Z', // 서울 18:00
    role: '홀',
    breakMinutes: 60,
    ...overrides,
  };
}

describe('buildScheduleMatrix — 날짜는 서울 기준으로 접힌다', () => {
  it('🔴 UTC 15:00 **직후**는 서울에서 다음 날이다', () => {
    const matrix = buildScheduleMatrix([
      shift({ id: 'a', startAt: '2026-08-25T15:00:01Z', endAt: '2026-08-25T20:00:00Z' }),
    ]);
    // UTC 로 자르면 `2026-08-25`. 서울은 26일 00:00:01 이다.
    expect(matrix.dates).toEqual(['2026-08-26']);
  });

  it('🔴 UTC 15:00 **직전**은 같은 날이다 — 경계 양쪽을 함께 본다', () => {
    const matrix = buildScheduleMatrix([
      shift({ id: 'a', startAt: '2026-08-25T14:59:59Z', endAt: '2026-08-25T20:00:00Z' }),
    ]);
    expect(matrix.dates).toEqual(['2026-08-25']);
  });

  it('🔒 양성 대조 — 일치 구간(UTC 정오)에서는 UTC 로 잘라도 같은 답이 나온다', () => {
    // ⚠️ 이 단언만 있으면 위 두 결함을 **못 잡는다.** 옛 테스트들이 정확히 이 상태였다.
    const matrix = buildScheduleMatrix([shift({ startAt: '2026-08-25T12:00:00Z' })]);
    expect(matrix.dates).toEqual(['2026-08-25']);
    expect('2026-08-25T12:00:00Z'.slice(0, 10)).toBe('2026-08-25');
  });

  it('🔒 근무가 있는 날만 열이 된다 — 빈 칸 다섯이 실제 근무를 밀어내지 않는다', () => {
    const matrix = buildScheduleMatrix([
      shift({ id: 'a', startAt: '2026-08-25T00:00:00Z' }),
      shift({ id: 'b', startAt: '2026-08-27T00:00:00Z' }),
    ]);
    expect(matrix.dates).toEqual(['2026-08-25', '2026-08-27']);
  });
});

describe('buildScheduleMatrix — 사람이 행이 된다', () => {
  const matrix = buildScheduleMatrix([
    shift({ id: 'a', staffId: 'staff-2', startAt: '2026-08-25T00:00:00Z' }),
    shift({ id: 'b', staffId: 'staff-1', startAt: '2026-08-25T00:00:00Z' }),
    shift({ id: 'c', staffId: 'staff-1', startAt: '2026-08-26T00:00:00Z' }),
  ]);

  it('🔒 행 순서는 안정적이다 — 주마다 바뀌면 같은 사람을 못 찾는다', () => {
    expect(matrix.rows.map((row) => row.staffId)).toEqual(['staff-1', 'staff-2']);
  });

  it('🔴 이름이 있으면 **이름 가나다순**이다 — 실 id 는 UUID 라 id 순이 무작위로 보인다', () => {
    const named = buildScheduleMatrix([
      shift({ id: 'a', staffId: '3b750b4d-0000-0000-0000-000000000001', staffName: '정하늘' }),
      shift({ id: 'b', staffId: '0a000000-0000-0000-0000-000000000002', staffName: '김도윤' }),
      shift({ id: 'c', staffId: '1a000000-0000-0000-0000-000000000003', staffName: '박준호' }),
    ]);
    expect(named.rows.map((row) => row.staffName)).toEqual(['김도윤', '박준호', '정하늘']);
  });

  it('🔒 이름 없는 사람은 뒤로 — 이름 사이에 UUID 가 끼면 목록이 끊겨 보인다', () => {
    const mixed = buildScheduleMatrix([
      shift({ id: 'a', staffId: '0a000000-0000-0000-0000-000000000001' }),
      shift({ id: 'b', staffId: 'ff000000-0000-0000-0000-000000000002', staffName: '하은' }),
    ]);
    expect(mixed.rows.map((row) => row.staffName)).toEqual(['하은', null]);
  });

  it('🔒 모든 행이 모든 열을 갖는다 — 칸이 밀리면 남의 근무가 내 날에 보인다', () => {
    for (const row of matrix.rows) {
      expect(row.cells.map((cell) => cell.date)).toEqual(matrix.dates);
    }
  });

  it('근무가 없는 칸은 빈 배열이지 없는 칸이 아니다', () => {
    const second = matrix.rows.find((row) => row.staffId === 'staff-2');
    expect(second?.cells[1].shifts).toEqual([]);
  });

  it('같은 날 두 번 나오면 시작 시각 순으로 쌓인다', () => {
    const twice = buildScheduleMatrix([
      shift({ id: 'late', startAt: '2026-08-25T08:00:00Z', endAt: '2026-08-25T12:00:00Z' }),
      shift({ id: 'early', startAt: '2026-08-25T00:00:00Z', endAt: '2026-08-25T04:00:00Z' }),
    ]);
    expect(twice.rows[0].cells[0].shifts.map((s) => s.id)).toEqual(['early', 'late']);
  });
});

describe('주간 합계 — 휴게는 근무가 아니다', () => {
  it('🔴 휴게를 뺀다', () => {
    // 09:00 → 18:00 = 540분, 휴게 60분 → 480분
    const matrix = buildScheduleMatrix([shift()]);
    expect(matrix.rows[0].workedMinutes).toBe(480);
  });

  it('🔒 끝이 시작보다 앞서면 0으로 센다 — 음수 근무는 합계를 조용히 줄인다', () => {
    const matrix = buildScheduleMatrix([
      shift({ startAt: '2026-08-25T09:00:00Z', endAt: '2026-08-25T00:00:00Z' }),
    ]);
    expect(matrix.rows[0].workedMinutes).toBe(0);
  });

  it('🔒 휴게가 근무보다 길어도 음수가 되지 않는다', () => {
    const matrix = buildScheduleMatrix([
      shift({ startAt: '2026-08-25T00:00:00Z', endAt: '2026-08-25T01:00:00Z', breakMinutes: 999 }),
    ]);
    expect(matrix.rows[0].workedMinutes).toBe(0);
  });
});

describe('사람이 읽는 문자열', () => {
  it('시각은 서울 기준이다', () => {
    expect(seoulTime('2026-08-25T00:00:00Z')).toBe('09:00');
    expect(seoulTime('2026-08-25T15:00:00Z')).toBe('00:00');
  });

  it('🔒 못 읽는 시각은 감추지 않고 원문을 남긴다', () => {
    expect(seoulTime('나중에')).toBeNull();
    expect(shiftLabel(shift({ startAt: '나중에' }))).toContain('나중에');
  });

  it('근무 구간이 한 줄이 된다', () => {
    expect(shiftLabel(shift())).toBe('09:00–18:00');
  });

  it('합계는 시간과 분으로 읽힌다', () => {
    expect(hoursLabel(510)).toBe('8시간 30분');
    expect(hoursLabel(480)).toBe('8시간');
    expect(hoursLabel(45)).toBe('45분');
    // 🔒 0 은 `0시간` 이 아니라 `null` — 화면이 대시로 떨어뜨린다.
    expect(hoursLabel(0)).toBeNull();
  });

  it('열 머리에 요일이 붙는다', () => {
    // 2026-08-25 는 화요일이다.
    expect(dayLabel('2026-08-25')).toContain('화');
    expect(dayLabel('아무거나')).toBe('');
  });
});

// ─────────────────────────────────────────────────────────────────────────────
// PLAN_56 Phase 7 항목 7.2 — 히트맵이 읽어야 하는 사실들
//
// 🔒 **상수를 여기서 새로 정하지 않는다.** 야간 22:00~06:00 과 연속근무 6일은 이미
//    `src/domain/services/labor_constraints.py` 의 `LaborLimits` 가 소유한다(제56조·
//    제55조). 웹은 그 판정을 **표시**할 뿐이다 — 숫자가 갈리면 화면과 백엔드가 서로
//    다른 법을 말하게 된다(`[[timezone-boundary-defects]]`: "고칠 때 자기 상수 만들지
//    마라 — 6군데 4이름 2타입이 그렇게 생겼다").
//    둘이 같은지는 Python 센서가 잰다(`test/unit/test_schedule_matrix_limits.py`) —
//    TS 테스트는 `.py` 를 읽을 수 없다(`[[sensor-cannot-reach-across-the-boundary]]`).
// ─────────────────────────────────────────────────────────────────────────────

describe('야간 판정 — 22:00~06:00 서울 (근로기준법 제56조)', () => {
  it('🔴 UTC 13:00 은 서울 22:00 이다 — 야간이 시작되는 바로 그 순간', () => {
    expect(touchesNight(shift({ startAt: '2026-08-25T13:00:00Z', endAt: '2026-08-25T14:00:00Z' })))
      .toBe(true);
  });

  it('🔒 그 1초 전은 야간이 아니다 — 경계 양쪽을 함께 본다', () => {
    expect(touchesNight(shift({ startAt: '2026-08-25T11:00:00Z', endAt: '2026-08-25T12:59:59Z' })))
      .toBe(false);
  });

  it('🔴 자정을 넘는 마감조가 야간이다 — 서울 18:00→익일 02:00', () => {
    expect(touchesNight(shift({ startAt: '2026-08-25T09:00:00Z', endAt: '2026-08-25T17:00:00Z' })))
      .toBe(true);
  });

  it('🔴 새벽조도 야간이다 — 서울 05:00→09:00 은 06:00 까지가 야간 밴드', () => {
    expect(touchesNight(shift({ startAt: '2026-08-24T20:00:00Z', endAt: '2026-08-25T00:00:00Z' })))
      .toBe(true);
  });

  it('🔒 낮 근무는 야간이 아니다 — 양성 대조', () => {
    expect(touchesNight(shift())).toBe(false);
  });

  it('🔒 못 읽는 시각은 야간이라고 주장하지 않는다', () => {
    expect(touchesNight(shift({ startAt: '나중에' }))).toBe(false);
  });
});

describe('연속근무 — 점유한 캘린더 날짜를 센다 (제55조 주휴일)', () => {
  function week(days: readonly number[]): ScheduleAssignment[] {
    // 서울 09:00 시작 — 24일(월)부터 days 만큼.
    return days.map((day) => shift({
      id: `d${day}`,
      startAt: `2026-08-${String(day).padStart(2, '0')}T00:00:00Z`,
      endAt: `2026-08-${String(day).padStart(2, '0')}T09:00:00Z`,
    }));
  }

  it('🔴 6일 연속까지는 주의가 아니다 — 법이 정한 한도가 6일이다', () => {
    const matrix = buildScheduleMatrix(week([24, 25, 26, 27, 28, 29]));
    expect(matrix.rows[0].consecutiveDays).toBe(6);
    expect(matrix.rows[0].consecutiveWarning).toBe(false);
  });

  it('🔴 7일이 되면 주휴일이 없다 — 주의로 발화한다', () => {
    const matrix = buildScheduleMatrix(week([24, 25, 26, 27, 28, 29, 30]));
    expect(matrix.rows[0].consecutiveDays).toBe(7);
    expect(matrix.rows[0].consecutiveWarning).toBe(true);
  });

  it('🔒 하루 쉬면 끊긴다 — 합계가 아니라 **연속**이다', () => {
    const matrix = buildScheduleMatrix(week([24, 25, 26, 28, 29, 30, 31]));
    expect(matrix.rows[0].consecutiveDays).toBe(4);
    expect(matrix.rows[0].consecutiveWarning).toBe(false);
  });

  it('🔴 자정을 넘는 근무는 **두 날**을 점유한다 — 놓치면 연속이 끊겨 보인다', () => {
    // 서울 24일 18:00 → 25일 02:00. 25일에 다른 배정이 없어도 연속 2일이다.
    const matrix = buildScheduleMatrix([
      shift({ id: 'x', startAt: '2026-08-24T09:00:00Z', endAt: '2026-08-24T17:00:00Z' }),
    ]);
    expect(matrix.rows[0].consecutiveDays).toBe(2);
  });
});

describe('빈 칸 — 휴무와 미배정은 다르다', () => {
  const vacancy = { startAt: '2026-08-27T00:00:00Z', endAt: '2026-08-27T09:00:00Z', shortfall: 1 };

  it('🔴 공석이 있는 날은 배정이 하나도 없어도 **열이 된다**', () => {
    // ⚠️ 이것이 없으면 공석만 있는 날이 표에서 통째로 사라진다 — 화면은 정상으로 보이고
    //    점주는 그날 사람이 비었다는 사실을 영원히 모른다.
    const matrix = buildScheduleMatrix([shift({ startAt: '2026-08-25T00:00:00Z' })], [vacancy]);
    expect(matrix.dates).toEqual(['2026-08-25', '2026-08-27']);
  });

  it('🔴 그 날은 `vacant` 로 표시된다 — 남의 휴무와 같게 그리면 공석이 안 보인다', () => {
    const matrix = buildScheduleMatrix([shift({ startAt: '2026-08-25T00:00:00Z' })], [vacancy]);
    expect(matrix.coverage).toEqual({ '2026-08-25': 'covered', '2026-08-27': 'vacant' });
  });

  it('🔒 사람의 빈 칸은 휴무다 — 그 사람이 안 나오는 것이지 자리가 빈 것이 아니다', () => {
    const matrix = buildScheduleMatrix([
      shift({ id: 'a', staffId: 'staff-1', startAt: '2026-08-25T00:00:00Z' }),
      shift({ id: 'b', staffId: 'staff-2', startAt: '2026-08-26T00:00:00Z' }),
    ]);
    expect(cellState(matrix, 'staff-1', '2026-08-26')).toBe('off');
    expect(cellState(matrix, 'staff-1', '2026-08-25')).toBe('worked');
  });

  it('🔒 공석 목록이 없으면 모든 날이 covered 다 — 양성 대조', () => {
    const matrix = buildScheduleMatrix([shift({ startAt: '2026-08-25T00:00:00Z' })]);
    expect(matrix.coverage).toEqual({ '2026-08-25': 'covered' });
  });

  it('🔴 공석 날짜도 서울 기준으로 접힌다 — UTC 15:00 직후는 다음 날이다', () => {
    const matrix = buildScheduleMatrix([], [
      { startAt: '2026-08-25T15:00:01Z', endAt: '2026-08-25T20:00:00Z', shortfall: 2 },
    ]);
    expect(matrix.dates).toEqual(['2026-08-26']);
  });
});

describe('matrixTotals — 근무표 상단 KPI', () => {
  const day = (d: number, h: number, hours: number, staffId = 'staff-1', id = `x${d}${h}`) =>
    shift({
      id,
      staffId,
      startAt: `2026-08-${String(d).padStart(2, '0')}T${String(h).padStart(2, '0')}:00:00Z`,
      endAt: `2026-08-${String(d).padStart(2, '0')}T${String(h + hours).padStart(2, '0')}:00:00Z`,
      breakMinutes: 0,
    });

  it('사람 수 · 총 시간 · 야간 건수를 함께 낸다', () => {
    const totals = matrixTotals(buildScheduleMatrix([
      day(24, 0, 8), // 서울 09:00–17:00 (낮)
      day(25, 13, 4), // 서울 22:00–익일 02:00 (야간)
      day(24, 0, 6, 'staff-2', 'y'), // 서울 09:00–15:00 (낮)
    ]));
    expect(totals.staffCount).toBe(2);
    expect(totals.totalMinutes).toBe((8 + 4 + 6) * 60);
    expect(totals.nightShiftCount).toBe(1);
  });

  it('🔴 연속근무 주의는 **사람 수**로 센다 — 건수로 세면 한 사람이 여러 번 세어진다', () => {
    const week = [24, 25, 26, 27, 28, 29, 30].map((d) => day(d, 0, 8));
    const totals = matrixTotals(buildScheduleMatrix(week));
    expect(totals.consecutiveWarningCount).toBe(1);
  });

  it('공석이 있는 날 수를 낸다', () => {
    const totals = matrixTotals(buildScheduleMatrix([day(24, 0, 8)], [
      { startAt: '2026-08-26T00:00:00Z', endAt: '2026-08-26T09:00:00Z', shortfall: 1 },
      { startAt: '2026-08-26T09:00:00Z', endAt: '2026-08-26T12:00:00Z', shortfall: 2 },
    ]));
    // 🔒 **날 수**지 건수가 아니다 — 같은 날 두 자리가 비어도 비는 날은 하루다.
    expect(totals.vacantDayCount).toBe(1);
  });

  it('🔒 빈 근무표는 0 이지 NaN 이 아니다', () => {
    const totals = matrixTotals(buildScheduleMatrix([]));
    expect(totals).toEqual({
      staffCount: 0,
      totalMinutes: 0,
      nightShiftCount: 0,
      consecutiveWarningCount: 0,
      vacantDayCount: 0,
    });
  });
});

describe('이름 — 화면이 `staff_id` 를 그리지 않는다', () => {
  it('배정에 실린 이름이 행으로 올라온다', () => {
    const matrix = buildScheduleMatrix([shift({ staffName: '김민수' })]);
    expect(matrix.rows[0].staffName).toBe('김민수');
  });

  it('🔒 이름이 없으면 `null` 이다 — id 로 채우면 그것이 이름으로 보인다', () => {
    expect(buildScheduleMatrix([shift()]).rows[0].staffName).toBeNull();
    expect(buildScheduleMatrix([shift({ staffName: '' })]).rows[0].staffName).toBeNull();
  });
});

describe('weekStrip — 허브 카드의 7칸 요약 (PLAN_56 Phase 7 · 7.8)', () => {
  const monday = '2026-08-24';

  it('🔴 배정이 없는 주에도 **7칸**을 만든다 — 짧은 줄은 "이번 주가 짧다"로 읽힌다', () => {
    const strip = weekStrip(buildScheduleMatrix([]), monday);
    expect(strip).toHaveLength(7);
    expect(strip.map((cell) => cell.date)).toEqual([
      '2026-08-24', '2026-08-25', '2026-08-26', '2026-08-27',
      '2026-08-28', '2026-08-29', '2026-08-30',
    ]);
    expect(strip.every((cell) => cell.staffCount === 0 && cell.state === 'empty')).toBe(true);
  });

  it('날마다 **사람 수**를 센다 — 교대 건수가 아니다', () => {
    const strip = weekStrip(buildScheduleMatrix([
      shift({ id: 'a', staffId: 's1', startAt: '2026-08-24T00:00:00Z', endAt: '2026-08-24T04:00:00Z' }),
      shift({ id: 'b', staffId: 's1', startAt: '2026-08-24T05:00:00Z', endAt: '2026-08-24T09:00:00Z' }),
      shift({ id: 'c', staffId: 's2', startAt: '2026-08-24T00:00:00Z', endAt: '2026-08-24T04:00:00Z' }),
    ]), monday);
    // 🔒 한 사람이 하루 두 번 서도 **한 명**이다. 건수로 세면 인원이 부풀려 보인다.
    expect(strip[0]).toMatchObject({ staffCount: 2, state: 'covered' });
  });

  it('🔴 공석이 있는 날은 사람이 있어도 `vacant` 다 — 채워졌다고 말하면 안 된다', () => {
    const strip = weekStrip(buildScheduleMatrix(
      [shift({ startAt: '2026-08-26T00:00:00Z', endAt: '2026-08-26T09:00:00Z' })],
      [{ startAt: '2026-08-26T00:00:00Z', endAt: '2026-08-26T05:00:00Z', shortfall: 1 }],
    ), monday);
    expect(strip[2]).toMatchObject({ staffCount: 1, state: 'vacant' });
  });

  it('🔒 이번 주 밖의 근무는 세지 않는다 — 7칸은 이번 주에 대한 진술이다', () => {
    const strip = weekStrip(buildScheduleMatrix([
      shift({ startAt: '2026-09-01T00:00:00Z', endAt: '2026-09-01T09:00:00Z' }),
    ]), monday);
    expect(strip.every((cell) => cell.staffCount === 0)).toBe(true);
  });

  it('🔴 주 시작이 UTC 로 계산되면 하루가 밀린다 — 서울 기준으로 짚는다', () => {
    // `2026-08-24T00:00:00Z` 는 서울에서 24일 09:00 이다. 열은 서울 날짜로 붙어야 한다.
    const strip = weekStrip(buildScheduleMatrix([
      shift({ startAt: '2026-08-29T15:00:01Z', endAt: '2026-08-29T20:00:00Z' }),
    ]), monday);
    // UTC 로 접으면 29일(토), 서울로는 30일(일)이다.
    expect(strip[5].staffCount).toBe(0);
    expect(strip[6].staffCount).toBe(1);
  });
});
