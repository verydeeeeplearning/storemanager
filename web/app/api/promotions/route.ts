import { e2eBranch } from '@/lib/e2e-branch';
import { shouldServeFixture } from '@/lib/e2e-mock';
import { NextResponse } from 'next/server';
import { proxyManagerGet } from '@/lib/manager-bff';
import { managerProxyContext } from '@/lib/manager-route';
import { PROMOTIONS_FIXTURE } from '@/lib/promotions-e2e';

/**
 * 자율도 승급 검토함 (`PLAN_61` P8.4).
 *
 * 🔴 **대시보드의 `승급 대기 N` 이 갈 곳이 여기다.** 그 숫자는 백엔드가 실제로 세지만
 *    (`api/dashboard.py` — `promotion_proposals` 질의) **누를 데가 없었다**: 화면 두 곳이
 *    숫자를 보여 주는데 목록도 결정 표면도 0건이었다.
 *
 * ⚠️ 상태로 거르지 않고 **전부** 받아 화면에서 가른다. 백엔드의 `?status=` 로 좁히면
 *    "기다리는 것" 과 "이미 정한 것" 을 두 번 왕복해야 하고, 그 둘이 한 화면에서 서로를
 *    반박하는 순간이 생긴다(P6.13 에서 카드와 목록을 한 번에 준 것과 같은 이유다).
 */
export async function GET(request: Request) {
  if (shouldServeFixture(await e2eBranch())) {
    return NextResponse.json({ status: 'ok', ...PROMOTIONS_FIXTURE });
  }
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  return proxyManagerGet({
    ...context,
    path: '/v1/evals/promotions',
    requestSignal: request.signal,
  });
}
