import { INTENT_DETAILS, intentDismissMutation } from '@/lib/manager-conversation-bff';
import {
  invalidManagerRequest,
  proxyConversationPost,
  readBoundedJson,
} from '@/lib/manager-conversation-route';

export async function POST(request: Request) {
  const mutation = intentDismissMutation(await readBoundedJson(request));
  if (!mutation) return invalidManagerRequest('invalid_intent_dismiss', '맡길 내용을 다시 확인해 주세요.');
  return proxyConversationPost(request, '/v1/manager/intents/dismiss', mutation, INTENT_DETAILS);
}
