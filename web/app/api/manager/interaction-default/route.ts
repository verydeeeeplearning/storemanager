import { proxyManagerPatch } from '@/lib/manager-bff';
import { invalidManagerRequest, proxyConversationGet, readBoundedJson } from '@/lib/manager-conversation-route';
import { INTERACTION_DETAILS, interactionId, interactionMutation } from '@/lib/manager-interaction';
import { managerProxyContext } from '@/lib/manager-route';

export async function GET(request: Request) {
  const query = new URL(request.url).searchParams;
  const store = query.get('store_id');
  if (!interactionId(store) || [...query.keys()].some((key) => key !== 'store_id') || query.getAll('store_id').length !== 1)
    return invalidManagerRequest('invalid_interaction', '매장을 확인해 주세요.');
  return proxyConversationGet(request, '/v1/manager/interaction-default', { store_id: store }, INTERACTION_DETAILS);
}
export async function PATCH(request: Request) {
  const mutation = interactionMutation(await readBoundedJson(request));
  if (!mutation) return invalidManagerRequest('invalid_interaction', '기본 진행 방식을 확인해 주세요.');
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  return proxyManagerPatch({ ...context, path: '/v1/manager/interaction-default', body: mutation.body,
    idempotencyKey: mutation.idempotencyKey, upstreamDetails: INTERACTION_DETAILS, requestSignal: request.signal });
}
