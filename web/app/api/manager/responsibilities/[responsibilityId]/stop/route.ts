import { RESPONSIBILITY_DETAILS, responsibilityId, responsibilityStopMutation } from '@/lib/manager-responsibilities';
import { invalidManagerRequest, proxyConversationPost, readBoundedJson } from '@/lib/manager-conversation-route';

type Context = { params: Promise<{ responsibilityId: string }> };
export async function POST(request: Request, context: Context) {
  const id = responsibilityId((await context.params).responsibilityId);
  const mutation = responsibilityStopMutation(await readBoundedJson(request));
  if (!id || !mutation || new URL(request.url).searchParams.size) {
    return invalidManagerRequest('invalid_responsibility', '중지할 반복 책임과 확인한 내용을 다시 확인해 주세요.');
  }
  return proxyConversationPost(request, `/v1/manager/responsibilities/${id}/stop`, mutation, RESPONSIBILITY_DETAILS);
}
