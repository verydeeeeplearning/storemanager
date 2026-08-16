import { managerError, managerStoreId } from '@/lib/manager-bff';
import { incidentPostTarget } from '@/lib/manager-catchall-routes';
import { proxyFeaturePost } from '@/lib/manager-feature-route';

/**
 * 경로 해소는 `manager-catchall-routes` 허용목록이 소유한다 (PLAN_49 M6.4).
 *
 * ⚠️ **거절 응답을 하나로 합쳤다**(2026-08-17). 소비자 0건이었고, 갈라 두면 어느 조각이
 * 맞았는지 알려주는 **추측 오라클**이 된다. 단 `storeId` 범위 오류는 경로가 아니라
 * **요청 범위**의 문제라 400 으로 남긴다.
 */
type Context = { params: Promise<{ incidentId: string; action: string[] }> };

export async function POST(request: Request, { params }: Context) {
  const raw = await params;
  const storeId = managerStoreId(new URL(request.url).searchParams);
  if (!storeId) return managerError(400, 'invalid_incident_mutation', '사고 변경 범위가 올바르지 않습니다.', false, '사고와 매장을 다시 선택해 주세요.');
  const target = incidentPostTarget(raw.incidentId, raw.action);
  if (!target) return managerError(404, 'incident_route_not_found', '지원하지 않는 사고 변경입니다.', false, '사고 상세에서 다시 선택해 주세요.');
  return proxyFeaturePost(request, target.path, target.kind, { storeId });
}
