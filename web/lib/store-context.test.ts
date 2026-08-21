import { describe, expect, it } from 'vitest';

import { isSwitchableTo, selectStore, storeBadge, type SwitchableStore } from './store-context';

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

  it('지도가 끝났으면 남은 것이 등록 완료임을 말한다', () => {
    const badge = storeBadge(store(A, { onboardingState: 'STORE_DRAFT', mapState: 'MATCH_CONFIRMED' }));
    expect(badge.hint).not.toContain('지도에서');
    expect(badge.hint).toContain('등록 완료');
  });

  it('🔒 확정이라면서 좌표를 모르면 확정으로 세지 않는다', () => {
    // 2026-08-21 — 이 조합은 제품이 만들 수 없지만, 시드·마이그레이션·수기 수정은
    // 만들 수 있다. 그때 화면들이 **서로 다른 답**을 내는 것이 원래 결함이었다.
    // 이제 판정이 하나(`isMapConfirmed`)이므로 전 화면이 같은 쪽으로 떨어진다.
    const badge = storeBadge(
      store(A, { onboardingState: 'STORE_DRAFT', mapState: 'MATCH_CONFIRMED', mapPlaceRef: null }),
    );
    expect(badge.hint).toContain('지도에서');
  });

  it('🔒 도달 불가로 선언된 상태도 위장하지 않는다 [R9]·[R10]', () => {
    // enum 에만 있고 어떤 전이도 목적지로 쓰지 않는 값들이다. 그래도 분기가 필요한
    // 이유는, 값이 오면 화면이 조용히 else 로 떨어져 "등록 진행 중"으로 위장하기 때문이다.
    expect(storeBadge(store(A, { onboardingState: 'STORE_FAILED_RETRYABLE' })).tone).toBe('err');
    expect(storeBadge(store(A, { onboardingState: 'STORE_DRAFT', mapState: 'MATCH_MANUAL_REVIEW' })).label)
      .toBe('확인 중');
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
