import { INTENT_DETAILS, intentDraftQuery } from '@/lib/manager-conversation-bff';
import { invalidManagerRequest, proxyConversationGet } from '@/lib/manager-conversation-route';

export async function GET(request: Request) {
  const query = intentDraftQuery(new URL(request.url).searchParams);
  if (!query) return invalidManagerRequest('invalid_intent_query', '확인할 메시지를 다시 선택해 주세요.');
  return proxyConversationGet(request, '/v1/manager/intents', query, INTENT_DETAILS);
}
