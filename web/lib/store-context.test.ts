import { describe, expect, it } from 'vitest';

import { isSwitchableTo, selectStore, storeBadge, type SwitchableStore } from './store-context';
import { mapStage, onboardingStage } from './store-detail';

const A = 'aaaaaaaa-1111-4111-8111-aaaaaaaaaaaa';
const B = 'bbbbbbbb-2222-4222-8222-bbbbbbbbbbbb';

function store(id: string, overrides: Partial<SwitchableStore> = {}): SwitchableStore {
  return {
    id,
    name: `매장 ${id.slice(0, 1)}`,
    onboardingState: 'STORE_ACTIVE',
    mapState: 'MATCH_CONFIRMED',
    // 🔒 확정 상태의 기본값은 **참조를 동반한다** — 실물 데이터가 그렇다(전이표의
    //    `(SUGGESTED, CONFIRM)` 이 두 컬럼을 한 문장에서 쓴다). 여기서 `null` 로 두면
    //    "확정인데 좌표를 모르는" 제품이 만들 수 없는 매장을 기본값으로 삼게 된다.
    mapPlaceRef: 'place-1',
    ...overrides,
  };
}

describe('selectStore', () => {
  it('🔒 저장된 선택이 있으면 그것을 본다 — 첫 매장이 아니다', () => {
    // 이 한 줄이 E0 의 존재 이유다. 이전에는 화면 5곳이 `stores[0]` 를 하드코딩해
    // 다점포 점주가 2호점을 **영원히** 볼 수 없었다.
    expect(selectStore([store(A), store(B)], B)?.id).toBe(B);
  });

  it('선택이 없으면 첫 매장', () => {
    expect(selectStore([store(A), store(B)], null)?.id).toBe(A);
  });

  it('🔒 선택이 목록에 없으면 조용히 첫 매장으로 되돌아간다', () => {
    // 권한 회수·이관·삭제로 접근이 끊기면 쿠키만 남는다. 그때 null 을 주면 점주는
    // 아무 화면도 못 보고 이유도 모른다.
    expect(selectStore([store(A)], B)?.id).toBe(A);
    expect(selectStore([store(A)], 'garbage')?.id).toBe(A);
  });

  it('매장이 없으면 null', () => {
    expect(selectStore([], A)).toBeNull();
  });
});

describe('storeBadge', () => {
  it('🔒 "사용 중" 판정이 백엔드 게이트 1단과 같은 술어다', () => {
    // `feature_gate.py`: `onboarding_state != STORE_ACTIVE → store_not_active`.
    // 화면이 다른 기준을 쓰면 열려 보이는 매장을 눌렀을 때 403 이 난다.
    expect(storeBadge(store(A)).unlocked).toBe(true);
    for (const state of ['STORE_DRAFT', 'REVIEW_REQUIRED', 'STORE_FAILED_RETRYABLE']) {
      expect(storeBadge(store(A, { onboardingState: state })).unlocked, state).toBe(false);
    }
  });

  it('지도 확인이 남았으면 그렇게 말한다', () => {
    const badge = storeBadge(store(A, { onboardingState: 'STORE_DRAFT', mapState: 'MATCH_PENDING' }));
    expect(badge.tone).toBe('wait');
    expect(badge.hint).toContain('지도');
  });

  it('🔒 위치를 확정했으면 본문 단계 이름으로 남은 일을 말한다 [F13]', () => {
    // '등록 완료만 남았습니다'는 본문에 없는 단계 이름이었고 결제 등록을 빠뜨렸다(R19).
    // 머리 배지는 결제 여부를 모르므로, 결제를 마친 점주에게도 틀리지 않게 순서로 말한다(R4).
    const badge = storeBadge(store(A, { onboardingState: 'STORE_DRAFT', mapState: 'MATCH_CONFIRMED' }));
    expect(badge.hint).not.toContain('지도에서');
    expect(badge.hint).toContain('결제 등록');
    expect(badge.hint).toContain('등록 확정');
    expect(badge.hint).not.toContain('등록 완료');
    // 🔒 등록 확정은 확실히 남은 일이다 — '확인해 주세요'로 흐리지 않는다(webapp-upgrade R4).
    expect(badge.hint).toContain('남았습니다');
    expect(badge.hint).not.toContain('확인해 주세요');
  });

  it('🔒 확정이라면서 좌표를 모르면 확정으로 세지 않는다', () => {
    // 2026-08-21 — 이 조합은 제품이 만들 수 없지만, 시드·마이그레이션·수기 수정은
    // 만들 수 있다. 그때 화면들이 **서로 다른 답**을 내는 것이 원래 결함이었다.
    // ⚠️ webapp-upgrade F3 이후 등록 단계와 업장 상세 본문은 위치 상태만 보는 `commitLocationReady`
    //    (백엔드 확정 조건과 같음)를 쓰고, 이 배지는 좌표 참조까지 요구하는 `isMapConfirmed`를 그대로 쓴다.
    //    따라서 이 조합에서는 배지와 본문이 다르게 말한다(webapp-upgrade R3, 남은 문제).
    const badge = storeBadge(
      store(A, { onboardingState: 'STORE_DRAFT', mapState: 'MATCH_CONFIRMED', mapPlaceRef: null }),
    );
    expect(badge.hint).toContain('지도에서');
  });

  it('🔒 도달 불가로 선언된 상태도 위장하지 않는다 [R9]·[R10]', () => {
    // enum 에만 있고 어떤 전이도 목적지로 쓰지 않는 값들이다. 그래도 분기가 필요한
    // 이유는, 값이 오면 화면이 조용히 else 로 떨어져 "등록 진행 중"으로 위장하기 때문이다.
    expect(storeBadge(store(A, { onboardingState: 'STORE_FAILED_RETRYABLE' })).tone).toBe('err');
    expect(storeBadge(store(A, { onboardingState: 'STORE_DRAFT', mapState: 'MATCH_MANUAL_REVIEW' })).tone).toBe('wait');
  });

  it('🔒 위치 검토는 등록 검토와 다른 이름이고, 업장 상세의 지도 상태 이름을 쓴다 [R18]', () => {
    const badge = storeBadge(store(A, { onboardingState: 'STORE_DRAFT', mapState: 'MATCH_MANUAL_REVIEW' }));
    expect(badge.label).toBe(mapStage('MATCH_MANUAL_REVIEW').label);
    expect(badge.hint).toBe(mapStage('MATCH_MANUAL_REVIEW').what);
    expect(badge.label).not.toBe(onboardingStage('REVIEW_REQUIRED').label);
  });

  it('🔒 머리의 매장 배지는 등록 진행 행·업장 상세 배지와 같은 이름을 쓴다 [R12]', () => {
    // 한 화면에서 같은 상태가 '등록 실패'와 '확정 실패'로 갈리면 점주는 두 가지 일로 읽는다.
    for (const state of ['STORE_FAILED_RETRYABLE', 'REVIEW_REQUIRED']) {
      expect(storeBadge(store(A, { onboardingState: state })).label, state).toBe(onboardingStage(state).label);
    }
  });

  it('모르는 상태를 "사용 중"으로 열지 않는다', () => {
    // 🔒 모름은 허용이 아니다. 백엔드가 새 상태를 추가해도 화면이 먼저 열리지 않는다.
    expect(storeBadge(store(A, { onboardingState: 'SOMETHING_NEW' })).unlocked).toBe(false);
  });
});

describe('isSwitchableTo', () => {
  it('목록 안의 UUID 만 받는다', () => {
    const stores = [store(A), store(B)];
    expect(isSwitchableTo(stores, B)).toBe(true);
    // 🔒 목록 밖 매장으로는 전환할 수 없다 — 백엔드가 403 을 주겠지만, 브라우저가
    //    보낸 값을 그대로 쿠키에 심으면 그 뒤 모든 조회가 403 이 되고 점주는 갇힌다.
    expect(isSwitchableTo(stores, 'cccccccc-3333-4333-8333-cccccccccccc')).toBe(false);
    expect(isSwitchableTo(stores, 'not-a-uuid')).toBe(false);
    expect(isSwitchableTo(stores, null)).toBe(false);
    expect(isSwitchableTo(stores, 42)).toBe(false);
  });
});
