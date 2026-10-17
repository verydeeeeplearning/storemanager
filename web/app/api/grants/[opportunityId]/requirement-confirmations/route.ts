import { grantOpportunityId, managerError } from '@/lib/manager-bff';
import { proxyFeaturePostAt } from '@/lib/manager-feature-route';

/**
 * 공고 요건 확인 기록 (PLAN_71 P71-F030 후보 3).
 *
 * 🔒 경로 조각을 그대로 상류에 잇지 않는다. UUID 로 검증하고 정규화한 값만 쓴다.
 * 🔒 기록할 수 있는 역할(점주, 본사)은 백엔드가 판단한다. 이 라우트는 본문 모양만 검증하고
 *    역할을 짐작해 걸러 내지 않는다 - 짐작이 틀리면 정상 사용자가 막힌다.
 */
type Context = { params: Promise<{ opportunityId: string }> };

export async function POST(request: Request, { params }: Context) {
  const opportunityId = grantOpportunityId((await params).opportunityId);
  if (!opportunityId) {
    return managerError(
      400,
      'invalid_grant_opportunity_id',
      '지원사업 식별자가 올바르지 않습니다.',
      false,
      '매칭 목록에서 다시 선택해 주세요.',
    );
  }
  return proxyFeaturePostAt({
    request,
    path: `/v1/grants/${opportunityId}/requirement-confirmations`,
    kind: 'grant-requirement-confirmation',
  });
}
