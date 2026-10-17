import { MORNING_DETAILS, morningCheckMutation, morningCheckQuery } from '@/lib/manager-morning-check';
import { invalidManagerRequest, proxyConversationGet, proxyConversationPost, readBoundedJson } from '@/lib/manager-conversation-route';

export async function GET(request: Request) {
  const query = morningCheckQuery(new URL(request.url).searchParams);
  if (!query) return invalidManagerRequest('invalid_morning_check', '아침 점검을 확인할 매장을 다시 선택해 주세요.');
  return proxyConversationGet(request, '/v1/manager/morning-check', query, MORNING_DETAILS);
}

export async function POST(request: Request) {
  const mutation = morningCheckMutation(await readBoundedJson(request));
  if (!mutation || new URL(request.url).searchParams.size) {
    return invalidManagerRequest('invalid_morning_check', '아침 점검 설정 내용을 다시 확인해 주세요.');
  }
  return proxyConversationPost(request, '/v1/manager/morning-check', mutation, MORNING_DETAILS);
}
