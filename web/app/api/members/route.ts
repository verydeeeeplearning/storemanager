import { proxyManagerGet } from '@/lib/manager-bff';
import { managerProxyContext } from '@/lib/manager-route';

/**
 * 구성원 명부 `E5b` (PLAN_54 C4 Phase 6).
 *
 * 🔴 **`/api/memberships` 와 다르다.** 그쪽은 `user_id=본인 AND role=본인역할` 로 걸러
 *    **호출자 자신의 인가 근거**를 준다(`StaffAccount` 가 "내 역할과 소속" 으로 쓴다).
 *    이쪽이 명부다. 이름이 한 글자 차이라 헷갈리기 쉬운데, 둘을 바꿔 꽂으면
 *    "구성원 1명(나)" 이라는 **거짓말**이 조용히 렌더된다.
 *
 * 🔒 **fixture 를 두지 않는다.** 이 화면을 도는 것은 실 백엔드를 쓰는 live 스위트
 *    (`e2e/live/tests/05-invitation-completion.spec.ts`)뿐이다. 아무도 안 쓰는 fixture 를
 *    만들면 그것이 **명부가 도는 증거처럼** 보이는데, 정작 검증되는 것은 하드코딩된
 *    배열이다([[wiring-exists-vs-wiring-runs]]).
 *
 * ⚠️ 직원·감사자에게는 백엔드가 **403** 이다. 화면은 그것을 장애와 구별해 그린다 —
 *    권한 없음은 다시 눌러도 달라지지 않는다.
 */
export async function GET(request: Request) {
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  return proxyManagerGet({
    ...context,
    path: '/v1/control/members',
    requestSignal: request.signal,
  });
}
