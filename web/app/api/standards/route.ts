import { NextResponse } from 'next/server';
import { isUuid } from '@/lib/bff-input';
import { e2eBranch } from '@/lib/e2e-branch';
import { shouldServeFixture } from '@/lib/e2e-mock';
import { proxyManagerGet } from '@/lib/manager-bff';
import { managerProxyContext } from '@/lib/manager-route';
import { STANDARDS_FIXTURE } from '@/lib/standards-e2e';

/**
 * 이 매장의 기준 현황 — 다음에 물을 카드 한 장 + 목록 (`PLAN_61` P6.13).
 *
 * ⚠️ **카드가 없는 것은 정상 상태다.** 백엔드가 `{"card": null}` 로 200 을 주고 화면은
 *    *"지금은 확인할 것이 없어요"* 를 그린다. 여기서 404 로 접으면 그 상태가 오류처럼
 *    보이고, 사용자는 고장 났다고 읽는다.
 */
export async function GET(request: Request) {
  const storeId = new URL(request.url).searchParams.get('storeId');
  // 🔒 UUID 를 요구한다 — 존재만 보면 임의 문자열이 업스트림 질의로 간다.
  if (!isUuid(storeId)) {
    return NextResponse.json({ detail: '매장을 선택해 주세요.' }, { status: 422 });
  }
  // 🔒 갈래를 심었을 때만 fixture 다(`E2E_MOCK=1` 하나로는 부족하다) — 실 백엔드를
  //    붙인 로컬에서 fixture 가 조용히 이기면 실데이터인지 구분할 방법이 없다.
  if (shouldServeFixture(await e2eBranch())) {
    return NextResponse.json({ status: 'ok', ...STANDARDS_FIXTURE });
  }
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  return proxyManagerGet({
    ...context,
    path: '/v1/standards',
    requestSignal: request.signal,
    query: { storeId },
  });
}
