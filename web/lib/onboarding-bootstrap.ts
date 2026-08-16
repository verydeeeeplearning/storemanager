/**
 * OAuth 콜백 이후의 결정 (PLAN_49 M1.4 · `23` §2.1·[L3] · `31` §1).
 *
 * 콜백에서 하는 일은 셋이고, 순서가 계약이다:
 *   ① 코드 → 세션 교환  ② `workspaces/provisional` 호출  ③ **토큰 갱신**
 *
 * 🔒 **③ 을 빠뜨리면 401 루프다.** 서버가 방금 `app_metadata.tenant` 를 적었지만
 *    사용자가 들고 있는 토큰은 **적히기 전** 것이다. 그 토큰으로 tenant-scope API 를
 *    부르면 401 이고, 사용자에게는 "로그인 실패"로 보인다. `23` [L3] 이 응답에
 *    `requires_token_refresh` 를 실어 보내라고 한 이유가 정확히 이것이다.
 *
 * 🔒 **프로비저닝이 실패했으면 앱으로 들여보내지 않는다.** 테넌트 없는 사용자는 모든
 *    화면에서 401 을 맞는다 — "빈 앱"이 아니라 **고장난 앱**을 보게 된다. 로그인으로
 *    돌려보내고 사유를 남긴다.
 *
 * 이 모듈은 순수하다. 네트워크·Supabase 클라이언트를 모르므로 콜백의 **판단**만 따로
 * 테스트할 수 있다.
 */

export type BootstrapOutcome =
  | {
      readonly kind: 'provisioned';
      readonly tenantId: string;
      readonly requiresTokenRefresh: boolean;
      readonly landing: string;
    }
  | { readonly kind: 'failed'; readonly reason: string; readonly landing: string };

/** 가입 직후 첫 화면 — 안내 콘텐츠 3종이 여기 붙는다 (`31` §1.1 [C3]). */
export const FIRST_RUN_LANDING = '/onboarding/intro';

function failure(reason: string): BootstrapOutcome {
  return { kind: 'failed', reason, landing: `/login?reason=${reason}` };
}

export function decideBootstrap(status: number, body: unknown): BootstrapOutcome {
  if (status === 401 || status === 403) return failure('unauthorized');
  if (status !== 200) return failure('provisioning_unavailable');

  const root = typeof body === 'object' && body !== null ? (body as Record<string, unknown>) : null;
  const tenantId = root && typeof root.tenantId === 'string' ? root.tenantId : '';
  // 🔒 tenantId 가 없으면 성공으로 읽지 않는다 — 200 이어도 우리가 쓸 것이 없다.
  if (!tenantId) return failure('provisioning_malformed');

  return {
    kind: 'provisioned',
    tenantId,
    // 🔒 명시적으로 `false` 일 때만 갱신을 건너뛴다. 필드가 없으면 **갱신한다** —
    //    불필요한 갱신은 무해하고, 빠뜨린 갱신은 401 루프다.
    requiresTokenRefresh: root!.requiresTokenRefresh !== false,
    landing: FIRST_RUN_LANDING,
  };
}
