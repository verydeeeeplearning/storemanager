import { invalidManagerRequest, proxyConversationGet } from '@/lib/manager-conversation-route';
import { questionsQuery } from '@/lib/manager-questions';
import { FEEDBACK_DETAILS } from '@/lib/manager-task-feedback';

export async function GET(request: Request) {
  const query = questionsQuery(new URL(request.url).searchParams);
  if (!query) return invalidManagerRequest('invalid_feedback', '산출물의 매장과 업무를 확인해 주세요.');
  return proxyConversationGet(request, '/v1/manager/feedback', query, FEEDBACK_DETAILS);
}
