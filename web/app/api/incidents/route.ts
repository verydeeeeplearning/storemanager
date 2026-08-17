import { incidentQuery, managerError, proxyManagerGet } from '@/lib/manager-bff';
import { proxyFeaturePost } from '@/lib/manager-feature-route';
import { managerProxyContext } from '@/lib/manager-route';

export async function GET(request: Request) {
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  const query = incidentQuery(new URL(request.url).searchParams);
  if (!query) {
    return managerError(
      400,
      'invalid_incident_query',
      '사고 조회 조건이 올바르지 않습니다.',
      false,
      '매장과 상태를 다시 선택해 주세요.',
    );
  }
  return proxyManagerGet({
    ...context,
    path: '/v1/incidents',
    requestSignal: request.signal,
    query,
  });
}

/**
 * 사고 접수 (`F4` · `PLAN_50` Phase 3).
 *
 * 🔒 **직원도 부를 수 있다** — 백엔드 `_REPORT_ROLES` 에 `staff` 가 있다. 그것이 이
 *    화면의 존재 이유다: 사고를 가장 먼저 보는 사람이 직원이다.
 *
 * 🔴 **`redactedSummaryRef` 는 `POST /api/redacted-summaries` 가 돌려준 참조여야 한다.**
 *    백엔드는 **형식만** 본다(FK 도 존재 검사도 없다 — `incidents.py:99-101`). 즉
 *    `redacted:` + 아무 문자열이면 통과하고, 그러면 "사고가 무엇인지 아무도 모르는"
 *    상태가 우리 손으로 다시 만들어진다. 두 호출을 **하나의 제출 흐름**으로 묶는 것은
 *    화면의 책임이다(`StaffIncidentIntake`).
 */
export async function POST(request: Request) {
  return proxyFeaturePost(request, '/v1/incidents', 'incident-intake');
}
