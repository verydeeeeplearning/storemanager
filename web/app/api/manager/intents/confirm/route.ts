import { INTENT_DETAILS, intentConfirmMutation } from '@/lib/manager-conversation-bff';
import {
  invalidManagerRequest,
  proxyConversationPost,
  readBoundedJson,
} from '@/lib/manager-conversation-route';

export async function POST(request: Request) {
  const mutation = intentConfirmMutation(await readBoundedJson(request));
  if (!mutation) return invalidManagerRequest('invalid_intent_confirm', '맡길 내용을 다시 확인해 주세요.');
  return proxyConversationPost(request, '/v1/manager/intents/confirm', mutation, INTENT_DETAILS);
}
