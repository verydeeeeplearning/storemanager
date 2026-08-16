import { redirect } from 'next/navigation';

/**
 * 도메인 루트 — 마이파이소 셸의 홈(`/today`)으로 보낸다.
 *
 * 🔒 **구 표면(`/owner`)으로 보내지 않는다.** 여기가 대부분의 사용자가 실제로 들어오는
 *    문이다. 구 셸로 보내면 새 셸은 URL 을 아는 사람만 도달하게 되고, 그 상태로도
 *    빌드·타입체크·유닛·E2E 가 전부 통과한다 — E2E 는 `/today` 로 **직접 진입**하므로
 *    루트를 아예 지나지 않는다. `lib/surfaces.test.ts` 의 센서가 이 목적지를 고정한다.
 */
export default function Home() {
  redirect('/today');
}
