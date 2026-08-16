import { describe, expect, it } from 'vitest';

import {
  featureLabel,
  isUnlocked,
  parseEntitlements,
  unlockHint,
} from '@/lib/entitlements';

/**
 * 기능 게이트 표시 (PLAN_49 M2 · `42` §3 · `_설계브리프` §6-2).
 *
 * 🔒 이 파일이 지키는 것
 *
 * - **잠긴 기능도 해제 조건을 갖는다.** 자물쇠만 그리면 점주는 왜 잠겼는지 모른다.
 * - **모르는 상태는 잠긴 쪽이다.** UNLOCKED 로 떨어뜨리면 새 상태가 생길 때마다
 *   게이트가 조용히 열린다.
 * - **부분 파싱을 하지 않는다.** 항목 하나가 깨지면 전체를 버린다 — 반쯤 그린 게이트
 *   목록은 "이 기능은 안 잠겼구나"로 읽힌다.
 */

describe('unlockHint', () => {
  it('🔒 공허한 통과 방지 — 열린 기능만 힌트가 없다', () => {
    expect(unlockHint('UNLOCKED')).toBeNull();
  });

  it.each([
    ['LOCKED_PAYMENT', '결제'],
    ['LOCKED_PENDING', '매장 등록'],
    ['LOCKED_POLICY', '권한'],
  ])('%s 는 해제 조건을 말한다', (state, keyword) => {
    const hint = unlockHint(state);
    expect(hint).not.toBeNull();
    expect(hint).toContain(keyword);
  });

  it('🔒 모르는 상태도 잠긴 것으로 안내한다', () => {
    expect(unlockHint('SOMETHING_NEW')).not.toBeNull();
    expect(isUnlocked('SOMETHING_NEW')).toBe(false);
    expect(isUnlocked('')).toBe(false);
  });

  it('🔒 잠긴 기능이 힌트 없이 남지 않는다 — 전 상태 전수 확인', () => {
    for (const state of ['LOCKED_PAYMENT', 'LOCKED_PENDING', 'LOCKED_POLICY', 'WHATEVER']) {
      expect(unlockHint(state), `${state} 에 해제 조건이 없다`).toBeTruthy();
    }
  });
});

describe('featureLabel', () => {
  it('알려진 기능은 사람이 읽는 이름이다', () => {
    expect(featureLabel('F05')).toBe('마진 분석');
    expect(featureLabel('F07')).toBe('재고·발주');
  });

  it('모르는 코드는 그대로 보여준다 (빈 칸이 되지 않게)', () => {
    expect(featureLabel('F99')).toBe('F99');
  });

  it('🔴 백엔드가 돌려주는 전 기능에 이름이 있다 — 점주에게 "F01"을 보이지 않는다', () => {
    // 2026-08-17 실측: F01~F04 가 빠져 `/store` 에 코드가 그대로 떴다. fallback 이
    // 누락을 조용히 삼켜서 아무 테스트도 잡지 못했다 — 그래서 목록을 여기서 고정한다.
    for (const feature of ['F01', 'F02', 'F03', 'F04', 'F05', 'F06', 'F07', 'F08', 'F09', 'F10']) {
      expect(featureLabel(feature), `${feature}: 이름이 없어 코드가 노출된다`).not.toBe(feature);
    }
  });
});

describe('parseEntitlements', () => {
  it('🔒 공허한 통과 방지 — 정상 응답이 실제로 파싱된다', () => {
    const parsed = parseEntitlements({
      storeId: 's1',
      items: [
        { feature: 'F05', state: 'LOCKED_PAYMENT' },
        { feature: 'F07', state: 'UNLOCKED' },
      ],
    });
    expect(parsed).toHaveLength(2);
    expect(parsed![0]).toEqual({ feature: 'F05', state: 'LOCKED_PAYMENT' });
  });

  it('빈 목록도 정상이다', () => {
    expect(parseEntitlements({ items: [] })).toEqual([]);
  });

  it.each([
    [null],
    ['text'],
    [{}],
    [{ items: 'nope' }],
    [{ items: [{ feature: 'F05' }] }],
    [{ items: [{ feature: '', state: 'UNLOCKED' }] }],
    [{ items: [{ feature: 'F05', state: '' }] }],
  ])('🔒 깨진 응답은 전체를 버린다: %s', (value) => {
    expect(parseEntitlements(value)).toBeNull();
  });
});
