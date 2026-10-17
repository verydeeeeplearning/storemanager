import { invalidManagerRequest, proxyConversationGet } from '@/lib/manager-conversation-route';
import { GOAL_PROGRESS_DETAILS, goalProgressQuery } from '@/lib/manager-goal-progress';

export async function GET(request: Request) {
  const query = goalProgressQuery(new URL(request.url).searchParams);
  if (!query) return invalidManagerRequest('invalid_goal_progress_store', '목표 진척을 볼 매장을 선택해 주세요.');
  return proxyConversationGet(request, '/v1/manager/goals/progress', query, GOAL_PROGRESS_DETAILS);
}
