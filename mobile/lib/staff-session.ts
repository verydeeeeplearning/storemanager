/**
 * 직원 세션의 **권한 범위 판정** — `app/index.tsx`에서 추출 (PLAN_47 2.1).
 *
 * ## 왜 옮겼나
 *
 * 이건 화면 코드가 아니라 **보안 경계**다. Supabase 세션의 `app_metadata`가 실제로
 * 직원 권한과 유효한 tenant/store/actor를 담고 있는지 판정하고, 실패하면 앱이 모든
 * 직원 기능을 잠근다. 그런데 2118줄짜리 화면 안에 있어서 **테스트가 0건**이었다 —
 * `mobile/package.json`의 `test`는 `lib/*.test.mjs`만 돈다.
 *
 * 판정이 느슨해지는 방향의 실수(예: `role` 검사 누락, UUID 검사 완화)는 **조용하다** —
 * 화면은 잘 뜨고 잠기지 않을 뿐이다. 그래서 화면에서 떼어내 테스트 아래로 옮긴다.
 *
 * 🔒 **fail-closed**: 하나라도 어긋나면 `{ok:false}`다. "모르면 통과"가 없다.
 */

export type StaffScope = {
  ok: true;
  tenantId: string;
  storeId: string;
  actorId: string;
};

export type ScopeFailure = { ok: false; reason: string };

/** 세션에서 이 판정이 필요로 하는 최소 형태. 실제 `Session`도 구조적으로 만족한다. */
export type ScopeCandidate = {
  user: {
    id: string;
    app_metadata?: Record<string, unknown> | null;
  };
};

export const UUID_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

export const SCOPE_FAILURE_REASON =
  '승인된 직원 tenant_id, store_id, role이 app_metadata에 필요합니다.';

function text(value: unknown): string {
  return typeof value === 'string' ? value : '';
}

/**
 * 승인된 직원 범위인지 판정한다.
 *
 * 🔒 네 가지를 **전부** 요구한다 — `role === 'staff'` · tenant/store/actor가 모두 UUID.
 * 하나라도 빠지면 실패다. 서버가 보내 준 값이라도 여기서 다시 본다(클라이언트는
 * 권위가 아니지만, 잘못된 값으로 서버를 부르면 실패가 사용자에게 이상하게 보인다).
 */
export function verifiedStaffScope(session: ScopeCandidate): StaffScope | ScopeFailure {
  const metadata = session.user.app_metadata;
  const tenantId = text(metadata?.tenant_id);
  const storeId = text(metadata?.store_id);
  const role = text(metadata?.role);
  if (
    role !== 'staff'
    || !UUID_PATTERN.test(tenantId)
    || !UUID_PATTERN.test(storeId)
    || !UUID_PATTERN.test(session.user.id)
  ) {
    return { ok: false, reason: SCOPE_FAILURE_REASON };
  }
  return { ok: true, tenantId, storeId, actorId: session.user.id };
}
