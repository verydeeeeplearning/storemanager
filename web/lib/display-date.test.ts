import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

import {
  displayDate,
  displayDateTime,
  displayDateWeekday,
  displayTime,
  displayWeekday,
  displayZonedDateTime,
} from '@/lib/display-date';

it('shows schedule instants in the saved zone and rejects an invalid zone', () => {
  expect(displayZonedDateTime('2026-10-25T00:49:00Z', 'Asia/Seoul')).toContain('9:49');
  expect(displayZonedDateTime('2026-10-25T00:49:00Z', 'America/New_York')).toContain('24');
  expect(displayZonedDateTime('2026-10-25T00:49:00Z', 'invalid/zone')).toBeNull();
  expect(displayZonedDateTime('bad-date', 'Asia/Seoul')).toBeNull();
});

/**
 * **날짜 표기는 한 벌이다** (PLAN_59 Phase 8 · 리뷰 A-14 · Z-02).
 *
 * 두 가지를 잰다:
 * 1. 모양 자체 — 특히 **서울 경계**. UTC 로 판단하면 하루 중 9시간만 틀린다.
 * 2. **두 번째 표가 생기지 않는가** — 새 화면이 자기 `Intl.DateTimeFormat` 을 손으로
 *    적으면 그 순간 아홉 번째 모양이 태어난다. 리뷰가 센 여덟 모양이 전부 그렇게 생겼다.
 */

const NOW = new Date('2026-08-26T08:56:00Z'); // 서울 17:56

describe('화면 날짜 모양', () => {
  it('올해면 해를 적지 않는다', () => {
    expect(displayDate('2026-08-26T08:56:00Z', { now: NOW })).toBe('8월 26일');
  });

  it('다른 해면 해를 적는다', () => {
    expect(displayDate('2025-08-26T08:56:00Z', { now: NOW })).toBe('2025년 8월 26일');
  });

  it("`year: 'always'` 면 올해여도 해를 적는다 — 여러 해가 섞이는 목록", () => {
    expect(displayDate('2026-08-26T08:56:00Z', { now: NOW, year: 'always' })).toBe(
      '2026년 8월 26일',
    );
  });

  it('시각은 24시간이다', () => {
    expect(displayDateTime('2026-08-26T08:56:00Z', { now: NOW })).toBe('8월 26일 17:56');
    expect(displayTime('2026-08-26T00:30:00Z')).toBe('09:30');
  });

  it('요일', () => {
    expect(displayDateWeekday('2026-08-26T08:56:00Z', { now: NOW })).toBe('8월 26일 (수)');
    expect(displayDateWeekday('2026-08-26T08:56:00Z', { now: NOW, weekday: 'long' })).toBe(
      '8월 26일 수요일',
    );
    expect(displayWeekday('2026-08-26T08:56:00Z')).toBe('수');
  });

  it('🔒 못 읽는 값은 `null` 이다 — `Invalid Date` 를 화면에 내지 않는다', () => {
    for (const bad of ['', '알 수 없음', null, undefined]) {
      expect(displayDate(bad, { now: NOW })).toBeNull();
      expect(displayDateTime(bad, { now: NOW })).toBeNull();
      expect(displayDateWeekday(bad, { now: NOW })).toBeNull();
      expect(displayTime(bad)).toBeNull();
      expect(displayWeekday(bad)).toBeNull();
    }
  });
});

describe('🔒 서울 경계 ([[timezone-boundary-defects]])', () => {
  /*
    UTC 15:00 이 서울의 자정이다. 이 앞뒤 1초에서 **날짜와 연도가 함께 넘어간다** —
    UTC 로 판단하는 코드는 여기서만 틀리고, 낮에 확인하면 영원히 정상으로 보인다.
  */
  it('UTC 15:00 을 넘으면 서울은 다음 날이다', () => {
    expect(displayDate('2026-08-26T14:59:59Z', { now: NOW })).toBe('8월 26일');
    expect(displayDate('2026-08-26T15:00:00Z', { now: NOW })).toBe('8월 27일');
  });

  it('연말 경계에서 해가 넘어간다 — `올해인가` 도 서울로 묻는다', () => {
    // UTC 로는 2025년, 서울로는 2026년 1월 1일.
    const seoulNewYear = '2025-12-31T15:00:00Z';
    expect(displayDate(seoulNewYear, { now: NOW })).toBe('1월 1일');
    // 양성 대조 — 1초 전은 아직 2025년이라 해가 붙는다.
    expect(displayDate('2025-12-31T14:59:59Z', { now: NOW })).toBe('2025년 12월 31일');
  });

  it('요일도 서울 기준이다', () => {
    // 2026-08-26T15:00Z = 서울 8월 27일(목).
    expect(displayDateWeekday('2026-08-26T15:00:00Z', { now: NOW })).toBe('8월 27일 (목)');
  });
});

describe('승인 범위의 정확한 ISO 시각', () => {
  const exact = { now: NOW, year: 'always', precision: 'exact' } as const;

  it('같은 분 안의 서로 다른 초를 구분하며 연도를 항상 표시한다', () => {
    expect(displayDateTime('2026-08-26T08:56:05+00:00', exact)).toBe('2026년 8월 26일 17:56:05');
    expect(displayDateTime('2026-08-26T08:56:45+00:00', exact)).toBe('2026년 8월 26일 17:56:45');
  });

  it.each(['000001', '123456', '999999', '120000', '000000'])('원래 소수초 .%s를 millisecond로 자르거나 반올림하지 않는다', (fraction) => {
    const source = `2026-08-26T08:56:05.${fraction}+00:00`;
    expect(displayDateTime(source, exact)).toBe(`2026년 8월 26일 17:56:05.${fraction}`);
  });

  it('서울 자정·연말에서도 소수초와 원래 정밀도를 보존한다', () => {
    expect(displayDateTime('2025-12-31T14:59:59.999999Z', exact)).toBe('2025년 12월 31일 23:59:59.999999');
    expect(displayDateTime('2025-12-31T15:00:00.000001Z', exact)).toBe('2026년 1월 1일 00:00:00.000001');
    expect(displayDateTime('2026-08-26T17:56:05.1234+09:00', exact)).toBe('2026년 8월 26일 17:56:05.1234');
  });

  it.each(['', '알 수 없음', '2026-08-26', '2026-08-26T08:56+00:00', '2026-08-26T08:56:05', null, undefined, NOW, NOW.valueOf()])('정확한 aware ISO 원문이 없는 입력 %s는 시각을 지어내지 않는다', (value) => {
    expect(displayDateTime(value, exact)).toBeNull();
  });
});

/* ────────────────────────────────────────────────────────────────────────────
   두 번째 표가 생기지 않는가
   ──────────────────────────────────────────────────────────────────────── */

const ROOT = join(process.cwd(), '..');
const SCAN = ['web/lib', 'web/components', 'web/app'];

/**
 * 🔒 **기계용 포맷은 화면 표기가 아니다.** 아래 둘은 사람이 읽는 문장을 만들지 않는다 —
 *    하나는 API 파라미터(`YYYY-MM-DD`), 하나는 시(hour)를 **숫자로** 뽑아 비교에 쓴다.
 *    면제가 아니라 **다른 종류**라서 빠진다.
 */
const MACHINE_FORMATTERS = new Set(['lib/business-date.ts', 'lib/campaign-plan.ts']);
const SINGLE_SOURCE = 'lib/display-date.ts';

function sources(dir: string): string[] {
  const out: string[] = [];
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const full = join(dir, entry.name);
    if (entry.isDirectory()) {
      if (entry.name === 'node_modules' || entry.name.startsWith('.next')) continue;
      out.push(...sources(full));
    } else if (/\.tsx?$/.test(entry.name) && !/\.test\.tsx?$/.test(entry.name)) {
      out.push(full);
    }
  }
  return out;
}

/** 🔒 주석을 걷어낸다 — 설명은 대상 안에 산다([[grep-shaped-conclusions]]). */
function stripComments(source: string): string {
  return source.replace(/\/\*[\s\S]*?\*\//g, '').replace(/^\s*\/\/.*$/gm, '');
}

const FORMATTER = /new Intl\.DateTimeFormat|toLocaleDateString|toLocaleTimeString|toLocaleString\('ko-KR',\s*\{/;

describe('날짜 표기 단일 출처 (리뷰 A-14)', () => {
  const files = SCAN.flatMap((dir) => sources(join(ROOT, dir)));

  it('전제 — 소스를 실제로 훑는다', () => {
    // 🔒 0건이면 아래가 전부 공허하다([[register-gaps-as-sensors]]).
    expect(files.length).toBeGreaterThan(100);
  });

  it('날짜 포맷터를 만드는 파일은 `display-date.ts` 하나다', () => {
    const owners = files
      .filter((file) => FORMATTER.test(stripComments(readFileSync(file, 'utf8'))))
      .map((file) => file.split(/[\\/]/).slice(-2).join('/'))
      .filter((rel) => !MACHINE_FORMATTERS.has(rel));
    expect(owners.sort()).toEqual([SINGLE_SOURCE]);
  });

  it('🔒 검사기가 실제로 포맷터를 잡는다 (양성 대조)', () => {
    expect(FORMATTER.test("new Intl.DateTimeFormat('ko-KR', { timeZone: 'Asia/Seoul' })")).toBe(
      true,
    );
    expect(FORMATTER.test("new Date(x).toLocaleDateString('ko-KR')")).toBe(true);
    expect(FORMATTER.test("new Date(x).toLocaleString('ko-KR', { timeZone: 'Asia/Seoul' })")).toBe(
      true,
    );
    // 음성 대조 — 숫자 천 단위 구분은 날짜가 아니다. 이것까지 잡으면 센서가 죽는다.
    expect(FORMATTER.test("value.toLocaleString('ko-KR')")).toBe(false);
  });
});
