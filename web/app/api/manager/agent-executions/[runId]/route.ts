import { executionDetails, type ExecutionRoute } from '@/lib/agent-execution-route';
import { managerCaseId } from '@/lib/manager-bff';
import { invalidManagerRequest, proxyConversationGet } from '@/lib/manager-conversation-route';
export async function GET(request: Request, context: ExecutionRoute) {
  const id = managerCaseId((await context.params).runId);
  if (!id) return invalidManagerRequest('invalid_execution', '실행 기록을 다시 선택해 주세요.');
  return proxyConversationGet(request, `/v1/manager/agent-executions/${id}`, {}, executionDetails);
}
