import { invalidManagerRequest, proxyConversationGet } from '@/lib/manager-conversation-route';
import { ACTIVITY_DETAILS, activityListQuery } from '@/lib/manager-activity';

export async function GET(request: Request) {
  const query = activityListQuery(new URL(request.url).searchParams);
  if (!query) return invalidManagerRequest('invalid_activity_store', '활동 기록을 볼 매장을 선택해 주세요.');
  return proxyConversationGet(request, '/v1/manager/activity', query, ACTIVITY_DETAILS);
}
