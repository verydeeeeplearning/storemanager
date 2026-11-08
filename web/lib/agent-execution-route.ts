import { managerApiBase, managerCaseId, managerError } from '@/lib/manager-bff';
import { invalidManagerRequest, proxyConversationPost, readBoundedJson } from '@/lib/manager-conversation-route';
import { managerProxyContext } from '@/lib/manager-route';

export const executionDetails = new Set(['execution_unavailable', 'execution_conflict', 'agent_execution_not_configured']);
export type ExecutionRoute = { params: Promise<{ runId: string }> };

export function executionMutation(value: unknown, key: string, action: 'start' | 'resume') {
  if (!key || key.length > 200 || /[\x00-\x1f\x7f]/.test(key)) return null;
  if (!value || typeof value !== 'object' || Array.isArray(value)) return null;
  const field = action === 'start' ? 'source_run_id' : 'approval_id';
  const body = value as Record<string, unknown>;
  if (Object.keys(body).length !== 1 || typeof body[field] !== 'string') return null;
  const id = managerCaseId(body[field]);
  return id ? { body: { [field]: id }, idempotencyKey: key } : null;
}

export async function postExecution(request: Request, path: string, action: 'start' | 'resume') {
  const mutation = executionMutation(await readBoundedJson(request), request.headers.get('idempotency-key') ?? '', action);
  if (!mutation) return invalidManagerRequest('invalid_execution_request', '실행 요청을 다시 확인해 주세요.');
  return proxyConversationPost(request, path, mutation, executionDetails);
}

export async function proxyExecutionEvents(request: Request, runId: string) {
  const id = managerCaseId(runId);
  const cursor = request.headers.get('last-event-id');
  if (!id || (cursor !== null && (cursor.length > 512 || /[\r\n]/.test(cursor)))) {
    return invalidManagerRequest('invalid_execution_stream', '실행 기록을 다시 선택해 주세요.');
  }
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  const base = managerApiBase(context.apiUrl);
  if (!base) return managerError(503, 'manager_upstream_not_configured', '운영 API 설정을 확인해 주세요.', false, '관리자에게 문의해 주세요.');
  const controller = new AbortController();
  const abort = () => controller.abort();
  request.signal.addEventListener('abort', abort, { once: true });
  if (request.signal.aborted) controller.abort();
  const timer = setTimeout(abort, context.timeoutMs);
  const target = { path: `/v1/manager/agent-executions/${id}/events` };
  try {
    const upstream = await fetch(`${base}${target.path}`, {
      method: 'GET', cache: 'no-store', redirect: 'error', signal: controller.signal,
      headers: { authorization: `Bearer ${context.accessToken}`, accept: 'text/event-stream',
        ...(cursor === null ? {} : { 'last-event-id': cursor }) },
    });
    clearTimeout(timer); // Limit the handshake; a valid stream can remain open.
    if (!upstream.ok || !upstream.body || !upstream.headers.get('content-type')?.startsWith('text/event-stream')) {
      await upstream.body?.cancel();
      const status = [401, 403, 404, 409, 422, 429, 503].includes(upstream.status) ? upstream.status : 502;
      return managerError(status, 'execution_stream_unavailable', '실행 기록을 연결하지 못했습니다.',
        status === 429 || status === 502,
        status === 401 ? '다시 로그인해 주세요.' : status === 503
          ? '기능이 준비되었는지 관리자에게 확인해 주세요.' : '현재 계정과 실행 상태를 확인해 주세요.');
    }
    return new Response(upstream.body, { headers: { 'content-type': 'text/event-stream',
      'cache-control': 'private, no-store', 'x-accel-buffering': 'no' } });
  } catch {
    return managerError(502, 'execution_stream_unavailable', '실행 기록 연결이 끊겼습니다.', true, '같은 실행 기록에 다시 연결해 주세요.');
  } finally {
    clearTimeout(timer);
    // Fetch keeps its abort signal after headers; a browser disconnect closes only this relay.
  }
}
