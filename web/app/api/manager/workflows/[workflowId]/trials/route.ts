import { proxyWorkflow } from '@/lib/store-workflow-route';

type Context = { params: Promise<{ workflowId: string }> };
export async function GET(request: Request, { params }: Context) {
  return proxyWorkflow(request, (await params).workflowId, 'trials');
}
export async function POST(request: Request, { params }: Context) {
  return proxyWorkflow(request, (await params).workflowId, 'trials');
}
