import { NextResponse } from 'next/server';

import { e2eBranch } from '@/lib/e2e-branch';
import { shouldServeFixture } from '@/lib/e2e-mock';
import { proxyManagerGet } from '@/lib/manager-bff';
import { managerProxyContext } from '@/lib/manager-route';

/**
 * 내 소속 `F3c` (`SPEC_화면_배선` §7.3).
 *
 * 🔒 **이것은 구성원 명부가 아니다.** 백엔드 `list_memberships` 는
 *    `user_id=본인 AND role=본인역할 AND status='active'` 로 걸러 **호출자 자신의 멤버십만**
 *    돌려준다(`control_plane.py:137-147`). 그래서 `/settings/members`(E5b)는 이 경로를
 *    쓰지 않고 차단 상태를 그린다 — 같은 엔드포인트로 명부를 그리면 **명부가 있다는
 *    거짓말**이 된다.
 *
 * ⚠️ **활성 멤버십이 없으면 200 + 빈 배열이 아니라 403** 이다. 빈 목록과 구별해야
 *    "아직 매장에 배정되지 않았습니다" 를 정확히 말할 수 있다.
 */

const MEMBERSHIP_FIXTURES: Record<string, unknown[]> = {
  'staff-account': [
    {
      id: '44444444-4444-4444-8444-444444444444',
      brand_id: null,
      // 🔒 `/api/stores` fixture 의 첫 매장과 **같은 id** 여야 한다. 다르면 화면이 이름을
      //    못 붙여 "매장 이름을 불러오지 못했습니다" 가 뜨고, 그건 이 화면의 실패 문구다.
      store_id: '11111111-1111-4111-8111-111111111111',
      role: 'staff',
      status: 'active',
      created_at: '2026-03-02T00:00:00+09:00',
    },
  ],
  'staff-account-unassigned': [],
};

export async function GET(request: Request) {
  const branch = await e2eBranch();
  if (shouldServeFixture(branch) && branch && Object.hasOwn(MEMBERSHIP_FIXTURES, branch)) {
    return NextResponse.json({ status: 'ok', items: MEMBERSHIP_FIXTURES[branch] });
  }
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  return proxyManagerGet({
    ...context,
    path: '/v1/control/memberships',
    requestSignal: request.signal,
  });
}
