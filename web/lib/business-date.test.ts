import { describe, expect, it } from 'vitest';

import { seoulDate, seoulMonth, seoulToday } from '@/lib/business-date';

/**
 * 🔒 이 파일의 요점은 "포맷이 맞는가" 가 아니라 **경계에서 하루가 밀리지 않는가** 다.
 *    KST = UTC+9 이므로 UTC 15:00 이 서울의 자정이다. 그 앞뒤 1초가 전부다.
 */
describe('seoulDate — 서울 자정 경계', () => {
  const JUST_BEFORE = new Date('2026-08-31T14:59:59Z'); // 서울 23:59:59
  const JUST_AFTER = new Date('2026-08-31T15:00:00Z'); // 서울 익일 00:00:00

  it('서울 자정 직전은 아직 그 날이다', () => {
    expect(seoulDate(JUST_BEFORE)).toBe('2026-08-31');
  });

  it('서울 자정이 지나면 다음 날이다 — UTC 로는 아직 같은 날인데도', () => {
    expect(seoulDate(JUST_AFTER)).toBe('2026-09-01');
  });

  it('🔒 UTC 로 자르면 틀린다 — 이 모듈이 존재하는 이유', () => {
    // 이 단언이 깨지는 유일한 경우는 누군가 `seoulDate` 를 `toISOString()` 기반으로
    // 바꾼 것이다. 그 구현은 하루 중 9시간만 틀리므로 낮에 확인하면 영원히 정상이다.
    const naive = JUST_AFTER.toISOString().slice(0, 10);
    expect(naive).toBe('2026-08-31');
    expect(seoulDate(JUST_AFTER)).not.toBe(naive);
  });

  it('월도 같은 경계에서 넘어간다', () => {
    expect(seoulMonth(JUST_BEFORE)).toBe('2026-08');
    expect(seoulMonth(JUST_AFTER)).toBe('2026-09');
  });
});

describe('seoulToday', () => {
  it('인자를 주면 그 순간의 서울 날짜다', () => {
    expect(seoulToday(new Date('2026-01-01T14:00:00Z'))).toBe('2026-01-01');
    expect(seoulToday(new Date('2026-01-01T15:00:00Z'))).toBe('2026-01-02');
  });

  it('인자가 없으면 지금 — `YYYY-MM-DD` 모양이고 파싱 가능하다', () => {
    const today = seoulToday();
    expect(today).toMatch(/^\d{4}-\d{2}-\d{2}$/);
    expect(Number.isNaN(Date.parse(`${today}T00:00:00Z`))).toBe(false);
  });

  it('🔒 React 의 lazy initializer 로 넘겨도 안전하다', () => {
    // `useState(seoulToday)` 는 인자 **없이** 부른다. 필수 인자를 달면 그 자리가 깨지는데,
    // 타입은 통과하고(`Date` 를 기대하지 않는 호출) 런타임에만 `undefined` 가 된다.
    const asInitializer: () => string = seoulToday;
    expect(asInitializer()).toMatch(/^\d{4}-\d{2}-\d{2}$/);
  });
});
