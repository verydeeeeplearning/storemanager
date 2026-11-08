import { managerCaseId, managerError } from '@/lib/manager-bff';
import { proxyFeaturePostAt } from '@/lib/manager-feature-route';

type Context = { params: Promise<{ sessionId: string }> };

/**
 * 퇴근을 누르지 않은 출근 세션을 점주가 닫는다 (P71-F020).
 *
 * 🔒 본문은 매장, 퇴근 시각, 휴게, 사유뿐이다. 직원·날짜·계획 시간은 서버가 세션에서 가져오고
 *    기록에는 입력한 사람과 사유가 남는다.
 */
export async function POST(request: Request, { params }: Context) {
  const sessionId = managerCaseId((await params).sessionId);
  if (!sessionId) {
    return managerError(404, 'session_route_not_found', '출근 세션을 찾을 수 없습니다.', false, '예외 목록에서 다시 선택해 주세요.');
  }
  return proxyFeaturePostAt({
    request,
    path: `/v1/attendance/sessions/${sessionId}/close`,
    kind: 'attendance-close-session',
  });
}
