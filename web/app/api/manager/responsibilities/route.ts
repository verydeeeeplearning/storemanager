import { RESPONSIBILITY_DETAILS, responsibilitiesQuery } from '@/lib/manager-responsibilities';
import { invalidManagerRequest, proxyConversationGet } from '@/lib/manager-conversation-route';

export async function GET(request: Request) {
  const query = responsibilitiesQuery(new URL(request.url).searchParams);
  if (!query) return invalidManagerRequest('invalid_responsibility', '반복 책임을 확인할 매장을 다시 선택해 주세요.');
  return proxyConversationGet(request, '/v1/manager/responsibilities', query, RESPONSIBILITY_DETAILS);
}
