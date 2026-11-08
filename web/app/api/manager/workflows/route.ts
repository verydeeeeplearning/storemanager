import { proxyWorkflow } from '@/lib/store-workflow-route';
export async function GET(request: Request) { return proxyWorkflow(request); }
export async function POST(request: Request) { return proxyWorkflow(request); }
