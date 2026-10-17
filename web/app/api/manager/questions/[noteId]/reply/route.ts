import { invalidManagerRequest, proxyConversationPost, readBoundedJson } from '@/lib/manager-conversation-route';
import { questionNoteId, questionReplyMutation, REPLY_DETAILS } from '@/lib/manager-questions';

export async function POST(request: Request, context: { params: Promise<{ noteId: string }> }) {
  const { noteId } = await context.params;
  if (!questionNoteId(noteId) || new URL(request.url).search)
    return invalidManagerRequest('invalid_question_reply', '답할 질문과 매장을 다시 확인해 주세요.');
  const mutation = questionReplyMutation(await readBoundedJson(request));
  if (!mutation) return invalidManagerRequest('invalid_question_reply', '답변 내용을 다시 확인해 주세요.');
  return proxyConversationPost(request, `/v1/manager/questions/${noteId}/reply`, mutation, REPLY_DETAILS);
}
