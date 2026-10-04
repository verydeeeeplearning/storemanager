import { CONVERSATION_DETAILS, managerResourceId } from '@/lib/manager-conversation-bff';
import { invalidManagerRequest, proxyConversationGet } from '@/lib/manager-conversation-route';

type Context = { params: Promise<{ conversationId: string }> };

export async function GET(request: Request, { params }: Context) {
  const conversationId = managerResourceId((await params).conversationId);
  if (!conversationId) return invalidManagerRequest('invalid_conversation_id', '대화를 다시 선택해 주세요.');
  return proxyConversationGet(
    request,
    `/v1/manager/conversations/${conversationId}`,
    {},
    CONVERSATION_DETAILS,
  );
}
