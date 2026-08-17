import { describe, expect, it } from 'vitest';

import type { OnboardingStore } from '@/lib/onboarding-status';
import {
  canCommit,
  candidateOrigin,
  commitBlockers,
  findStore,
  mapStage,
  onboardingStage,
} from '@/lib/store-detail';

function store(patch: Partial<OnboardingStore> = {}): OnboardingStore {
  return {
    id: 'store-1',
    name: '성수점',
    address: '서울 성동구',
    mapState: 'MATCH_PENDING',
    onboardingState: 'STORE_DRAFT',
    mapPlaceRef: null,
    candidates: [],
    mapSearchAttempted: true,
    ...patch,
  };
}

describe('onboardingStage', () => {
  it('🔴 보드가 말하지 못하던 두 상태에 이름과 뜻을 준다', () => {
    // 보드는 `=== STORE_ACTIVE` 만 봐서 이 둘이 **지도 상태로** 표시되고 있었다.
    expect(onboardingStage('STORE_FAILED_RETRYABLE').label).toBe('확정 실패');
    expect(onboardingStage('REVIEW_REQUIRED').label).toBe('검토 필요');
  });

  it('🔒 확정 실패는 "다시 확정" 을 말한다 — 처음부터 다시 등록하면 매장이 둘이 된다', () => {
    expect(onboardingStage('STORE_FAILED_RETRYABLE').what).toMatch(/다시 확정/);
    expect(onboardingStage('STORE_FAILED_RETRYABLE').tone).toBe('error');
  });

  it('🔒 모르는 상태를 완료로 접지 않는다', () => {
    const unknown = onboardingStage('STORE_SOMETHING_NEW');
    expect(unknown.tone).not.toBe('done');
    expect(unknown.label).toBe('STORE_SOMETHING_NEW');
  });

  it('네 상태 전부에 뜻이 있다', () => {
    for (const state of [
      'STORE_DRAFT',
      'STORE_ACTIVE',
      'STORE_FAILED_RETRYABLE',
      'REVIEW_REQUIRED',
    ]) {
      expect(onboardingStage(state).what.length).toBeGreaterThan(0);
    }
  });
});

describe('mapStage', () => {
  it('네 상태 전부에 이름이 있다', () => {
    for (const state of [
      'MATCH_PENDING',
      'MATCH_SUGGESTED',
      'MATCH_CONFIRMED',
      'MATCH_MANUAL_REVIEW',
    ]) {
      expect(mapStage(state).label).not.toBe(state);
    }
  });

  it('🔒 제시는 확정이 아니다 — 고르라고 말한다', () => {
    expect(mapStage('MATCH_SUGGESTED').what).toMatch(/골라/);
  });
});

describe('candidateOrigin', () => {
  it('백엔드가 내는 세 값을 사람 말로 옮긴다', () => {
    expect(candidateOrigin('AUTO_ADDRESS')).toBe('주소로 자동 검색');
    expect(candidateOrigin('AUTO_NAME')).toBe('상호로 자동 검색');
    expect(candidateOrigin('USER_SEARCH')).toBe('직접 검색');
  });

  it('모르는 값은 지어내지 않고 그대로 보여 준다', () => {
    expect(candidateOrigin('SOMETHING')).toBe('SOMETHING');
  });
});

describe('commitBlockers', () => {
  it('위치 미확정과 미결제를 각각 말한다', () => {
    expect(commitBlockers(store(), false)).toHaveLength(2);
  });

  it('위치를 확정하면 결제만 남는다', () => {
    const blockers = commitBlockers(store({ mapState: 'MATCH_CONFIRMED' }), false);
    expect(blockers).toEqual(['결제 수단을 등록해 주세요.']);
  });

  it('둘 다 되면 막는 것이 없다', () => {
    expect(commitBlockers(store({ mapState: 'MATCH_CONFIRMED' }), true)).toEqual([]);
    expect(canCommit(store({ mapState: 'MATCH_CONFIRMED' }), true)).toBe(true);
  });

  it('🔒 이미 완료된 매장에는 확정 버튼도 잠금 사유도 없다', () => {
    const active = store({ onboardingState: 'STORE_ACTIVE', mapState: 'MATCH_CONFIRMED' });
    expect(commitBlockers(active, false)).toEqual([]);
    // 막는 것이 없다고 해서 다시 확정할 수 있다는 뜻은 아니다.
    expect(canCommit(active, true)).toBe(false);
  });

  it('🔒 확정 실패 상태는 다시 확정할 수 있다 — 그것이 재시도의 정의다', () => {
    const failed = store({
      onboardingState: 'STORE_FAILED_RETRYABLE',
      mapState: 'MATCH_CONFIRMED',
    });
    expect(canCommit(failed, true)).toBe(true);
  });
});

describe('findStore', () => {
  it('없는 id 는 null 이다 — 빈 매장을 지어내지 않는다', () => {
    expect(findStore([store()], 'nope')).toBeNull();
    expect(findStore([store()], 'store-1')?.name).toBe('성수점');
  });
});
