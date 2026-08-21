/**
 * 마진 **관찰 기록**의 생산자 쪽 규칙 (PLAN_54 C2 Phase 6).
 *
 * 🔴 `POST /v1/finance/margin-observations` 는 이미 완성돼 있었다 — 불변 스냅샷,
 *    결정론적 예외 탐지(`detect_margin_exceptions`), 알림함 카드 투영까지. 그런데
 *    **부르는 production 코드가 0곳**이었다(테스트만 불렀다). 그래서 운영에서
 *    `margin_snapshots` 는 영원히 비고, 마진 화면에서 손실 메뉴를 본 점주에게는
 *    **그 다음에 할 것이 없었다.** 이 레포가 이미 세 번 겪은 *"읽는 곳은 있는데 쓰는
 *    곳이 없다"* 의 반대 모양이다 — 여기서는 **쓰는 문이 있는데 아무도 두드리지 않았다.**
 *
 * 🔒 **읽기가 쓰지 않는다.** `GET /v1/finance/margins` 는 이 표를 절대 건드리지 않고
 *    (마이그레이션 `0066` 주석이 그렇게 못박았다), 기록은 **사람이 누른 순간**에만
 *    일어난다. DB 트리거도 그것을 요구한다 — `created_by` 가 현재 행위자여야 하고
 *    그 행위자가 매장 범위의 관리자 역할이어야 한다. 배치·크론은 이 문을 못 연다.
 */

export type ObservationResult = {
  readonly snapshotId: string;
  readonly observedAt: string;
  /** 이미 오늘 기록이 있어 새로 만들지 않았다. */
  readonly deduplicated: boolean;
  /** 알림함 카드가 된 수(= high impact). */
  readonly caseCount: number;
  /** 탐지된 예외 전체 수. 🔒 카드 수와 다르다. */
  readonly exceptionCount: number;
  readonly calculationStatus: 'complete' | 'partial' | 'blocked' | null;
};

/**
 * 하루·한 매장에 **하나**. 🔴 매장을 반드시 포함한다.
 *
 * 유일성 제약이 `(tenant_id, idempotency_key)` 라 매장이 빠지면 매장이 둘인 사업자가
 * 같은 날 두 번째 매장을 기록할 때 첫 매장의 기록에 부딪힌다 — 그런데 `request_hash`
 * 는 매장이 달라 다르므로 결과는 조용한 중복이 아니라 **409** 다. 백엔드 테스트가 쓰던
 * `f05:observation:2026-07-14` 가 정확히 그 모양이었다(테스트는 매장이 하나라 안 터진다).
 *
 * 🔒 하루 단위인 이유는 *동일 사건 1카드* 다(`42_정보구조_IA` §1.1). 누를 때마다 새
 *    스냅샷을 만들면 같은 손실 메뉴가 알림함에 여러 장으로 쌓인다.
 */
export function observationIdempotencyKey(storeId: string, businessDate: string): string {
  return `f05:observation:${storeId.trim()}:${businessDate.trim()}`;
}

export function observationBody(
  storeId: string,
  businessDate: string,
): { store_id: string; business_date: string; idempotency_key: string } | null {
  const store = storeId.trim();
  const date = businessDate.trim();
  if (!store || !date) return null;
  return {
    store_id: store,
    business_date: date,
    idempotency_key: observationIdempotencyKey(store, date),
  };
}

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

export function parseObservationResult(payload: unknown): ObservationResult | null {
  const row = record(payload);
  if (!row || typeof row.snapshot_id !== 'string' || typeof row.observed_at !== 'string') {
    return null;
  }
  const status = row.calculation_status;
  return {
    snapshotId: row.snapshot_id,
    observedAt: row.observed_at,
    deduplicated: row.deduplicated === true,
    caseCount: Array.isArray(row.projected_case_ids) ? row.projected_case_ids.length : 0,
    exceptionCount: Array.isArray(row.exceptions) ? row.exceptions.length : 0,
    calculationStatus:
      status === 'complete' || status === 'partial' || status === 'blocked' ? status : null,
  };
}

/** 🔒 못 읽는 시각을 조용히 "지금" 으로 바꾸지 않는다 — 원문을 그대로 보인다. */
function observedAtLabel(observedAt: string): string {
  const parsed = new Date(observedAt);
  if (Number.isNaN(parsed.getTime())) return observedAt;
  return new Intl.DateTimeFormat('ko-KR', {
    timeZone: 'Asia/Seoul',
    month: 'long',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).format(parsed);
}

/**
 * 기록 결과 한 문장.
 *
 * 🔒 **0 건도 말한다.** 아무 말이 없으면 점주는 실패한 줄로 읽는다.
 * 🔒 **카드가 되지 않은 예외를 숨기지 않는다.** 탐지는 됐지만 급하지 않아 알림함에
 *    올리지 않은 건이 있다 — 안 말하면 사라진 것으로 읽힌다(`briefing-scope` 의
 *    접힌 항목 문장과 같은 규칙).
 * 🔴 **이미 기록된 날이면 그 사실과 대가를 함께 말한다.** "기록했습니다" 만 돌려주면
 *    점주는 방금 넣은 매출이 이 근거에 포함된 줄로 읽는다 — 포함돼 있지 않다.
 */
export function observationSentence(result: ObservationResult): string {
  const head = result.deduplicated
    ? `이미 ${observedAtLabel(result.observedAt)} 에 기록한 근거입니다. 그 뒤 들어온 자료는 이 기록에 없습니다.`
    : '근거를 남겼습니다.';
  const cases =
    result.caseCount > 0
      ? `확인이 필요한 ${result.caseCount}건을 알림함으로 보냈습니다.`
      : '지금 바로 확인할 항목은 없습니다.';
  const folded = result.exceptionCount - result.caseCount;
  const tail = folded > 0 ? ` 덜 급한 ${folded}건은 이 기록 안에만 남겼습니다.` : '';
  return `${head} ${cases}${tail}`;
}

/**
 * 🔒 **409 에 "잠시 후 다시" 를 붙이지 않는다.** 열쇠가 결정론적이라(매장+날짜) 다시
 *    눌러도 같은 열쇠가 간다 — 새로 고침은 아무것도 바꾸지 못한다. 영구 차단을 일시
 *    장애처럼 말하면 점주는 오지 않을 "잠시 후" 를 기다린다.
 */
export function observationFailureMessage(status: number): string {
  if (status === 409) {
    return '이 날짜의 기록이 다른 날 자료에 묶여 있습니다. 새로 고쳐도 같은 결과라 확인이 필요합니다.';
  }
  if (status === 403) return '이 매장에 근거를 남길 권한이 없습니다.';
  if (status === 401) return '로그인이 만료되었습니다. 다시 로그인해 주세요.';
  if (status === 422 || status === 400) return '기록 조건이 올바르지 않습니다.';
  return '기록하지 못했습니다. 잠시 후 다시 시도해 주세요.';
}
