import { CONVERSATION_DETAILS, conversationListQuery, managerResourceId } from '@/lib/manager-conversation-bff';
import { invalidManagerRequest, proxyConversationGet } from '@/lib/manager-conversation-route';
type Context = { params: Promise<{ conversationId: string }> };
export async function GET(request: Request, { params }: Context) {
  const id = managerResourceId((await params).conversationId);
  const query = conversationListQuery(new URL(request.url).searchParams);
  if (!id || !query) return invalidManagerRequest('invalid_message_query', '업무 기록 조회 조건을 확인해 주세요.');
  return proxyConversationGet(request, `/v1/manager/conversations/${id}/activity`, query, CONVERSATION_DETAILS);
}
