/**
 * 이번 달 모델 비용 — 백엔드 개요 응답에서 사용액을 읽고, 화면 문구로 바꾼다.
 *
 * 구 `[surface]` 의 `agent-ops` 화면(`SurfaceClient` 의 Run inspector)에만 있던 칸이다.
 * PLAN_70 Phase 2 에서 그 표면을 정리하면서 새 셸 `/settings/policy` 로 옮겼다
 * (`ModelSpendCard`). 근거 시험은 `test/unit/test_monthly_budget_accounting.py` 다.
 *
 * 🔴 **`null` 과 `0` 을 갈라야 한다.** 이 값은 오래 하드코딩된 `null` 이었고(백엔드가
 *    아무것도 세지 않았다), 그때 화면에 `0원` 을 그렸다면 *"아직 안 썼다"* 로 읽혔을
 *    것이다 — 즉 **집계가 없다는 사실이 정상처럼 보인다**. 그래서 없으면 그렇게 말한다.
 */

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

/**
 * `GET /v1/dashboard/overview` 응답에서 이번 달 사용액(원)을 꺼낸다.
 *
 * 🔒 **숫자가 아니면 `null` 이다.** 문자열 `"1240"` 을 숫자로 바꿔 주지 않는다 — 계약이
 *    바뀐 신호를 조용히 삼키게 된다. 정책 블록이 없는 경우도 `null` 이다.
 */
export function parseModelSpendUsage(payload: unknown): number | null {
  if (!isRecord(payload) || !isRecord(payload.overview)) return null;
  const quota = payload.overview.tenant_policy_quota;
  if (!isRecord(quota)) return null;
  const usage = quota.model_budget_usage_krw;
  return typeof usage === 'number' && Number.isFinite(usage) ? usage : null;
}

/** 사용액 한 칸의 문구. 값이 없으면 `0원` 이 아니라 `집계 없음` 이다. */
export function modelSpendLabel(usageKrw: number | null | undefined): string {
  if (typeof usageKrw !== 'number' || !Number.isFinite(usageKrw)) return '집계 없음';
  return `${Math.max(0, Math.floor(usageKrw)).toLocaleString('ko-KR')}원`;
}
