import { describe, expect, it } from 'vitest';

import {
  MAP_POLL_MAX_ATTEMPTS,
  STORE_STATE_LABEL,
  graceState,
  isMapConfirmed,
  mapSearchInProgress,
  parseOnboardingStatus,
  parseStores,
  shouldPollMapSearch,
  type OnboardingStore,
} from '@/lib/onboarding-status';
import { onboardingStage } from '@/lib/store-detail';

/**
 * 유예·잠금 판정 (PLAN_49 M1.3 · `23` §2.1 · `31` §1).
 *
 * 🔒 이 파일이 지키는 것
 *
 * - **부분 렌더링을 하지 않는다.** 필드가 하나라도 빠지면 `null` 이다 — 반쯤 그린 화면은
 *   "결제 필요"를 숨긴 채 진행 중처럼 보이고, 점주는 잠금을 모른 채 D-day 를 넘긴다.
 * - **모르는 상태는 잠긴 쪽으로 떨어진다.** 활성으로 떨어뜨리면 새 상태가 생길 때마다
 *   게이트가 조용히 열린다.
 * - **클라이언트가 D-day 를 세지 않는다.** `daysRemaining` 이 음수여도 우리가 잠금을
 *   판정하지 않는다 — 판정은 서버(`23` [L4] lazy 평가)의 몫이다.
 */

const valid = {
  workspaceState: 'WORKSPACE_TRIAL',
  ddayAt: '2026-08-30T00:00:00+09:00',
  daysRemaining: 14,
  billing: { state: 'PAYMENT_PENDING', billableStores: 1 },
  stores: [
    {
      id: 'store-1',
      name: '성수점',
      address: '서울 성동구 성수동 1',
      mapState: 'MATCH_PENDING',
      onboardingState: 'STORE_DRAFT',
    },
  ],
};

describe('parseOnboardingStatus', () => {
  it('🔒 공허한 통과 방지 — 온전한 응답은 실제로 파싱된다', () => {
    const parsed = parseOnboardingStatus(valid);
    expect(parsed).not.toBeNull();
    expect(parsed!.daysRemaining).toBe(14);
    expect(parsed!.billingState).toBe('PAYMENT_PENDING');
    expect(parsed!.stores).toHaveLength(1);
  });

  it('매장 0건도 정상이다 — 이 화면의 대상이 바로 그 사용자다', () => {
    expect(parseOnboardingStatus({ ...valid, stores: [] })?.stores).toEqual([]);
  });

  it('주소 없는 매장을 거부하지 않는다 (자기신고라 비어 있을 수 있다)', () => {
    const noAddress = { ...valid, stores: [{ ...valid.stores[0], address: null }] };
    expect(parseOnboardingStatus(noAddress)?.stores[0].address).toBeNull();
  });

  it.each(['workspaceState', 'ddayAt', 'daysRemaining', 'billing', 'stores'])(
    '%s 가 빠지면 아무것도 그리지 않는다',
    (field) => {
      const broken: Record<string, unknown> = { ...valid };
      delete broken[field];
      expect(parseOnboardingStatus(broken)).toBeNull();
    },
  );

  it('매장 필드가 불완전하면 전체를 버린다', () => {
    const broken = { ...valid, stores: [{ id: 'store-1', name: '성수점' }] };
    expect(parseOnboardingStatus(broken)).toBeNull();
  });

  it.each([null, undefined, 'string', 42, []])('구조가 아닌 값은 null 이다: %s', (value) => {
    expect(parseOnboardingStatus(value)).toBeNull();
  });
});

describe('parseStores — 지도 후보 (PLAN_49 M2)', () => {
  const store = {
    id: 'store-1',
    name: '성수점',
    address: '서울 성동구 성수동 1',
    mapState: 'MATCH_SUGGESTED',
    onboardingState: 'STORE_DRAFT',
    mapPlaceRef: null,
    candidates: [
      { placeRef: 'p1', name: '성수점 후보 1', address: '서울 성동구 성수동 1', origin: 'AUTO_ADDRESS' },
    ],
  };

  it('🔒 공허한 통과 방지 — 후보가 실제로 읽힌다', () => {
    const parsed = parseStores([store]);
    expect(parsed).not.toBeNull();
    expect(parsed![0].candidates).toHaveLength(1);
    expect(parsed![0].candidates[0].origin).toBe('AUTO_ADDRESS');
  });

  it('후보 필드가 없으면 빈 목록이다 (구 백엔드 호환)', () => {
    const { candidates: _drop, ...withoutCandidates } = store;
    expect(parseStores([withoutCandidates])![0].candidates).toEqual([]);
  });

  it('🔒 후보가 불완전하면 매장 전체를 버린다', () => {
    // 반쯤 그린 후보 목록에서 하나를 고르면 그게 확정된다 — 부분 렌더링이 특히 위험한 자리다.
    expect(parseStores([{ ...store, candidates: [{ placeRef: 'p1' }] }])).toBeNull();
    expect(parseStores([{ ...store, candidates: 'nope' }])).toBeNull();
  });

  it('확정된 매장은 mapPlaceRef 를 들고 온다', () => {
    const confirmed = { ...store, mapState: 'MATCH_CONFIRMED', mapPlaceRef: 'p1' };
    expect(parseStores([confirmed])![0].mapPlaceRef).toBe('p1');
  });

  it('배열이 아니면 null 이다', () => {
    expect(parseStores({})).toBeNull();
  });
});

describe('graceState', () => {
  const at = (workspaceState: string) => graceState(parseOnboardingStatus({ ...valid, workspaceState })!);

  it('서버가 준 상태를 그대로 읽는다', () => {
    expect(at('WORKSPACE_TRIAL')).toBe('TRIAL');
    expect(at('PAYMENT_REQUIRED')).toBe('PAYMENT_REQUIRED');
    expect(at('ONBOARDING_ACTIVE')).toBe('ACTIVE');
  });

  it('🔒 모르는 상태는 잠긴 쪽(체험)으로 떨어진다', () => {
    expect(at('SOMETHING_NEW')).toBe('TRIAL');
  });

  it('빈 상태값은 판정 이전에 파서가 버린다', () => {
    // graceState 까지 가지 않는다 — 빈 문자열은 "모르는 상태"가 아니라 **깨진 응답**이다.
    expect(parseOnboardingStatus({ ...valid, workspaceState: '' })).toBeNull();
  });

  it('🔒 남은 일수로 잠금을 판정하지 않는다 — 그 판정은 서버가 한다', () => {
    // 유예가 지났는데도 서버가 TRIAL 이라고 하면 TRIAL 이다. 두 곳에서 같은 결정을
    // 하면 어긋나는 순간 화면과 API 가 서로 다른 말을 한다.
    const expired = parseOnboardingStatus({ ...valid, daysRemaining: -3 })!;
    expect(graceState(expired)).toBe('TRIAL');
  });
});

/**
 * 자동 지도 검색 진행 표시와 폴링 정책 (PLAN_49 M2 · `31` §2.2).
 *
 * 🔒 상한 없는 폴링은 오류를 내지 않는다 — 그냥 영원히 돈다. 코드로 고정한다.
 */
describe('지도 검색 진행 판정', () => {
  const store = (overrides: Partial<OnboardingStore> = {}): OnboardingStore => ({
    id: 's1',
    name: '성수점',
    address: '서울 성동구',
    mapState: 'MATCH_PENDING',
    onboardingState: 'STORE_DRAFT',
    mapPlaceRef: null,
    candidates: [],
    mapSearchAttempted: false,
    ...overrides,
  });

  it('아직 안 돌았으면 진행 중이다', () => {
    expect(mapSearchInProgress(store())).toBe(true);
  });

  it('🔒 돌았는데 후보가 없는 것은 진행 중이 아니다', () => {
    // 이걸 진행 중으로 보면 사용자는 직접 검색해야 할 때도 기다린다.
    expect(mapSearchInProgress(store({ mapSearchAttempted: true }))).toBe(false);
  });

  it('🔒 확정된 매장은 진행 중이 아니다', () => {
    expect(
      mapSearchInProgress(store({ mapState: 'MATCH_CONFIRMED', mapSearchAttempted: false })),
    ).toBe(false);
  });

  it('🔒 서버가 말해 주지 않으면 끝난 것으로 본다', () => {
    // 모르는 채로 폴링을 켜면 멈출 근거가 영영 오지 않는다.
    const parsed = parseStores([
      { id: 's1', name: '성수점', mapState: 'MATCH_PENDING', onboardingState: 'STORE_DRAFT' },
    ]);
    expect(parsed?.[0].mapSearchAttempted).toBe(true);
    expect(mapSearchInProgress(parsed![0])).toBe(false);
  });

  it('진행 중이면 폴링한다', () => {
    expect(shouldPollMapSearch([store()], 0)).toBe(true);
  });

  it('🔒 상한에 닿으면 멈춘다 — 죽은 배경 작업을 영원히 두드리지 않는다', () => {
    expect(shouldPollMapSearch([store()], MAP_POLL_MAX_ATTEMPTS - 1)).toBe(true);
    expect(shouldPollMapSearch([store()], MAP_POLL_MAX_ATTEMPTS)).toBe(false);
    expect(shouldPollMapSearch([store()], MAP_POLL_MAX_ATTEMPTS + 5)).toBe(false);
  });

  it('진행 중인 매장이 없으면 폴링하지 않는다', () => {
    expect(shouldPollMapSearch([store({ mapSearchAttempted: true })], 0)).toBe(false);
    expect(shouldPollMapSearch([], 0)).toBe(false);
  });
});

describe('지도 확정 판정 — 이 질문의 유일한 답', () => {
  const store = (overrides: Partial<OnboardingStore> = {}): OnboardingStore => ({
    id: 's1',
    name: '광안점',
    address: '부산 수영구 광안로 10',
    mapState: 'MATCH_CONFIRMED',
    onboardingState: 'STORE_ACTIVE',
    mapPlaceRef: 'place-1',
    candidates: [],
    mapSearchAttempted: true,
    ...overrides,
  });

  it('상태와 참조가 함께 있으면 확정이다', () => {
    expect(isMapConfirmed(store())).toBe(true);
  });

  it('🔴 상태만 있고 참조가 없으면 확정이 아니다', () => {
    // 제품이 만들 수 없는 조합이다(전이표의 `(SUGGESTED, CONFIRM)` 이 두 컬럼을 한
    // 문장에서 쓴다). 그런데 시드의 raw INSERT 가 실제로 만들었고, 그때 `/settings/stores`
    // 는 12곳 전부에 "지도 확인 전"을, 등록 보드는 "확정"을 말했다.
    expect(isMapConfirmed(store({ mapPlaceRef: null }))).toBe(false);
  });

  it('🔒 참조만 있고 상태가 아직이면 확정이 아니다 — 후보 제시는 확정이 아니다', () => {
    expect(isMapConfirmed(store({ mapState: 'MATCH_SUGGESTED' }))).toBe(false);
  });

  it('🔒 모르는 상태는 확정으로 떨어지지 않는다', () => {
    // 확정 쪽으로 떨어뜨리면 새 상태가 생길 때마다 게이트가 조용히 열린다.
    expect(isMapConfirmed(store({ mapState: 'MATCH_SOMETHING_NEW' }))).toBe(false);
  });
});

describe('STORE_STATE_LABEL — 업장 관리 배지 (webapp-upgrade F13)', () => {
  it('🔒 확정 실패·검토 필요는 등록 진행·화면 머리와 같은 이름으로 시작한다', () => {
    // 같은 상태가 머리에서는 '확정 실패', 업장 관리 본문에서는 '등록 실패'로 갈렸다(R20).
    for (const state of ['STORE_FAILED_RETRYABLE', 'REVIEW_REQUIRED']) {
      expect(STORE_STATE_LABEL[state].startsWith(onboardingStage(state).label), state).toBe(true);
    }
  });
});
