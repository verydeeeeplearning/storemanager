/**
 * 매장 등록 BFF 의 **경로 허용목록** (PLAN_49 M2 · `23` §2.3).
 *
 * 🔒 catch-all 라우트가 받은 조각을 그대로 업스트림 경로에 이어 붙이면, 그 라우트는
 *    "우리 인증을 붙여 백엔드 아무 데나 부르는 프록시"가 된다. 사용자가 준 조각은
 *    **경로가 될 수 없고**, 여기서 알려진 모양으로만 해소된다.
 *
 * 순수 함수라 라우트 없이 단독으로 검증한다 — 허용목록은 테스트가 가장 쉬운 방어다.
 */

const OPERATIONS = new Set(['map-search', 'map-confirm', 'commit']);

/** RFC-4122 형태만 통과시킨다 — `../` 같은 조각이 경로에 섞이지 못한다. */
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

export function onboardingStoresTarget(operation: readonly string[]): string | null {
  if (operation.length === 0) return '/v1/onboarding/stores';
  if (operation.length !== 2) return null;
  const [storeId, action] = operation;
  if (!UUID.test(storeId) || !OPERATIONS.has(action)) return null;
  return `/v1/onboarding/stores/${storeId}/${action}`;
}

/**
 * 결제 경로 허용목록 (`23` §2.5).
 *
 * 🔒 **메서드까지 함께 본다.** 읽기 경로를 POST 로 부를 수 있으면 허용목록이 "경로만"
 *    막는 셈이 되고, 백엔드가 같은 경로에 쓰기를 붙이는 날 조용히 열린다.
 */
export function billingTarget(
  operation: readonly string[],
  method: 'GET' | 'POST',
): string | null {
  const path = operation.join('/');
  if (method === 'GET' && path === 'subscriptions/current') {
    return '/v1/billing/subscriptions/current';
  }
  if (method === 'POST' && path === 'subscriptions') return '/v1/billing/subscriptions';
  // 🔒 **POST 다.** GET 이면 남의 사이트 `<img>` 하나로 피해자의 구독이 끊긴다
  //    (`/auth/signout`·초대 시작과 같은 이유).
  if (method === 'POST' && path === 'subscriptions/cancel') {
    return '/v1/billing/subscriptions/cancel';
  }
  if (method === 'POST' && path === 'payment-methods') return '/v1/billing/payment-methods';
  return null;
}
