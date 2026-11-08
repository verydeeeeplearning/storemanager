import {
  CONVERSATION_DETAILS,
  conversationMessagesQuery,
  conversationMessageMutation,
  managerResourceId,
} from '@/lib/manager-conversation-bff';
import {
  invalidManagerRequest,
  proxyConversationGet,
  proxyConversationPost,
  readBoundedJson,
} from '@/lib/manager-conversation-route';

type Context = { params: Promise<{ conversationId: string }> };

export async function GET(request: Request, { params }: Context) {
  const conversationId = managerResourceId((await params).conversationId);
  const query = conversationMessagesQuery(new URL(request.url).searchParams);
  if (!conversationId || !query) return invalidManagerRequest('invalid_message_query', '대화 기록 요청이 올바르지 않습니다.');
  return proxyConversationGet(
    request,
    `/v1/manager/conversations/${conversationId}/messages`,
    query,
    CONVERSATION_DETAILS,
  );
}

export async function POST(request: Request, { params }: Context) {
  const conversationId = managerResourceId((await params).conversationId);
  const mutation = conversationMessageMutation(await readBoundedJson(request));
  if (!conversationId || !mutation) return invalidManagerRequest('invalid_message', '보낼 메시지가 올바르지 않습니다.');
  return proxyConversationPost(
    request,
    `/v1/manager/conversations/${conversationId}/messages`,
    mutation,
    CONVERSATION_DETAILS,
  );
}
