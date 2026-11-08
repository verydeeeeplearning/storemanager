import { proxyWorkflowChange } from '@/lib/store-workflow-route';
type Context = { params: Promise<{ workflowId: string; changeId: string; action: string }> };
export async function POST(request: Request, context: Context) {
  const { workflowId, changeId, action } = await context.params;
  return proxyWorkflowChange(request, workflowId, changeId, action);
}
