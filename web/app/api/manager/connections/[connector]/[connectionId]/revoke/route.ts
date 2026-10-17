import { proxyManagerJson } from '@/lib/manager-bff';
import { invalidManagerRequest, readBoundedJson } from '@/lib/manager-conversation-route';
import {
  CONNECTION_UPSTREAM_DETAILS,
  connectionPathIds,
  connectionRevokeMutation,
} from '@/lib/manager-connection-mutations';
import { managerProxyContext } from '@/lib/manager-route';

type Context = { params: Promise<{ connector: string; connectionId: string }> };

/** 연결 해제 (P71-F049 L2). 확인 값 `confirmed: true` 가 없으면 상류를 부르지 않는다. */
export async function POST(request: Request, context: Context) {
  const params = await context.params;
  const ids = connectionPathIds(params.connector, params.connectionId);
  const body = connectionRevokeMutation(await readBoundedJson(request));
  if (!ids || !body || new URL(request.url).searchParams.size) {
    return invalidManagerRequest('invalid_connection', '해제할 연결과 확인한 내용을 다시 확인해 주세요.');
  }
  const proxy = await managerProxyContext();
  if (!proxy.ok) return proxy.response;
  return proxyManagerJson({
    ...proxy,
    path: `/v1/manager/connections/${ids.connector}/${ids.connectionId}/revoke`,
    body,
    upstreamDetails: CONNECTION_UPSTREAM_DETAILS,
    requestSignal: request.signal,
  });
}
