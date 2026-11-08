import { executionDetails, type ExecutionRoute } from '@/lib/agent-execution-route';
import { managerCaseId } from '@/lib/manager-bff';
import { invalidManagerRequest, proxyConversationPost } from '@/lib/manager-conversation-route';
export async function POST(request: Request, context: ExecutionRoute) {
  const id = managerCaseId((await context.params).runId);
  if (!id) return invalidManagerRequest('invalid_execution', '실행 기록을 다시 선택해 주세요.');
  return proxyConversationPost(request, `/v1/manager/agent-executions/${id}/stop`, { body: {}, idempotencyKey: `stop:${id}` }, executionDetails);
}
