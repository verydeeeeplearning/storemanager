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
 * 후보 주소가 점주가 입력한 주소와 글자로 같은지 (webapp-upgrade F12).
 *
 * 🔒 공백만 정리하고 비교한다. '서울특별시'와 '서울'처럼 표기만 다른 같은 곳이 있으므로,
 *    같지 않다는 결과를 '다른 곳'으로 말하지 않는다. 화면은 같을 때만 표시한다.
 */
export function matchesEnteredAddress(
  entered: string | null | undefined,
  candidate: string | null | undefined,
): boolean {
  const normalize = (value: string | null | undefined) => (value ?? '').trim().replace(/\s+/g, ' ');
  const a = normalize(entered);
  return a !== '' && a === normalize(candidate);
}

/** 등록 확정의 조건 하나. 끝난 조건도 목록에 남겨 무엇이 끝났는지 함께 보여 준다. */
export type CommitCondition = {
  readonly key: 'location' | 'payment';
  /** 조건 이름 — 첫 안내·등록 진행·업장 상세가 같은 이름(위치 확정·결제 등록)을 쓴다. */
  readonly text: string;
  readonly done: boolean;
  /** 이 조건을 채우러 가는 곳. 위치는 같은 화면의 지도 구역, 결제는 결제 화면이다. */
  readonly href: string;
};

/**
 * 등록 확정을 막고 있는 것 — **해제 조건**으로 적는다.
 *
 * 🔒 잠긴 이유를 말하지 않고 버튼만 흐리면 점주는 무엇을 해야 하는지 알 수 없다(`42` §3).
 * 🔒 완료된 매장에는 조건이 없다. 막는 것이 없다고 다시 확정할 수 있다는 뜻은 아니다.
 */
/**
 * 서버가 등록 확정을 허락할 위치 조건 — 백엔드 `commit_store` 의 `map_state != MATCH_CONFIRMED`
 * 거절을 그대로 따른다.
 *
 * 🔒 **등록 확정 흐름은 모두 이것을 쓴다**(조건 목록·3단계 표시·두 화면의 확정 버튼). 2026-10-31
 *    사용자 결정(webapp-upgrade R16) 전에는 등록 진행 보드만 `isMapConfirmed`(참조까지 요구)를 써서,
 *    참조가 빈 매장을 업장 상세는 확정 가능, 보드는 확정 불가로 서로 다르게 말했다.
 * 🔒 같은 상태에서 지도 상태표에 나가는 전이가 없으므로 위치 재선택도 이 조건에서 닫힌다.
 *    좌표 참조가 필요한 표시(매장 설정 목록·매장 배지)는 계속 `isMapConfirmed` 를 쓴다.
 */
export function commitLocationReady(store: Pick<OnboardingStore, 'mapState'>): boolean {
  return store.mapState === 'MATCH_CONFIRMED';
}

export function commitBlockers(store: OnboardingStore, paid: boolean): readonly CommitCondition[] {
  if (store.onboardingState === 'STORE_ACTIVE') return [];
  return [
    {
      key: 'location',
      text: '위치 확정',
      done: commitLocationReady(store),
      href: '#store-detail-map-title',
    },
    { key: 'payment', text: '결제 등록', done: paid, href: '/settings/billing' },
  ];
}

/** 이 매장을 지금 확정할 수 있는가. */
export function canCommit(store: OnboardingStore, paid: boolean): boolean {
  return (
    store.onboardingState !== 'STORE_ACTIVE' &&
    commitBlockers(store, paid).every((condition) => condition.done)
  );
}

export type RegistrationStepKey = 'location' | 'payment' | 'commit';

/**
 * 등록 보드의 매장 행에 그리는 3단계 — 이미 있는 상태값에서 만든다. 새 상태를 지어내지 않는다.
 *
 * 🔒 위치는 `commitLocationReady` 가 판정한다. 확정 버튼(`canCommit`)과 같은 질문이어야 단계
 *    표시와 버튼 잠금, 업장 상세의 조건 목록이 서로 다른 답을 내지 않는다. 모두 끝났으면 마지막 단계에 머문다.
 */
export function registrationSteps(
  store: OnboardingStore,
  paid: boolean,
): { steps: readonly { key: RegistrationStepKey; label: string; done: boolean }[]; current: RegistrationStepKey } {
  const steps = [
    { key: 'location', label: '위치 확정', done: commitLocationReady(store) },
    { key: 'payment', label: '결제 등록', done: paid },
    { key: 'commit', label: '등록 확정', done: store.onboardingState === 'STORE_ACTIVE' },
  ] as const;
  return { steps, current: steps.find((step) => !step.done)?.key ?? 'commit' };
}

/**
 * 매장 입력의 길이 상한 — 백엔드 `StoreCreateBody`(이름 200·주소 500)와 지도 검색어(200)와 같다.
 *
 * 🔒 화면에 상한이 없으면 넘친 입력은 422 로 돌아오고, 같은 내용으로는 몇 번을 보내도 실패한다.
 */
export const STORE_INPUT_MAX = { name: 200, address: 500, query: 200 } as const;

/**
 * 실패 문구 — 응답 상태에 따라 **다음 행동**을 다르게 적는다.
 *
 * 🔒 서버 문제(5xx·연결 실패)는 입력이 남아 있다고 말한다. 처음부터 다시 등록하면 같은 매장이
 *    둘이 되고, 과금이 매장 단위라 그게 곧 이중 청구다.
 */
export function failureMessage(status: number, what: string): string {
  if (status === 401) return `${what} 로그인이 만료되었습니다. 다시 로그인한 뒤 시도해 주세요.`;
  // 🔒 매장 등록·위치·확정은 owner·hq_admin 만 할 수 있고, 둘 다 '본사 관리자'로 표시된다.
  if (status === 403) return `${what} 매장 등록은 본사 관리자만 할 수 있습니다. 본사 관리자 계정으로 진행해 주세요.`;
  // 🔒 409 는 결제 미등록·위치 미확정에도 온다. 새 매장 등록 경로는 화면을 다시 불러오지 않는다.
  if (status === 409) return `${what} 결제나 위치 확인이 아직 끝나지 않았거나 이미 처리된 요청입니다. 남은 조건을 확인해 주세요.`;
  if (status === 422) return `${what} 입력한 내용을 확인해 주세요. 같은 내용으로 다시 보내도 결과가 같습니다.`;
  return `${what} 잠시 후 다시 시도해 주세요. 입력한 내용은 그대로 있습니다.`;
}

export function findStore(
  stores: readonly OnboardingStore[],
  storeId: string,
): OnboardingStore | null {
  return stores.find((store) => store.id === storeId) ?? null;
}
