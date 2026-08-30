import { customerCaseQuery, managerError, proxyManagerGet } from '@/lib/manager-bff';
import { proxyFeaturePost } from '@/lib/manager-feature-route';
import { managerProxyContext } from '@/lib/manager-route';

export async function GET(request: Request) {
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  const query = customerCaseQuery(new URL(request.url).searchParams);
  if (!query) {
    return managerError(400, 'invalid_customer_case_query', '고객 케이스 조회 조건이 올바르지 않습니다.', false, '매장과 상태를 다시 선택해 주세요.');
  }
  return proxyManagerGet({ ...context, path: '/v1/customer-cases', requestSignal: request.signal, query });
}

/**
 * 문의 **손 등록** (PLAN_54 C7 Phase 5 · PLAN_42).
 *
 * 🔴 백엔드 `POST /v1/customer-cases` 는 처음부터 있었는데 **BFF 가 없었다.** 이 제품에는
 *    리뷰·메신저 커넥터가 없으므로 문의가 들어올 길이 **하나도 없었고**, 그래서 F08 목록은
 *    늘 비어 있었다 — 그 빈 화면은 "문의가 없다" 로 읽히지만 실제로는 "받을 문이 없다" 였다.
 *
 * 🔒 매장은 **본문**에 실린다(질의가 아니다) — 백엔드 `ManualIntakeBody.storeId` 가 정본이다.
 */
export async function POST(request: Request) {
  return proxyFeaturePost(request, '/v1/customer-cases', 'customer-intake');
}
