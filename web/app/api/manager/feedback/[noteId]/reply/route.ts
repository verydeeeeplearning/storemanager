import { invalidManagerRequest, proxyConversationPost, readBoundedJson } from '@/lib/manager-conversation-route';
import { interactionId } from '@/lib/manager-interaction';
import { FEEDBACK_DETAILS, feedbackReplyMutation } from '@/lib/manager-task-feedback';

export async function POST(request: Request, context: { params: Promise<{ noteId: string }> }) {
  const id = (await context.params).noteId;
  const mutation = feedbackReplyMutation(await readBoundedJson(request));
  if (!interactionId(id) || !mutation) return invalidManagerRequest('invalid_feedback', '산출물과 현재 진행 방식을 확인해 주세요.');
  return proxyConversationPost(request, `/v1/manager/feedback/${id}/reply`, mutation, FEEDBACK_DETAILS);
}
