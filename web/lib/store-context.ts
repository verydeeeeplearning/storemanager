import { isMapConfirmed } from '@/lib/onboarding-status';
import { mapStage, onboardingStage } from '@/lib/store-detail';

/**
 * 매장 컨텍스트 `E0` — 어느 매장을 보고 있는가 (`SPEC_화면_배선` §7.5 · 스토리보드 `E0`).
 *
 * 🔴 **무엇이 있었나 (2026-08-17)**: 점주 화면 5곳이 전부 `status.stores[0]` 로 **첫 매장을
 *    하드코딩**하고 있었다. 다점포 점주는 2호점을 **영원히 볼 수 없었다** — 화면은 정상으로
 *    보이고 오류도 없다. 그냥 늘 같은 매장이다.
 *
 * 설계(`42` §1.1·§3)가 매장 스위처를 **상시 셸**에 둔 이유가 이것이다:
 * *"다점포 운영자의 1순위 조작. 업장별 상태를 배지로 함께 보여 **왜 이 매장은 기능이
 * 잠겨 있는지**를 전환 시점에 바로 알게 한다."*
 */

/** 🔒 `httpOnly` 다 — 서버만 읽는다. 클라이언트는 전환 API 로만 바꾼다. */
export const STORE_COOKIE = 'storeos_store';

export type SwitchableStore = {
  readonly id: string;
  readonly name: string;
  readonly onboardingState: string;
  readonly mapState: string;
  /** 🔒 `isMapConfirmed` 가 요구한다 — 확정 판정을 여기서 다시 쓰지 않기 위해 들고 다닌다. */
  readonly mapPlaceRef: string | null;
};

/**
 * 지금 보고 있는 매장.
 *
 * 🔒 **선택이 목록에 없으면 조용히 첫 매장으로 되돌아간다.** 매장 접근이 끊기거나
 *    (권한 회수·이관) 삭제되면 쿠키만 남는데, 그때 `null` 을 주면 점주는 **아무 화면도
 *    못 보고** 이유도 모른다. 자가 치유가 맞다 — 대신 어느 매장인지는 항상 화면에 뜬다.
 */
export function selectStore<T extends { readonly id: string }>(
  stores: readonly T[],
  selectedId: string | null | undefined,
): T | null {
  if (stores.length === 0) return null;
  return stores.find((store) => store.id === selectedId) ?? stores[0];
}

/** Keep every explicit task target, with the workspace selection as the initial target. */
export function selectedStoreFirst<T extends { readonly id: string }>(stores: readonly T[], selectedId: string | null): readonly T[] {
  const selected = stores.find((store) => store.id === selectedId);
  return selected ? [selected, ...stores.filter((store) => store.id !== selectedId)] : stores;
}

export type StoreBadge = {
  /** 배지 문구. 설계의 `CLAIM_ACTIVE`·`LOCKED_PENDING` 자리다. */
  readonly label: string;
  readonly tone: 'done' | 'wait' | 'err';
  /** 왜 이 상태인지 — 전환 시점에 바로 알게 하는 것이 이 화면의 목적이다. */
  readonly hint: string;
  /** 기능이 열려 있는가. 백엔드 게이트 1단(`store_not_active`)과 같은 술어다. */
  readonly unlocked: boolean;
};

/**
 * 매장 상태 배지.
 *
 * 🔒 **술어를 백엔드와 맞춘다.** `feature_gate.py` 의 1단은
 *    `onboarding_state != STORE_ACTIVE → store_not_active` 다. 화면이 다른 기준으로
 *    "사용 가능"을 그리면, 열려 보이는 매장을 눌렀을 때 403 이 난다(§0 의 오류 계열).
 *
 * ⚠️ `MATCH_MANUAL_REVIEW`·`STORE_FAILED_RETRYABLE` 는 **enum 에만 있고 어떤 전이도
 *    목적지로 쓰지 않는다**([R9]·[R10] 존치 결정). 그래도 그리는 이유는, 그 값이 오면
 *    화면이 조용히 `else` 로 떨어져 *"등록 진행 중"* 으로 위장하기 때문이다.
 */
export function storeBadge(store: SwitchableStore): StoreBadge {
  if (store.onboardingState === 'STORE_ACTIVE') {
    return { label: '사용 중', tone: 'done', hint: '모든 기능을 쓸 수 있습니다.', unlocked: true };
  }
  // 🔒 이름은 등록 진행 행·업장 상세의 배지(`store-detail.ts` onboardingStage·mapStage)에서 가져온다 —
  //    같은 화면에서 한 상태를 두 이름으로 부르면 점주가 다른 일로 읽는다(webapp-upgrade R12·R18, 2026-10-31).
  if (store.onboardingState === 'STORE_FAILED_RETRYABLE') {
    const { label } = onboardingStage(store.onboardingState);
    return { label, tone: 'err', hint: '등록 확정에 실패했습니다. 다시 확정해 주세요.', unlocked: false };
  }
  if (store.onboardingState === 'REVIEW_REQUIRED') {
    const { label } = onboardingStage(store.onboardingState);
    return { label, tone: 'wait', hint: '자동으로 확정할 수 없어 사람이 확인하고 있습니다.', unlocked: false };
  }
  // 위치 검토는 등록 검토와 다른 일이다 — 지도 상태의 이름과 안내를 쓴다.
  if (store.mapState === 'MATCH_MANUAL_REVIEW') {
    const { label, what } = mapStage(store.mapState);
    return { label, tone: 'wait', hint: what, unlocked: false };
  }
  if (isMapConfirmed(store)) {
    return { label: '등록 진행 중', tone: 'wait', hint: '위치 확정은 끝났습니다. 결제 등록 뒤 등록 확정이 남았습니다.', unlocked: false };
  }
  return {
    label: '등록 진행 중',
    tone: 'wait',
    // 설계 원문: "등록 진행 중 — 지도 확인이 남았어요"
    hint: '지도에서 위치 확인이 남았습니다.',
    unlocked: false,
  };
}

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

/** 전환 요청 본문 검증. 목록 밖 id 는 받지 않는다. */
export function isSwitchableTo(stores: readonly { readonly id: string }[], candidate: unknown): boolean {
  return (
    typeof candidate === 'string'
    && UUID.test(candidate)
    && stores.some((store) => store.id === candidate)
  );
}
