import {
  attendanceExceptionQuery,
  managerError,
  proxyManagerGet,
} from '@/lib/manager-bff';
import { managerProxyContext } from '@/lib/manager-route';

export async function GET(request: Request) {
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  const query = attendanceExceptionQuery(new URL(request.url).searchParams);
  if (!query) {
    return managerError(400, 'invalid_attendance_exception_query', '근태 예외 조회 조건이 올바르지 않습니다.', false, '매장과 기간을 다시 선택해 주세요.');
  }
  return proxyManagerGet({ ...context, path: '/v1/attendance/exceptions', requestSignal: request.signal, query });
}
