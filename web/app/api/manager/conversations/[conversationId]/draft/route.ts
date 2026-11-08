import { proxyManagerPut } from '@/lib/manager-bff';
import { invalidManagerRequest, proxyConversationGet, readBoundedJson } from '@/lib/manager-conversation-route';
import { DRAFT_DETAILS, draftMutation } from '@/lib/manager-conversation-draft';
import { interactionId } from '@/lib/manager-interaction';
import { managerProxyContext } from '@/lib/manager-route';

type Context = { params: Promise<{ conversationId: string }> };
export async function GET(request: Request, route: Context) {
  const id = (await route.params).conversationId;
  if (!interactionId(id) || new URL(request.url).searchParams.size) return invalidManagerRequest('invalid_draft', '대화를 확인해 주세요.');
  return proxyConversationGet(request, `/v1/manager/conversations/${id}/draft`, {}, DRAFT_DETAILS);
}
export async function PUT(request: Request, route: Context) {
  const id = (await route.params).conversationId;
  const mutation = draftMutation(await readBoundedJson(request));
  if (!interactionId(id) || !mutation) return invalidManagerRequest('invalid_draft', '초안과 접수 확인 대기 내용을 확인해 주세요.');
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  return proxyManagerPut({ ...context, path: `/v1/manager/conversations/${id}/draft`, body: mutation.body,
    idempotencyKey: mutation.idempotencyKey, upstreamDetails: DRAFT_DETAILS, requestSignal: request.signal });
}
