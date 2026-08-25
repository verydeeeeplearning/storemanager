import { managerCaseId, managerError } from '@/lib/manager-bff';
import { proxyFeaturePostAt } from '@/lib/manager-feature-route';

/**
 * 점검 사진 판정 (PLAN_57 Phase 4).
 *
 * 🔒 **경로 조각을 그대로 상류에 잇지 않는다.** UUID 로 검증하고 정규화한 값만 쓴다 —
 *    안 그러면 이 라우트가 *"우리 인증을 붙여 백엔드 아무 데나 부르는 프록시"* 다.
 * 🔒 판정은 **점주·본사·매니저만** 한다(백엔드 `MANUAL_CHECK_JUDGE_ROLES`). 직원은 자기
 *    제출도 판정하지 못한다 — 화면이 적어 둔 *"점주가 승인해야 반영됩니다"* 가 참이려면
 *    그 강제가 백엔드에 있어야 한다.
 */
type Context = { params: Promise<{ checkId: string }> };

export async function POST(request: Request, { params }: Context) {
  const checkId = managerCaseId((await params).checkId);
  if (!checkId) {
    return managerError(
      404,
      'manual_check_not_found',
      '점검 기록을 찾을 수 없습니다.',
      false,
      '목록에서 다시 선택해 주세요.',
    );
  }
  return proxyFeaturePostAt({
    request,
    path: `/v1/operations/manual-checks/${checkId}/judge`,
    kind: 'manual-check-judge',
  });
}
