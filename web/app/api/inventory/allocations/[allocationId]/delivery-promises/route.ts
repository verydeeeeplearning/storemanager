import { managerCaseId, managerError } from '@/lib/manager-bff';
import { proxyFeaturePostAt } from '@/lib/manager-feature-route';

export async function POST(request: Request, context: { params: Promise<{ allocationId: string }> }) {
  const { allocationId } = await context.params;
  if (!managerCaseId(allocationId)) return managerError(400, 'invalid_allocation_id', '납기를 확인할 공급 기록을 확인해 주세요.', false, '목록을 새로 불러와 주세요.');
  return proxyFeaturePostAt({ request, path: `/v1/inventory/allocations/${allocationId}/delivery-promises`, kind: 'inventory-delivery-promise' });
}
