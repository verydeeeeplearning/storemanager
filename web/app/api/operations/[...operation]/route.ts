import {
  managerCaseId,
  managerError,
  managerPathToken,
  managerStoreId,
  proxyManagerGet,
} from '@/lib/manager-bff';
import { proxyFeaturePost } from '@/lib/manager-feature-route';
import { managerProxyContext } from '@/lib/manager-route';

type Context = { params: Promise<{ operation: string[] }> };

export async function GET(request: Request, { params }: Context) {
  const parts = (await params).operation;
  const storeId = managerStoreId(new URL(request.url).searchParams);
  if (!storeId) return managerError(400, 'invalid_operation_scope', '운영 조회 범위가 올바르지 않습니다.', false, '매장을 다시 선택해 주세요.');
  let path: string | null = null;
  if (parts.length === 3 && parts[0] === 'templates' && ['open', 'close'].includes(parts[1]) && parts[2] === 'versions') {
    path = `/v1/operations/templates/${parts[1]}/versions`;
  } else if (parts.length === 2 && parts[0] === 'sessions' && managerCaseId(parts[1])) {
    path = `/v1/operations/sessions/${managerCaseId(parts[1])}`;
  }
  if (!path) return managerError(404, 'operation_route_not_found', '지원하지 않는 운영 조회입니다.', false, '운영 현황에서 다시 선택해 주세요.');
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  return proxyManagerGet({ ...context, path, requestSignal: request.signal, query: { storeId } });
}

export async function POST(request: Request, { params }: Context) {
  const parts = (await params).operation;
  if (parts.length === 1 && parts[0] === 'templates') {
    return proxyFeaturePost(request, '/v1/operations/templates', 'operation-template');
  }
  const sessionId = parts[0] === 'sessions' ? managerCaseId(parts[1] ?? '') : null;
  const storeId = managerStoreId(new URL(request.url).searchParams);
  if (!sessionId || !storeId) return managerError(400, 'invalid_operation_scope', '운영 변경 범위가 올바르지 않습니다.', false, '세션과 매장을 다시 선택해 주세요.');
  const itemId = parts.length >= 4 && parts[2] === 'items' ? managerPathToken(parts[3], 100) : null;
  if (itemId && parts.length === 5 && parts[4] === 'evidence') {
    return proxyFeaturePost(request, `/v1/operations/sessions/${sessionId}/items/${itemId}/evidence`, 'operation-evidence', { storeId });
  }
  if (itemId && parts.length === 5 && parts[4] === 'waive') {
    return proxyFeaturePost(request, `/v1/operations/sessions/${sessionId}/items/${itemId}/waive`, 'operation-waive', { storeId });
  }
  if (parts.length === 3 && parts[2] === 'reassign') {
    return proxyFeaturePost(request, `/v1/operations/sessions/${sessionId}/reassign`, 'operation-reassign', { storeId });
  }
  if (parts.length === 3 && parts[2] === 'notification-previews') {
    return proxyFeaturePost(request, `/v1/operations/sessions/${sessionId}/notification-previews`, 'operation-notification-preview', { storeId });
  }
  return managerError(404, 'operation_route_not_found', '지원하지 않는 운영 변경입니다.', false, '운영 세션에서 다시 선택해 주세요.');
}
