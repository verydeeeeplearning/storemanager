import { RESPONSIBILITY_DETAILS, responsibilitiesQuery, responsibilityId } from '@/lib/manager-responsibilities';
import { invalidManagerRequest, proxyConversationGet } from '@/lib/manager-conversation-route';

type Context = { params: Promise<{ responsibilityId: string }> };
export async function GET(request: Request, context: Context) {
  const id = responsibilityId((await context.params).responsibilityId);
  const query = responsibilitiesQuery(new URL(request.url).searchParams);
  if (!id || !query) return invalidManagerRequest('invalid_responsibility', '반복 책임과 매장을 다시 선택해 주세요.');
  return proxyConversationGet(request, `/v1/manager/responsibilities/${id}`, query, RESPONSIBILITY_DETAILS);
}
