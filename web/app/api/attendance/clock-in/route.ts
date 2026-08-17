import { proxyFeaturePost } from '@/lib/manager-feature-route';

/**
 * 출근 찍기 (PLAN_49 직원 웹 표면).
 *
 * 🔒 **직원 전용**이다 — 백엔드 `_CLOCK_ROLES = frozenset({"staff"})`. 점주·매니저가
 *    부르면 403 이다. 화면은 `canUseClock(role)` 로 버튼 자체를 주지 않는다.
 * 🔒 본문은 `{ storeId }` 뿐이다. **시각은 서버가 찍고** 직원은 `identity.actor_id` 로
 *    정해진다 — 여기로 시각이나 직원 id 를 흘려보내지 않는다.
 */
export async function POST(request: Request) {
  return proxyFeaturePost(request, '/v1/attendance/clock-in', 'attendance-clock-in');
}
