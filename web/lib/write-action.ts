/**
 * 쓰기 응답을 읽는 **한 자리** (PLAN_54 x1).
 *
 * ## 왜 이 모듈인가
 *
 * 🔴 이 레포의 쓰기 응답은 **봉투가 두 종류**다. 대부분은 `{item: …}` 인데 기능 봉투
 *    (`FeatureEnvelopeDTO` 계열 — 준비실 7경로·점검 세션 8경로)는 `{data: …}` 다.
 *    그런데 성공 판정 함수는 하나였고 그것이 `item` 만 봤다.
 *
 * 🔴 그 결과가 나쁜 이유는 **성공이 실패로 보이기 때문**이다. 백엔드는 201 로 만들어
 *    놓고, 화면은 "기록하지 못했습니다. 잠시 후 다시 시도해 주세요." 를 띄운다. 그리고
 *    그 "잠시 후" 는 오지 않는다 — 생성은 `request_hash` 로 멱등이라 다시 눌러도 같은
 *    200 이 오고, 화면은 또 실패라고 말한다. 준비실은 만들어지는데 아무도 들어갈 수
 *    없는 상태가 된다(실측 2026-08-23, C9 Phase 6 에서 내가 만든 결함).
 *
 * 🔒 그래서 봉투를 **인자로 받는다.** 기본값을 주지 않는 것이 요점이다 — 기본값이 있으면
 *    새 호출자는 아무것도 고르지 않고도 컴파일되고, 고르지 않은 것과 맞게 고른 것이
 *    코드에서 구별되지 않는다([[hard-fail-default-needs-a-supplier]]).
 *
 * 🔒 상태 코드 해석은 [[permanent-block-vs-transient-failure]] 를 따른다 — 영구 차단
 *    (403·503 게이트·409)과 일시 장애를 접지 않는다. 접으면 점주는 될 때까지 누른다.
 */

/** 성공한 결과가 응답 봉투의 **어느 칸**에 들어 있는가. */
export type WriteEnvelope = 'item' | 'data';

export type WriteOutcome =
  | { readonly kind: 'applied' }
  | { readonly kind: 'conflict' }
  | { readonly kind: 'denied' }
  | { readonly kind: 'gated' }
  | { readonly kind: 'invalid' }
  | { readonly kind: 'failed' };

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

/**
 * 쓰기 한 번의 결과.
 *
 * 🔒 2xx 라도 봉투에 **바뀐 것이 없으면** 성공으로 읽지 않는다 — 화면을 새로 그릴 근거가
 *    없기 때문이다. 그 판정의 열쇠가 `envelope` 다.
 */
export function writeOutcome(
  status: number,
  payload: unknown,
  envelope: WriteEnvelope,
): WriteOutcome {
  const body = record(payload);
  if (status === 200 || status === 201) {
    const result = body?.[envelope];
    return record(result) ? { kind: 'applied' } : { kind: 'failed' };
  }
  if (status === 403) return { kind: 'denied' };
  if (status === 503 && typeof body?.featureFlag === 'string') return { kind: 'gated' };
  if (status === 409) return { kind: 'conflict' };
  if (status === 400 || status === 422) return { kind: 'invalid' };
  return { kind: 'failed' };
}
