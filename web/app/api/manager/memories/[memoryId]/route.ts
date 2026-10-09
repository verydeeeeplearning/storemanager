import { proxyManagerDelete, proxyManagerPatch } from '@/lib/manager-bff';
import { invalidManagerRequest, readBoundedJson } from '@/lib/manager-conversation-route';
import { MEMORY_DETAILS, memoryEditMutation, memoryForgetMutation, memoryId } from '@/lib/manager-memory';
import { managerProxyContext } from '@/lib/manager-route';

type Context = { params: Promise<{ memoryId: string }> };

export async function PATCH(request: Request, route: Context) {
  const id = memoryId((await route.params).memoryId);
  const mutation = memoryEditMutation(await readBoundedJson(request));
  if (!id || !mutation) return invalidManagerRequest('invalid_memory_edit', '고칠 기억과 내용을 다시 확인해 주세요.');
  const context = await managerProxyContext(['owner', 'hq_admin']);
  if (!context.ok) return context.response;
  return proxyManagerPatch({ ...context, path: `/v1/manager/memories/${id}`,
    body: mutation.body, idempotencyKey: mutation.idempotencyKey,
    upstreamDetails: MEMORY_DETAILS, requestSignal: request.signal });
}

export async function DELETE(request: Request, route: Context) {
  const id = memoryId((await route.params).memoryId);
  const mutation = memoryForgetMutation(await readBoundedJson(request));
  if (!id || !mutation) return invalidManagerRequest('invalid_memory_forget', '잊을 기억의 최신 내용을 확인해 주세요.');
  const context = await managerProxyContext(['owner', 'hq_admin']);
  if (!context.ok) return context.response;
  return proxyManagerDelete({ ...context, path: `/v1/manager/memories/${id}`,
    query: mutation.query, idempotencyKey: mutation.idempotencyKey,
    upstreamDetails: MEMORY_DETAILS, requestSignal: request.signal });
}
