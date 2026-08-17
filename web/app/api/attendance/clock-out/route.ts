import { proxyFeaturePost } from '@/lib/manager-feature-route';

/**
 * 퇴근 찍기 (PLAN_49 직원 웹 표면).
 *
 * 🔒 `clock-in` 과 같은 규칙이다 — 직원 전용, 시각은 서버가 찍는다. 다른 점은 휴게시간과
 *    조기퇴근 사유를 **직원이 신고**할 수 있다는 것뿐이다(둘 다 선택).
 */
export async function POST(request: Request) {
  return proxyFeaturePost(request, '/v1/attendance/clock-out', 'attendance-clock-out');
}
