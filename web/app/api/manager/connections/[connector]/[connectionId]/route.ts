import { proxyManagerPatch } from '@/lib/manager-bff';
import { invalidManagerRequest, readBoundedJson } from '@/lib/manager-conversation-route';
import {
  CONNECTION_UPSTREAM_DETAILS,
  connectionEditMutation,
  connectionPathIds,
} from '@/lib/manager-connection-mutations';
import { managerProxyContext } from '@/lib/manager-route';

type Context = { params: Promise<{ connector: string; connectionId: string }> };

/** 연결의 외부 번호 수정 (P71-F049 L2). 상태는 백엔드가 전이 규칙으로 정한다. */
export async function PATCH(request: Request, context: Context) {
  const params = await context.params;
  const ids = connectionPathIds(params.connector, params.connectionId);
  const body = connectionEditMutation(await readBoundedJson(request));
  if (!ids || !body || new URL(request.url).searchParams.size) {
    return invalidManagerRequest('invalid_connection', '수정할 연결과 입력 내용을 다시 확인해 주세요.');
  }
  const proxy = await managerProxyContext();
  if (!proxy.ok) return proxy.response;
  return proxyManagerPatch({
    ...proxy,
    path: `/v1/manager/connections/${ids.connector}/${ids.connectionId}`,
    body,
    upstreamDetails: CONNECTION_UPSTREAM_DETAILS,
    requestSignal: request.signal,
  });
}
