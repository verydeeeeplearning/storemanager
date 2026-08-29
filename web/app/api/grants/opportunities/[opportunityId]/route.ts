import {
  grantOpportunityId,
  managerError,
  managerStoreId,
  proxyManagerGet,
} from '@/lib/manager-bff';
import { managerProxyContext } from '@/lib/manager-route';

type Context = { params: Promise<{ opportunityId: string }> };

/**
 * 공고 상세.
 *
 * 🔴 **`storeId` 를 받고도 버리고 있었다** (라이브 실측 2026-08-27). 브라우저는 보냈는데
 *    이 라우트가 상류 경로만 넘겨서, 상세는 어느 매장이 묻는지 모른 채 답했다. 그 결과
 *    목록은 *"조건에 맞지 않음"*, 상세는 *"만들 수 있습니다"* 였고 그 사이에 활성화된
 *    「서류 준비 시작」 버튼이 있었다 — 눌러도 생성 경로가 자격을 보고 422 를 준다.
 *
 * 🔒 **없으면 400 이다.** 빈 채로 흘려보내면 상류가 옛 동작으로 떨어지는 것이 아니라
 *    422 를 주는데, 그 422 는 *"식별자가 이상하다"* 처럼 읽혀 원인을 가린다.
 */
export async function GET(request: Request, { params }: Context) {
  const opportunityId = grantOpportunityId((await params).opportunityId);
  if (!opportunityId) {
    return managerError(
      400,
      'invalid_grant_opportunity_id',
      '지원사업 식별자가 올바르지 않습니다.',
      false,
      '추천 목록에서 지원사업을 다시 선택해 주세요.',
    );
  }
  const storeId = managerStoreId(new URL(request.url).searchParams);
  if (!storeId) {
    return managerError(
      400,
      'invalid_grant_opportunity_query',
      '어느 매장으로 볼지 알 수 없습니다.',
      false,
      '매장을 선택한 뒤 다시 열어 주세요.',
    );
  }
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  return proxyManagerGet({
    ...context,
    path: `/v1/grants/opportunities/${opportunityId}`,
    requestSignal: request.signal,
    query: { storeId },
  });
}
