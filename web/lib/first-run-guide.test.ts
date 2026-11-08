import { describe, expect, it } from 'vitest';

import {
  commitReadiness,
  featureRows,
  guideStart,
  locationView,
  managerPose,
  missingAnswer,
  stepProgress,
} from './first-run-guide';
import type { OnboardingStatus, OnboardingStore } from './onboarding-status';

/**
 * 첫 진입 단계형 안내의 판단 (PLAN_74 Phase 1).
 *
 * 🔒 단계는 **서버 상태에서** 계산한다. 다시 들어온 점주가 기기와 무관하게 같은 자리에서
 *    이어 가야 하고, 브라우저에 진행 기록을 따로 두면 서버와 다른 말을 하는 날이 온다.
 */

function store(overrides: Partial<OnboardingStore> = {}): OnboardingStore {
  return {
    id: 's1',
    name: '한남식당',
    address: '서울 용산구 한남대로 1',
    mapState: 'MATCH_PENDING',
    onboardingState: 'STORE_DRAFT',
    mapPlaceRef: null,
    candidates: [],
    mapSearchAttempted: true,
    ...overrides,
  };
}

function status(stores: OnboardingStore[], billingState = 'PAYMENT_NONE'): OnboardingStatus {
  return {
    workspaceState: 'WORKSPACE_TRIAL',
    ddayAt: '2026-11-12T00:00:00+09:00',
    daysRemaining: 14,
    billingState,
    billableStores: 0,
    stores,
  };
}

const confirmed = { mapState: 'MATCH_CONFIRMED', mapPlaceRef: 'place-1' } as const;

describe('guideStart', () => {
  it('🔒 상태를 못 읽으면 등록 질문을 열지 않는다 — 이미 등록한 매장을 모른 채 또 등록하게 된다', () => {
    expect(guideStart(null)).toEqual({ step: 'unavailable', store: null });
  });

  it('매장이 없으면 인사부터 시작한다', () => {
    expect(guideStart(status([]))).toEqual({ step: 'welcome', store: null });
  });

  it('위치를 확정하지 않은 매장이 있으면 위치 확인에서 이어 간다', () => {
    const pending = store();
    expect(guideStart(status([pending]))).toEqual({ step: 'location', store: pending });
  });

  it('위치는 확정했지만 등록을 마치지 않았으면 마지막 단계에서 이어 간다', () => {
    const located = store(confirmed);
    expect(guideStart(status([located]))).toEqual({ step: 'unlock', store: located });
  });

  it('여러 매장이면 등록을 마치지 않은 매장을 고른다', () => {
    const active = store({ id: 'done', onboardingState: 'STORE_ACTIVE', ...confirmed });
    const pending = store({ id: 'pending' });
    expect(guideStart(status([active, pending])).store?.id).toBe('pending');
  });

  it('모든 매장이 등록을 마쳤으면 안내할 것이 없다', () => {
    const active = store({ onboardingState: 'STORE_ACTIVE', ...confirmed });
    expect(guideStart(status([active]))).toEqual({ step: 'done', store: null });
  });
});

describe('locationView', () => {
  it('확정 판정은 mapState 와 placeRef 를 함께 본다', () => {
    expect(locationView(store(confirmed))).toBe('confirmed');
    // 🔒 위치 판정은 서버 확정 조건이다(webapp-upgrade R16·R5) — 좌표 참조가 빈 MATCH_CONFIRMED 도 확정이다.
    //    등록 진행·업장 상세와 같은 답이어야 한다. 서버는 확정 뒤 다시 고르기를 거절한다.
    expect(locationView(store({ mapState: 'MATCH_CONFIRMED' }))).toBe('confirmed');
  });

  it('자동 검색이 아직 끝나지 않았으면 찾는 중이다', () => {
    expect(locationView(store({ mapSearchAttempted: false }))).toBe('searching');
  });

  it('🔒 조회 상한에 닿으면 기다리게 두지 않고 직접 찾기로 안내한다', () => {
    expect(locationView(store({ mapSearchAttempted: false }), { pollExhausted: true })).toBe('slow');
  });

  it('후보가 있으면 고르게 한다 — 후보가 하나여도 자동으로 고르지 않는다', () => {
    const candidate = { placeRef: 'p1', name: '한남식당', address: null, origin: 'AUTO_ADDRESS' };
    expect(locationView(store({ mapState: 'MATCH_SUGGESTED', candidates: [candidate] }))).toBe(
      'candidates',
    );
  });

  it('검토 중이고 후보가 없으면 검토 중으로 알린다', () => {
    expect(locationView(store({ mapState: 'MATCH_MANUAL_REVIEW' }))).toBe('review');
  });

  it('검색이 끝났는데 후보가 없으면 못 찾은 것이다', () => {
    expect(locationView(store())).toBe('not-found');
  });
});

describe('missingAnswer', () => {
  it('앞뒤 공백만 있으면 비어 있는 것으로 본다', () => {
    expect(missingAnswer('name', '   ')).toBe('가게 이름을 적어 주세요.');
    expect(missingAnswer('address', '\t')).toBe('주소를 적어 주세요.');
  });

  it('값이 있으면 막지 않는다', () => {
    expect(missingAnswer('name', ' 한남식당 ')).toBeNull();
    expect(missingAnswer('address', '서울 용산구')).toBeNull();
  });
});

describe('featureRows', () => {
  it('🔒 응답이 없으면 열린 것으로 그리지 않는다 — 빈 배열도 만들지 않는다', () => {
    expect(featureRows(null)).toBeNull();
  });

  it('서버 상태를 이름·설명·여는 조건으로 옮기고, 열린 기능을 앞에 둔다', () => {
    const rows = featureRows([
      { feature: 'F05', state: 'LOCKED_PAYMENT' },
      { feature: 'F09', state: 'UNLOCKED' },
      { feature: 'F01', state: 'LOCKED_PENDING' },
    ]);
    expect(rows?.map((row) => [row.feature, row.open])).toEqual([
      ['F09', true],
      ['F05', false],
      ['F01', false],
    ]);
    expect(rows?.[0]).toMatchObject({ label: '사고 현황', hint: null });
    expect(rows?.[1]).toMatchObject({ label: '마진 분석', hint: '결제를 등록하면 열립니다' });
    expect(rows?.[1].summary).toBe('상품의 직접 원가와 마진을 확인합니다.');
  });

  it('🔒 모르는 상태는 잠긴 쪽으로 떨어진다', () => {
    const [row] = featureRows([{ feature: 'F02', state: 'SOMETHING_NEW' }]) ?? [];
    expect(row).toMatchObject({ open: false, hint: '아직 열리지 않았습니다' });
  });
});

describe('commitReadiness', () => {
  it('🔒 보드와 같은 조건이다 — 위치 확정과 결제가 모두 있어야 확정할 수 있다', () => {
    expect(commitReadiness(store(confirmed), 'PAYMENT_ACTIVE')).toEqual({
      ready: true,
      missing: [],
    });
    expect(commitReadiness(store(confirmed), 'PAYMENT_NONE')).toEqual({
      ready: false,
      missing: ['payment'],
    });
    expect(commitReadiness(store(), 'PAYMENT_ACTIVE')).toEqual({
      ready: false,
      missing: ['location'],
    });
    expect(commitReadiness(store(), 'PAYMENT_NONE')).toEqual({
      ready: false,
      missing: ['location', 'payment'],
    });
  });
});

describe('stepProgress', () => {
  it('질문 단계에만 번호가 있다', () => {
    expect(stepProgress('welcome')).toEqual({ index: 1, total: 5 });
    expect(stepProgress('store-address')).toEqual({ index: 3, total: 5 });
    expect(stepProgress('unlock')).toEqual({ index: 5, total: 5 });
    expect(stepProgress('unavailable')).toBeNull();
    expect(stepProgress('done')).toBeNull();
  });
});

describe('managerPose', () => {
  it('요청 중·오류·완료를 기존 정지 그림 이름으로 옮긴다', () => {
    expect(managerPose({ step: 'welcome', busy: false, failed: false })).toBe('poster');
    expect(managerPose({ step: 'store-address', busy: true, failed: false })).toBe('working');
    expect(managerPose({ step: 'store-address', busy: false, failed: true })).toBe('attention');
    expect(managerPose({ step: 'unlock', busy: false, failed: false })).toBe('acknowledge');
    expect(managerPose({ step: 'done', busy: false, failed: false })).toBe('completed');
  });

  it('🔒 오류가 요청 중보다 우선한다 — 실패를 일하는 모습으로 덮지 않는다', () => {
    expect(managerPose({ step: 'location', busy: true, failed: true })).toBe('attention');
  });
});
