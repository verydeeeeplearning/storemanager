import { QUESTIONS_DETAILS, questionsQuery } from '@/lib/manager-questions';
import { invalidManagerRequest, proxyConversationGet } from '@/lib/manager-conversation-route';

export async function GET(request: Request) {
  const query = questionsQuery(new URL(request.url).searchParams);
  if (!query) return invalidManagerRequest('invalid_questions_query', '질문을 확인할 매장을 다시 선택해 주세요.');
  return proxyConversationGet(request, '/v1/manager/questions', query, QUESTIONS_DETAILS);
}
