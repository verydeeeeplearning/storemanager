/**
 * `/v1/onboarding/status` 파서 + 유예 상태 판정 (PLAN_49 M1.3 · `23` §2.1 · `31` §1).
 *
 * 🔒 **D-day 를 여기서 계산하지 않는다.** `23` §2.1 — *"서버 설정값으로 외부화하고 응답에
 *    절대시각으로만 내려준다(클라이언트 계산 금지)."* 브라우저가 세면 기기 시계를 바꿔
 *    유예를 늘릴 수 있다. `daysRemaining` 도 서버가 준 값을 그대로 쓴다.
 *
 * 🔒 **잠금 여부는 `workspaceState` 하나로 판정한다.** `daysRemaining <= 0` 으로 우리가
 *    다시 판정하면 서버의 lazy 평가(`23` [L4])와 두 곳에서 같은 결정을 하게 되고,
 *    어긋나는 순간 화면과 API 가 서로 다른 말을 한다.
 *
 * 🔒 **D-13 임계값을 클라이언트에 박지 않는다.** 그 값은 `GracePolicy.notice_days_remaining`
 *    (env 로 바뀐다)이고 [R2] 로 해석도 미확정이다. 배너는 그래서 임계값을 쓰지 않는다 —
 *    `31` [C3-c] 가 요구하는 것은 *"D-13 이전에는 차단 경고가 아니라 Benefit 톤"* 이고,
 *    체험 구간 전체를 Benefit 톤으로 두면 그 요구를 어길 수 없다. D-13 **1회 팝업**([C2])은
 *    배너가 아니라 서버 배치의 몫이다(`23` [L4]).
 */

import { displayDate } from './display-date';

export type GraceState = 'TRIAL' | 'PAYMENT_REQUIRED' | 'ACTIVE';

export type MapCandidate = {
  placeRef: string;
  name: string;
  address: string | null;
  /** 판단 근거 — 자동 주소검색 / 자동 상호검색 / 사용자 직접 검색 (`31` §2.2). */
  origin: string;
};

export type OnboardingStore = {
  id: string;
  name: string;
  address: string | null;
  mapState: string;
  onboardingState: string;
  mapPlaceRef: string | null;
  /** 🔒 **제시이지 확정이 아니다.** 확정은 `mapPlaceRef` + `MATCH_CONFIRMED` 다. */
  candidates: MapCandidate[];
  /**
   * 자동 지도 검색이 **끝났는지** (`31` §2.2).
   *
   * 🔒 `MATCH_PENDING` 하나로는 "아직 안 돌았다"와 "돌았는데 못 찾았다"가 구분되지
   *    않는다. 구분 없이 폴링하면 실패한 검색을 영원히 기다린다 — 그리고 그 화면은
   *    오류를 내지 않으므로 사용자는 기다리면 될 줄 안다.
   *
   * 🔒 서버가 말해 주지 않으면 **끝난 것으로 본다**(기본값 `true`). 모르는 채로 폴링을
   *    켜는 쪽이 더 나쁘다 — 멈출 근거가 영영 오지 않는다.
   */
  mapSearchAttempted: boolean;
};

export type OnboardingStatus = {
  workspaceState: string;
  ddayAt: string;
  daysRemaining: number;
  billingState: string;
  billableStores: number;
  stores: OnboardingStore[];
};

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function text(value: unknown): string | null {
  return typeof value === 'string' && value.length > 0 ? value : null;
}

function parseCandidates(value: unknown): MapCandidate[] | null {
  if (value === undefined) return [];
  if (!Array.isArray(value)) return null;
  const out: MapCandidate[] = [];
  for (const item of value) {
    const candidate = record(item);
    const placeRef = candidate ? text(candidate.placeRef) : null;
    const name = candidate ? text(candidate.name) : null;
    const origin = candidate ? text(candidate.origin) : null;
    if (!placeRef || !name || !origin) return null;
    out.push({ placeRef, name, address: text(candidate!.address), origin });
  }
  return out;
}

/** 매장 배열 파싱. 하나라도 불완전하면 **전체를 버린다**(부분 렌더링 금지). */
export function parseStores(value: unknown): OnboardingStore[] | null {
  if (!Array.isArray(value)) return null;
  const stores: OnboardingStore[] = [];
  for (const item of value) {
    const store = record(item);
    const id = store ? text(store.id) : null;
    const name = store ? text(store.name) : null;
    const mapState = store ? text(store.mapState) : null;
    const onboardingState = store ? text(store.onboardingState) : null;
    if (!id || !name || !mapState || !onboardingState) return null;
    const candidates = parseCandidates(store!.candidates);
    if (candidates === null) return null;
    stores.push({
      id,
      name,
      address: text(store!.address),
      mapState,
      onboardingState,
      mapPlaceRef: text(store!.mapPlaceRef),
      candidates,
      mapSearchAttempted: store!.mapSearchAttempted !== false,
    });
  }
  return stores;
}

export function parseOnboardingStatus(value: unknown): OnboardingStatus | null {
  const root = record(value);
  if (!root) return null;
  const workspaceState = text(root.workspaceState);
  const ddayAt = text(root.ddayAt);
  const daysRemaining = typeof root.daysRemaining === 'number' && Number.isFinite(root.daysRemaining)
    ? root.daysRemaining
    : null;
  const billing = record(root.billing);
  const billingState = billing ? text(billing.state) : null;
  const rawStores = Array.isArray(root.stores) ? root.stores : null;
  // 🔒 하나라도 없으면 **아무것도 돌려주지 않는다.** 반쯤 그린 화면은 "결제 필요"를
  //    숨긴 채 진행 중처럼 보이고, 점주는 잠금을 모른 채 D-day 를 넘긴다.
  if (!workspaceState || !ddayAt || daysRemaining === null || !billingState || !rawStores) {
    return null;
  }

  const stores = parseStores(rawStores);
  if (stores === null) return null;

  const billableStores =
    billing && typeof billing.billableStores === 'number' ? billing.billableStores : 0;

  return { workspaceState, ddayAt, daysRemaining, billingState, billableStores, stores };
}

export function graceState(status: OnboardingStatus): GraceState {
  if (status.workspaceState === 'PAYMENT_REQUIRED') return 'PAYMENT_REQUIRED';
  if (status.workspaceState === 'ONBOARDING_ACTIVE') return 'ACTIVE';
  // 🔒 모르는 상태는 **체험(잠긴 쪽)** 으로 떨어뜨린다. 활성으로 떨어뜨리면 새 상태가
  //    생길 때마다 게이트가 조용히 열린다.
  return 'TRIAL';
}

/** KST 절대시각을 사람이 읽는 날짜로. 🔒 남은 일수를 여기서 다시 세지 않는다. */
export function formatDday(ddayAt: string): string {
  return displayDate(ddayAt) ?? ddayAt;
}

/**
 * 자동 지도 검색이 **아직 진행 중인지** (`31` §2.2).
 *
 * 🔒 두 조건을 **모두** 본다. `MATCH_PENDING` 만 보면 검색이 끝났는데 후보가 없는 매장을
 *    영원히 "찾는 중"으로 표시하고, `mapSearchAttempted` 만 보면 확정된 매장까지 잡는다.
 */
export function mapSearchInProgress(store: OnboardingStore): boolean {
  return store.mapState === 'MATCH_PENDING' && !store.mapSearchAttempted;
}

/**
 * 이 매장의 **지도 위치가 확정됐는가** — 이 질문의 유일한 답이다.
 *
 * 🔴 **2026-08-21 — 같은 질문에 답하는 술어가 셋이었다** (실측).
 *
 * | 어디 | 무엇을 물었나 |
 * |---|---|
 * | 백엔드 `commit_store` | `map_state == 'MATCH_CONFIRMED'` |
 * | `StoreRegistrationBoard` | `mapState === 'MATCH_CONFIRMED'` |
 * | `settings/stores` | **`mapPlaceRef !== null`** |
 *
 * 실물 데이터에서는 셋이 늘 일치한다 — 확정에 이르는 길은 전이표의 `(SUGGESTED, CONFIRM)`
 * 하나뿐이고 그 writer 가 두 컬럼을 **한 문장에서** 쓰기 때문이다. 그래서 이 발산은
 * 아무 테스트도 잡지 못했다: 픽스처도 둘을 늘 같이 심는다.
 *
 * 드러난 것은 **제품이 만들 수 없는 행**(시드의 raw INSERT)이 들어왔을 때였다. 그때
 * `/settings/stores` 는 12곳 전부에 "🔒 지도 확인 전입니다" 를 붙였고, 같은 데이터를 보는
 * 등록 보드는 확정이라고 말했다 — **두 화면이 서로를 반박했다.**
 *
 * 🔒 **보수적인 쪽으로 합친다**(둘 다 요구). 확정이라면서 어느 좌표인지 모르는 상태를
 *    "확정"으로 부르면, 그 값을 쓰는 다음 화면이 빈 참조를 들고 가게 된다.
 *
 * ⚠️ 인자는 `OnboardingStore` 가 아니라 **실제로 읽는 두 필드**다. 매장 스위처가 쓰는
 *    `SwitchableStore` 처럼 더 좁은 타입도 이 판정을 공유해야 하기 때문이다 — 타입을
 *    넓게 요구하면 좁은 호출자가 자기 술어를 손으로 다시 쓰게 된다(그게 4번째 자리였다).
 */
export function isMapConfirmed(store: {
  readonly mapState: string;
  readonly mapPlaceRef: string | null;
}): boolean {
  return store.mapState === 'MATCH_CONFIRMED' && store.mapPlaceRef !== null;
}

/**
 * 등록 상태의 사람 이름.
 *
 * 🔴 업장 관리 배지가 `STORE_ACTIVE` 를 **그대로** 그리고 있었다(2026-08-21 실측).
 *    내부 enum 을 사용자에게 보여주는 것은 오류가 아니라 **누락**이라 아무 테스트도
 *    잡지 않는다 — `/store` 에 `F01` 이 떴던 것과 같은 형태다.
 *
 * 🔒 모르는 값은 원문을 그대로 둔다. 빈 배지는 "상태가 없다"로 읽힌다.
 */
export const STORE_STATE_LABEL: Record<string, string> = {
  STORE_DRAFT: '등록 중',
  STORE_ACTIVE: '운영 중',
  // 🔒 화면 머리·등록 진행과 같은 이름으로 시작한다(`onboardingStage`, webapp-upgrade F13).
  STORE_FAILED_RETRYABLE: '확정 실패 · 다시 확정',
  REVIEW_REQUIRED: '검토 필요',
};

/** `31` §2.2 — 확인 화면 도착 시 미완료면 스켈레톤 + 5s 폴링. */
export const MAP_POLL_INTERVAL_MS = 5_000;

/**
 * 폴링 상한.
 *
 * 🔒 **상한 없는 폴링을 두지 않는다.** 배경 작업은 최선 노력이라 프로세스가 죽으면
 *    스탬프가 영영 안 찍힌다. 그때 상한이 없으면 화면은 5초마다 영원히 서버를 두드리고,
 *    사용자는 오지 않을 결과를 기다린다. 상한에 닿으면 직접 검색으로 안내한다.
 */
export const MAP_POLL_MAX_ATTEMPTS = 12;

export function shouldPollMapSearch(stores: OnboardingStore[], attempts: number): boolean {
  return attempts < MAP_POLL_MAX_ATTEMPTS && stores.some(mapSearchInProgress);
}

/**
 * **손이 가야 하는 매장** — 등록이 끝나지 않은 것 (2026-08-26).
 *
 * 🔒 판정은 `STORE_ACTIVE` 하나로 한다. 보드가 배지를 그릴 때 쓰는 것과 **같은 질문**
 *    이어야 요약 숫자와 목록이 어긋나지 않는다 — 같은 질문을 화면마다 손으로 물으면
 *    그중 하나가 다른 답을 낸다(이 파일 `isMapConfirmed` 주석의 실측이 그것이다).
 */
export function needsAttention(stores: OnboardingStore[]): OnboardingStore[] {
  return stores.filter((store) => store.onboardingState !== 'STORE_ACTIVE');
}

/**
 * 확인이 필요한 매장을 **앞으로**. 그 안에서는 받은 순서를 지킨다.
 *
 * 🔒 **빼지 않고 옮기기만 한다.** 완료된 매장을 감추면 "내 매장이 사라졌다" 가 된다.
 * ⚠️ 원본 배열을 뒤집지 않는다(`toSorted` 가 아니라 두 갈래를 이어 붙인다) — 호출자가
 *    같은 배열로 숫자를 세고 있어서, 여기서 제자리 정렬하면 그 숫자의 근거가 흔들린다.
 */
export function sortByAttention(stores: OnboardingStore[]): OnboardingStore[] {
  const attention = needsAttention(stores);
  const done = stores.filter((store) => store.onboardingState === 'STORE_ACTIVE');
  return [...attention, ...done];
}
