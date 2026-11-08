import { proxyExecutionEvents, type ExecutionRoute } from '@/lib/agent-execution-route';
export const dynamic = 'force-dynamic';
export const maxDuration = 800;
export async function GET(request: Request, context: ExecutionRoute) {
  return proxyExecutionEvents(request, (await context.params).runId);
}
