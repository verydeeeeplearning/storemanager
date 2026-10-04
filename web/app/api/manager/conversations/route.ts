import {
  CONVERSATION_DETAILS,
  conversationCreateMutation,
  conversationListQuery,
} from '@/lib/manager-conversation-bff';
import {
  invalidManagerRequest,
  proxyConversationGet,
  proxyConversationPost,
  readBoundedJson,
} from '@/lib/manager-conversation-route';

export async function GET(request: Request) {
  const query = conversationListQuery(new URL(request.url).searchParams);
  if (!query) return invalidManagerRequest('invalid_conversation_query', '대화 목록 요청이 올바르지 않습니다.');
  return proxyConversationGet(request, '/v1/manager/conversations', query, CONVERSATION_DETAILS);
}

export async function POST(request: Request) {
  const mutation = conversationCreateMutation(await readBoundedJson(request));
  if (!mutation) return invalidManagerRequest('invalid_conversation_create', '대화 시작 요청이 올바르지 않습니다.');
  return proxyConversationPost(request, '/v1/manager/conversations', mutation, CONVERSATION_DETAILS);
}
