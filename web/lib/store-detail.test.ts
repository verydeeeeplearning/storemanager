import { describe, expect, it } from 'vitest';

import type { OnboardingStore } from '@/lib/onboarding-status';
import {
  canCommit,
  candidateOrigin,
  commitBlockers,
  failureMessage,
  findStore,
  mapStage,
  matchesEnteredAddress,
  onboardingStage,
  registrationSteps,
} from '@/lib/store-detail';

const remaining = (store: OnboardingStore, paid: boolean) =>
  commitBlockers(store, paid).filter((condition) => !condition.done).map((condition) => condition.text);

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

const CONFIRMED = { mapState: 'MATCH_CONFIRMED', mapPlaceRef: 'place-1' } as const;

describe('commitBlockers', () => {
  it('위치 미확정과 미결제를 각각 말한다', () => {
    expect(remaining(store(), false)).toHaveLength(2);
  });

  it('위치를 확정하면 결제만 남는다', () => {
    expect(remaining(store(CONFIRMED), false)).toEqual(['결제 등록']);
  });

  it('둘 다 되면 막는 것이 없다', () => {
    expect(remaining(store(CONFIRMED), true)).toEqual([]);
    expect(canCommit(store(CONFIRMED), true)).toBe(true);
  });

  it('조건마다 완료 여부와 채우러 가는 곳이 있다 — 끝난 조건도 목록에 남는다', () => {
    const conditions = commitBlockers(store(CONFIRMED), false);
    expect(conditions.map(({ key, done, href }) => ({ key, done, href }))).toEqual([
      { key: 'location', done: true, href: '#store-detail-map-title' },
      { key: 'payment', done: false, href: '/settings/billing' },
    ]);
    // 🔒 조건 문구의 뜻은 그대로다.
    expect(conditions.map((condition) => condition.text)).toEqual([
      '위치 확정',
      '결제 등록',
    ]);
  });

  it('🔒 이미 완료된 매장에는 확정 버튼도 잠금 사유도 없다', () => {
    const active = store({ onboardingState: 'STORE_ACTIVE', mapState: 'MATCH_CONFIRMED' });
    expect(commitBlockers(active, false)).toEqual([]);
    // 막는 것이 없다고 해서 다시 확정할 수 있다는 뜻은 아니다.
    expect(canCommit(active, true)).toBe(false);
  });

  it('🔒 확정 실패 상태는 다시 확정할 수 있다 — 그것이 재시도의 정의다', () => {
    const failed = store({ ...CONFIRMED, onboardingState: 'STORE_FAILED_RETRYABLE' });
    expect(canCommit(failed, true)).toBe(true);
  });
});

describe('registrationSteps', () => {
  it('위치 확정 → 결제 등록 → 등록 확정 순서이고, 처음 남은 단계가 현재 단계다', () => {
    const { steps, current } = registrationSteps(store(), false);
    expect(steps.map((step) => step.label)).toEqual(['위치 확정', '결제 등록', '등록 확정']);
    expect(current).toBe('location');
  });

  it('🔒 위치 단계는 서버의 확정 조건(위치 상태)과 같은 답을 내고, 업장 상세 조건과 갈리지 않는다', () => {
    // 2026-10-31 사용자 결정(webapp-upgrade R16): 좌표 참조가 비어 있어도 서버는 등록 확정을 허락한다.
    const orphan = store({ mapState: 'MATCH_CONFIRMED', mapPlaceRef: null });
    expect(registrationSteps(orphan, false).current).toBe('payment');
    expect(commitBlockers(orphan, false).find((c) => c.key === 'location')?.done).toBe(true);
    expect(canCommit(orphan, true)).toBe(true);
    expect(registrationSteps(store({ mapState: 'MATCH_SUGGESTED' }), false).current).toBe('location');
  });

  it('등록을 마친 매장은 모든 단계가 끝났고 마지막 단계에 머문다', () => {
    const { steps, current } = registrationSteps(
      store({ onboardingState: 'STORE_ACTIVE', mapState: 'MATCH_CONFIRMED', mapPlaceRef: 'p-1' }),
      true,
    );
    expect(steps.every((step) => step.done)).toBe(true);
    expect(current).toBe('commit');
  });
});

describe('failureMessage', () => {
  it('응답 상태마다 다음 행동이 다르다', () => {
    const what = '위치를 확정하지 못했습니다.';
    const messages = [401, 403, 409, 503].map((status) => failureMessage(status, what));
    expect(new Set(messages).size).toBe(4);
    for (const message of messages) expect(message.startsWith(what)).toBe(true);
    expect(failureMessage(401, what)).toContain('만료');
    // 🔒 매장 등록·위치·확정은 owner·hq_admin('본사 관리자')만 할 수 있다. 매장 관리자는 403 을 받는 쪽이다.
    expect(failureMessage(403, what)).toContain('본사 관리자');
    expect(failureMessage(403, what)).not.toContain('매장 관리자');
    // 🔒 409 는 결제 미등록·위치 미확정에도 온다. 화면을 다시 불러왔다고 말하지 않는다.
    expect(failureMessage(409, what)).toContain('남은 조건');
    expect(failureMessage(409, what)).not.toContain('다시 불러왔');
    // 🔒 서버 문제일 때는 입력이 남아 있다고 말한다 — 처음부터 다시 적게 하지 않는다.
    expect(failureMessage(503, what)).toContain('그대로');
    expect(failureMessage(0, what)).toBe(failureMessage(503, what));
  });

  it('🔒 422 는 같은 내용으로는 다시 보내도 결과가 같다고 말한다 — "잠시 후 다시"로 안내하지 않는다', () => {
    const what = '매장을 등록하지 못했습니다.';
    expect(failureMessage(422, what).startsWith(what)).toBe(true);
    expect(failureMessage(422, what)).toContain('입력한 내용을 확인해 주세요');
    expect(failureMessage(422, what)).not.toContain('잠시 후');
  });
});

describe('findStore', () => {
  it('없는 id 는 null 이다 — 빈 매장을 지어내지 않는다', () => {
    expect(findStore([store()], 'nope')).toBeNull();
    expect(findStore([store()], 'store-1')?.name).toBe('성수점');
  });
});

describe('matchesEnteredAddress (webapp-upgrade F12)', () => {
  it('공백만 다른 같은 주소는 같다고 본다', () => {
    expect(matchesEnteredAddress('서울 성동구 성수동 1', '서울 성동구 성수동 1')).toBe(true);
    expect(matchesEnteredAddress(' 서울  성동구 성수동 1 ', '서울 성동구 성수동 1')).toBe(true);
  });

  it('🔒 글자가 다르면 같다고 하지 않는다 — 표기만 다른 같은 곳일 수 있어 다르다고도 말하지 않는다', () => {
    expect(matchesEnteredAddress('서울 성동구 성수동 1', '서울 성동구 성수동 1-2')).toBe(false);
    expect(matchesEnteredAddress('서울 성동구 성수동 1', '서울특별시 성동구 성수동1가')).toBe(false);
  });

  it('어느 쪽이든 주소가 없으면 같다고 하지 않는다', () => {
    expect(matchesEnteredAddress('서울 성동구 성수동 1', null)).toBe(false);
    expect(matchesEnteredAddress('', '')).toBe(false);
    expect(matchesEnteredAddress(null, '서울 성동구 성수동 1')).toBe(false);
  });
});
