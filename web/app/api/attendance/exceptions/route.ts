import { e2eLaborFixture } from '@/lib/labor-e2e';
import {
  attendanceExceptionQuery,
  managerError,
  proxyManagerGet,
} from '@/lib/manager-bff';
import { managerProxyContext } from '@/lib/manager-route';

export async function GET(request: Request) {
  const query = attendanceExceptionQuery(new URL(request.url).searchParams);
  if (!query) {
    return managerError(400, 'invalid_attendance_exception_query', '근태 예외 조회 조건이 올바르지 않습니다.', false, '매장과 기간을 다시 선택해 주세요.');
  }
  // E2E fixture는 자체 인증 게이트를 가진다 — upstream 구성 없이 동작해야 하므로 context보다 앞.
  const fixture = await e2eLaborFixture('exceptions');
  if (fixture) return fixture;
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  return proxyManagerGet({ ...context, path: '/v1/attendance/exceptions', requestSignal: request.signal, query });
}
