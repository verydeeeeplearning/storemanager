import { proxyWorkflow } from '@/lib/store-workflow-route';
type Context = { params: Promise<{ workflowId: string }> };
export async function PATCH(request: Request, context: Context) { return proxyWorkflow(request, (await context.params).workflowId, 'layout'); }
