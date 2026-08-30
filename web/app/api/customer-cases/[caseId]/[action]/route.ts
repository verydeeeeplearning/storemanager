import { managerCaseId, managerError, managerStoreId } from '@/lib/manager-bff';
import { proxyFeaturePost } from '@/lib/manager-feature-route';

type Context = { params: Promise<{ caseId: string; action: string }> };

export async function POST(request: Request, { params }: Context) {
  const raw = await params;
  const caseId = managerCaseId(raw.caseId);
  const storeId = managerStoreId(new URL(request.url).searchParams);
  const kinds = {
    drafts: 'customer-draft',
    'fact-requests': 'customer-fact-request',
    'fact-responses': 'customer-fact-response',
    'manual-publish-attestations': 'customer-manual-attestation',
    'customer-response': 'customer-reopen',
    resolve: 'customer-resolve',
  } as const;
  const kind = Object.hasOwn(kinds, raw.action) ? kinds[raw.action as keyof typeof kinds] : null;
  if (!caseId || !storeId || !kind) return managerError(400, 'invalid_customer_case_mutation', '고객 케이스 변경 범위가 올바르지 않습니다.', false, '케이스와 매장을 다시 선택해 주세요.');
  return proxyFeaturePost(request, `/v1/customer-cases/${caseId}/${raw.action}`, kind, { storeId });
}
