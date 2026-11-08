import { proxyFeaturePost } from '@/lib/manager-feature-route';

/**
 * 끝난 확정 근무에 출퇴근 기록이 없을 때 관리자가 '기록 없음' 행을 연다 (P71-F020).
 *
 * 🔒 본문은 `{ storeId, shiftId }` 뿐이다. 직원·날짜·계획 시간은 서버가 확정 근무에서
 *    가져오므로 여기로 흘려보내지 않는다. 이 호출은 결근을 확정하지 않는다.
 */
export async function POST(request: Request) {
  return proxyFeaturePost(
    request,
    '/v1/attendance/records/open-from-shift',
    'attendance-open-record',
  );
}
