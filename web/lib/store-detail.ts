import type { OnboardingStore } from '@/lib/onboarding-status';

/**
 * `C7a` 업장 상세 — 이 매장이 **어느 단계에 있고 무엇이 막고 있는가**
 * (스토리보드 `C7a` · `SPEC_화면_배선` §7.9 · `31` §3 · `22` §4.2).
 *
 * ## 🔴 보드가 말하지 못하던 것
 *
 * 등록 보드(`StoreRegistrationBoard`)는 `onboardingState` 를 `=== 'STORE_ACTIVE'` 로만
 * 본다. 그래서 **`STORE_FAILED_RETRYABLE` 과 `REVIEW_REQUIRED` 인 매장이 자기 지도
 * 상태로 표시된다** — 확정에 실패한 매장이 "위치 확정"으로 보이고, 점주는 왜 다음으로
 * 못 가는지 알 방법이 없다. 오류가 아니라 **누락**이라 어떤 테스트도 잡지 못했다.
 *
 * ## 설계에서 만들 수 없어 뺀 것
 *
 * | 설계 | 왜 못 만드나 |
 * |---|---|
 * | **진행 이력(시각 순)** | `GET /v1/onboarding/stores` 가 돌려주는 `StoreDTO` 에 **시각 필드가 하나도 없다.** `mapSearchAttempted` 는 불리언이다. 이력을 그리려면 지어내야 하므로 그리지 않고, 없다고 말한다 |
 * | **이 업장 등록 취소** | `DELETE /v1/onboarding/stores/{id}` 가 **없다** |
 * | 동의 재발송 · 명의자 · 사업자등록번호 · `claim_type` | [D10] 으로 전부 소멸 |
 */

export type Stage = {
  readonly label: string;
  /** `state-badge--*` 색조. */
  readonly tone: 'sys' | 'user' | 'wait' | 'done' | 'error';
  /** 이 상태가 무슨 뜻인지 — 사용자가 다음 행동을 고를 수 있게. */
  readonly what: string;
};

const ONBOARDING_STAGE: Record<string, Stage> = {
  STORE_DRAFT: {
    label: '등록 진행 중',
    tone: 'sys',
    what: '위치를 확정하고 결제를 등록하면 이 매장의 기능이 열립니다.',
  },
  STORE_ACTIVE: {
    label: '등록 완료',
    tone: 'done',
    what: '이 매장의 기능이 열려 있습니다.',
  },
  STORE_FAILED_RETRYABLE: {
    label: '확정 실패',
    tone: 'error',
    // 🔒 **다시 시도할 수 있다고 말한다.** 실패만 알리면 점주는 처음부터 다시 등록한다 —
    //    그러면 같은 매장이 두 개가 되고, 과금이 매장 단위라 그게 곧 이중 청구다.
    what: '등록 확정에 실패했습니다. 입력한 내용은 그대로 있으니 다시 확정해 주세요.',
  },
  REVIEW_REQUIRED: {
    label: '검토 필요',
    tone: 'wait',
    what: '자동으로 확정할 수 없어 사람이 확인하고 있습니다. 확인이 끝나면 알려드립니다.',
  },
};

const MAP_STAGE: Record<string, Stage> = {
  MATCH_PENDING: { label: '위치 확인 전', tone: 'sys', what: '아직 지도에서 위치를 찾지 못했습니다.' },
  MATCH_SUGGESTED: {
    label: '위치 확인 필요',
    tone: 'user',
    // 🔒 후보 제시는 확정이 아니다(ADR-05). 확정은 사용자 액션으로만 일어난다.
    what: '찾은 후보 중에서 맞는 위치를 골라 주세요.',
  },
  MATCH_CONFIRMED: { label: '위치 확정', tone: 'done', what: '지도 위치가 확정되었습니다.' },
  MATCH_MANUAL_REVIEW: {
    label: '위치 검토 중',
    tone: 'wait',
    what: '위치를 자동으로 정하지 못해 확인하고 있습니다.',
  },
};

/**
 * 🔒 **모르는 상태를 "완료"로 접지 않는다.** 새 상태가 생겼을 때 완료로 떨어뜨리면 아직
 *    끝나지 않은 매장이 끝난 것처럼 보이고, 점주는 열리지 않을 기능을 기다린다. 모르면
 *    상태 코드를 그대로 보여 준다 — 못생겼지만 거짓말은 아니다.
 */
function stageOf(table: Record<string, Stage>, state: string): Stage {
  return table[state] ?? { label: state, tone: 'sys', what: '상태를 확인하고 있습니다.' };
}

export function onboardingStage(state: string): Stage {
  return stageOf(ONBOARDING_STAGE, state);
}

export function mapStage(state: string): Stage {
  return stageOf(MAP_STAGE, state);
}

/** 후보가 **왜** 제시됐는지 (`31` §2.2 판단 근거). 어느 화면도 보여 주지 않고 있었다. */
export function candidateOrigin(origin: string): string {
  switch (origin) {
    case 'AUTO_ADDRESS':
      return '주소로 자동 검색';
    case 'AUTO_NAME':
      return '상호로 자동 검색';
    case 'USER_SEARCH':
      return '직접 검색';
    default:
      return origin;
  }
}

/**
 * 등록 확정을 막고 있는 것 — **해제 조건**으로 적는다.
 *
 * 🔒 잠긴 이유를 말하지 않고 버튼만 흐리면 점주는 무엇을 해야 하는지 알 수 없다(`42` §3).
 */
export function commitBlockers(store: OnboardingStore, paid: boolean): readonly string[] {
  if (store.onboardingState === 'STORE_ACTIVE') return [];
  const blockers: string[] = [];
  if (store.mapState !== 'MATCH_CONFIRMED') blockers.push('지도에서 위치를 확정해 주세요.');
  if (!paid) blockers.push('결제 수단을 등록해 주세요.');
  return blockers;
}

/** 이 매장을 지금 확정할 수 있는가. */
export function canCommit(store: OnboardingStore, paid: boolean): boolean {
  return store.onboardingState !== 'STORE_ACTIVE' && commitBlockers(store, paid).length === 0;
}

export function findStore(
  stores: readonly OnboardingStore[],
  storeId: string,
): OnboardingStore | null {
  return stores.find((store) => store.id === storeId) ?? null;
}
