import { describe, expect, it } from 'vitest';

import { STORE_STATE_LABEL } from '@/lib/onboarding-status';
import { mapStage } from '@/lib/store-detail';
import {
  historyStepLabel,
  historyStepMoment,
  lastStep,
  parseStoreHistory,
  type StoreHistoryEntry,
} from '@/lib/store-history';

/**
 * 매장 등록 이력 (PLAN_54 C4 Phase 7).
 *
 * 🔴 이 화면이 없던 이유는 **데이터가 없어서**였다 — `stores` 에 시각 컬럼이 하나도 없고
 *    `audit_log` 는 0행이었다. 등록이 어디서 멈췄는지 아무도 알 수 없었다.
 */

function entry(overrides: Partial<StoreHistoryEntry> = {}): StoreHistoryEntry {
  return {
    eventType: 'registration',
    fromState: null,
    toState: 'STORE_DRAFT',
    occurredAt: '2026-03-02T01:00:00+09:00',
    ...overrides,
  };
}

describe('등록 이력 파싱', () => {
  it('매장별로 묶인 봉투를 읽는다', () => {
    const parsed = parseStoreHistory({
      items: {
        's-1': [
          {
            eventType: 'registration',
            fromState: null,
            toState: 'STORE_DRAFT',
            occurredAt: '2026-03-02T01:00:00+09:00',
          },
        ],
      },
    });

    expect(parsed).toEqual({ 's-1': [entry()] });
  });

  it('파싱 실패와 이력 없음을 구별한다', () => {
    // 🔒 둘을 같게 접으면 상류가 깨져도 "아직 아무 일도 없었습니다" 가 뜬다.
    expect(parseStoreHistory(null)).toBeNull();
    expect(parseStoreHistory({})).toBeNull();
    expect(parseStoreHistory({ items: {} })).toEqual({});
  });

  it('그릴 수 없는 걸음 하나가 그 매장 이력을 삼키지 않는다', () => {
    const parsed = parseStoreHistory({
      items: { 's-1': [{ toState: 'STORE_DRAFT' }, { eventType: 'map', toState: 'MATCH_CONFIRMED', occurredAt: '2026-03-02T02:00:00+09:00' }] },
    });

    expect(parsed?.['s-1']).toHaveLength(1);
    expect(parsed?.['s-1'][0].toState).toBe('MATCH_CONFIRMED');
  });
});

describe('등록 이력 어휘', () => {
  it('두 상태 기계를 **각자의 표**로 번역한다', () => {
    // 🔴 이것이 핵심이다. 한 표만 보면 다른 쪽 값이 fallback("상태를 확인하고 있습니다")
    //    으로 떨어져, 이력 전체가 같은 말만 반복한다.
    expect(historyStepLabel(entry({ eventType: 'map', toState: 'MATCH_CONFIRMED' }))).toBe(
      mapStage('MATCH_CONFIRMED').label,
    );
    expect(historyStepLabel(entry({ toState: 'STORE_DRAFT' }))).toBe(
      STORE_STATE_LABEL.STORE_DRAFT,
    );
  });

  it('두 표가 실제로 서로 다른 말을 한다 — 위 대조가 공허하지 않다', () => {
    expect(mapStage('MATCH_CONFIRMED').label).not.toBe(STORE_STATE_LABEL.STORE_ACTIVE);
  });

  it('🔒 배지와 **같은 말**을 쓴다 — 한 화면에서 같은 상태가 두 말이 되지 않는다', () => {
    // 🔴 처음엔 `onboardingStage`("등록 완료")를 썼는데 배지는 "운영 중" 이었다.
    //    같은 매장의 같은 상태가 한 화면에서 두 말이었고, live E2E 가 그것을 잡았다.
    expect(historyStepLabel(entry({ toState: 'STORE_ACTIVE' }))).toBe(
      STORE_STATE_LABEL.STORE_ACTIVE,
    );
  });

  it('모르는 상태를 완료로 접지 않는다', () => {
    // `stageOf` 의 fallback 은 상태 코드를 그대로 보여 준다 — 못생겼지만 거짓말은 아니다.
    expect(historyStepLabel(entry({ toState: 'SOMETHING_NEW' }))).toBe('SOMETHING_NEW');
  });

  it('시각을 서울 기준으로 읽는다', () => {
    // ⚠️ 서버는 UTC 로 돌고 점주는 서울에 산다. 같은 순간을 UTC 로 그리면 새벽 등록이
    //    전날로 보인다([[clock-dependent-defects]]).
    expect(historyStepMoment(entry({ occurredAt: '2026-03-01T16:30:00Z' }))).toContain('3월 2일');
    expect(historyStepMoment(entry({ occurredAt: '언젠가' }))).toBe('');
  });

  it('마지막 걸음이 지금 어디서 멈춰 있는지 말한다', () => {
    const walk = [entry(), entry({ eventType: 'map', toState: 'MATCH_SUGGESTED' })];

    expect(lastStep(walk)?.toState).toBe('MATCH_SUGGESTED');
    // 🔒 이력 없음은 "완료" 도 "미등록" 도 아니다 — 이 기능 **이전에** 등록된 매장이다.
    expect(lastStep([])).toBeNull();
  });
});
