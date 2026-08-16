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
  const parsed = new Date(ddayAt);
  if (Number.isNaN(parsed.getTime())) return ddayAt;
  return new Intl.DateTimeFormat('ko-KR', {
    timeZone: 'Asia/Seoul',
    year: 'numeric',
    month: 'long',
    day: 'numeric',
  }).format(parsed);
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
