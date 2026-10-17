import { managerCaseId, managerError } from '@/lib/manager-bff';
import { proxyFeaturePostAt } from '@/lib/manager-feature-route';

export async function POST(request: Request, context: { params: Promise<{ demandId: string }> }) {
  const { demandId } = await context.params;
  if (!managerCaseId(demandId)) return managerError(400, 'invalid_demand_id', '수요 기록을 확인해 주세요.', false, '목록을 새로 불러와 주세요.');
  return proxyFeaturePostAt({ request, path: `/v1/inventory/demands/${demandId}/received-stock`, kind: 'inventory-received-stock' });
}
