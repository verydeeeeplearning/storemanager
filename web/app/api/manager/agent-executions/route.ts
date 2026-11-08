import { postExecution } from '@/lib/agent-execution-route';
export async function POST(request: Request) {
  return postExecution(request, '/v1/manager/agent-executions', 'start');
}
