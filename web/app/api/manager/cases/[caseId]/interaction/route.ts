import { proxyManagerPatch } from '@/lib/manager-bff';
import { invalidManagerRequest, proxyConversationGet, readBoundedJson } from '@/lib/manager-conversation-route';
import { INTERACTION_DETAILS, interactionId, interactionMutation } from '@/lib/manager-interaction';
import { managerProxyContext } from '@/lib/manager-route';

type Context = { params: Promise<{ caseId: string }> };
export async function GET(request: Request, route: Context) {
  const id = (await route.params).caseId;
  const query = new URL(request.url).searchParams;
  const store = query.get('store_id');
  if (!interactionId(id) || !interactionId(store) || [...query.keys()].some((key) => key !== 'store_id')
    || query.getAll('store_id').length !== 1) return invalidManagerRequest('invalid_interaction', '업무와 매장을 확인해 주세요.');
  return proxyConversationGet(request, `/v1/manager/cases/${id}/interaction`, { store_id: store }, INTERACTION_DETAILS);
}
export async function PATCH(request: Request, route: Context) {
  const id = (await route.params).caseId;
  const mutation = interactionMutation(await readBoundedJson(request));
  if (!interactionId(id) || !mutation) return invalidManagerRequest('invalid_interaction', '진행 방식을 다시 확인해 주세요.');
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  return proxyManagerPatch({ ...context, path: `/v1/manager/cases/${id}/interaction`, body: mutation.body,
    idempotencyKey: mutation.idempotencyKey, upstreamDetails: INTERACTION_DETAILS, requestSignal: request.signal });
}
