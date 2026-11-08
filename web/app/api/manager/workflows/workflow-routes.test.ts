import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
vi.mock('@/lib/manager-route', () => ({ managerProxyContext: vi.fn() }));
import { managerProxyContext } from '@/lib/manager-route';
import { managerError } from '@/lib/manager-bff';
import { GET, POST } from './route';
import { PATCH as saveDraft } from './[workflowId]/draft/route';
import { PATCH as saveLayout } from './[workflowId]/layout/route';
import { POST as activate } from './[workflowId]/activate/route';
import { POST as run } from './[workflowId]/runs/route';
import { POST as trial } from './[workflowId]/trials/route';
import { POST as control } from './[workflowId]/control/route';
import { POST as check } from './[workflowId]/check/route';
import { GET as changes } from './[workflowId]/changes/route';
import { POST as closeChange } from './[workflowId]/changes/[changeId]/[action]/route';
import { GET as capabilities } from '../workflow-capabilities/route';
import { initialWorkflow } from '@/lib/store-workflow';

const STORE = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const WORKFLOW = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const COMMAND = 'cccccccc-cccc-4ccc-8ccc-cccccccccccc';
const context = { params: Promise.resolve({ workflowId: WORKFLOW }) };
function request(body?: unknown, suffix = '', method = 'POST', query = `store_id=${STORE}`) {
  return new Request(`http://local/api/manager/workflows${suffix}?${query}`, { method: body ? method : 'GET',
    headers: { 'content-type': 'application/json', 'x-role': 'owner', 'x-tenant-id': 'forged' }, ...(body ? { body: JSON.stringify(body) } : {}) });
}
beforeEach(() => vi.mocked(managerProxyContext).mockResolvedValue({ ok: true, accessToken: 'verified', apiUrl: 'https://api.example', timeoutMs: 5000 }));
afterEach(() => { vi.unstubAllGlobals(); vi.clearAllMocks(); });
function upstream(status = 200) {
  const transport = vi.fn(async (_url: URL, _init?: RequestInit) => new Response(JSON.stringify(status === 409 ? { detail: { message: 'secret' } } : {}),
    { status, headers: { 'content-type': 'application/json' } })); vi.stubGlobal('fetch', transport); return transport;
}

describe('authenticated workflow BFF', () => {
  it('forwards only selected store scope and verified credentials for list and capabilities', async () => {
    const transport = upstream();
    await GET(request(undefined, '', 'GET', `store_id=${STORE}&tenant_id=forged&role=owner`));
    await capabilities(request());
    expect(transport.mock.calls.map(([url]) => String(url))).toEqual([
      `https://api.example/v1/manager/workflows?store_id=${STORE}`,
      `https://api.example/v1/manager/workflow-capabilities?store_id=${STORE}`,
    ]);
    expect(transport.mock.calls[0][1]?.headers).toEqual({ authorization: 'Bearer verified' });
    expect(vi.mocked(managerProxyContext)).toHaveBeenCalledWith(['owner', 'hq_admin', 'store_manager']);
  });
  it('preserves definition/layout and CAS as separate authenticated mutation requests', async () => {
    const transport = upstream(); const content = initialWorkflow(true);
    expect((await POST(request({ command_id: COMMAND, ...content }))).status).toBe(200);
    await saveDraft(request({ command_id: COMMAND, expected_revision: 3, definition: content.definition }, '/draft', 'PATCH'), context);
    await saveLayout(request({ command_id: COMMAND, expected_revision: 7, layout: content.layout }, '/layout', 'PATCH'), context);
    await activate(request({ command_id: COMMAND, draft_revision: 4, expected_active_revision: null, expected_control_version: 0 }, '/activate'), context);
    await run(request({ command_id: COMMAND, draft_revision: 4 }, '/runs'), context);
    expect(transport.mock.calls.map(([, init]) => init?.method)).toEqual(['POST', 'PATCH', 'PATCH', 'POST', 'POST']);
    expect(JSON.parse(String(transport.mock.calls[1][1]?.body))).toEqual({ command_id: COMMAND, expected_revision: 3, definition: content.definition });
    expect(String(transport.mock.calls[2][0])).toContain(`/${WORKFLOW}/layout?store_id=${STORE}`);
  });
  it('rejects duplicate store, route traversal, extra authority claims and oversized input before fetch', async () => {
    const transport = upstream();
    expect((await GET(request(undefined, '', 'GET', `store_id=${STORE}&store_id=${STORE}`))).status).toBe(400);
    expect((await saveLayout(request({ command_id: COMMAND, expected_revision: 1, layout: { positions: [] } }),
      { params: Promise.resolve({ workflowId: '../conversations' }) })).status).toBe(400);
    expect((await POST(request({ command_id: COMMAND, ...initialWorkflow(false), tenant_id: 'forged' }))).status).toBe(400);
    const content = initialWorkflow(false); content.definition.title = 'x'.repeat(33000);
    expect((await POST(request({ command_id: COMMAND, ...content }))).status).toBe(400);
    expect(transport).not.toHaveBeenCalled();
  });
  it('preserves conflict status without exposing arbitrary upstream details', async () => {
    upstream(409); const response = await run(request({ command_id: COMMAND, draft_revision: 2 }), context);
    expect(response.status).toBe(409); expect(JSON.stringify(await response.json())).not.toContain('secret');
  });
  it('does not call upstream without verified authentication', async () => {
    const transport = upstream();
    vi.mocked(managerProxyContext).mockResolvedValue({ ok: false, response: managerError(401, 'unauthorized', '로그인이 필요합니다.', false, '로그인') });
    expect((await GET(request())).status).toBe(401); expect(transport).not.toHaveBeenCalled();
  });
  it('requires the control version and validates isolated trial inputs before forwarding', async () => {
    const transport = upstream();
    expect((await control(request({ command_id: COMMAND, expected_active_revision: 1, action: 'pause' }), context)).status).toBe(400);
    expect((await control(request({ command_id: COMMAND, expected_active_revision: 1, expected_control_version: 2, expected_draft_revision: 3, action: 'pause' }), context)).status).toBe(200);
    const body = { command_id: COMMAND, draft_revision: 3, business_date: '2026-10-24', synthetic_inputs: { sales_krw: 100000, direct_cost_krw: 30000, stale: false } };
    expect((await trial(request(body), context)).status).toBe(200);
    expect((await trial(request({ ...body, synthetic_inputs: { ...body.synthetic_inputs, actor_id: STORE } }), context)).status).toBe(400);
    expect((await trial(request({ ...body, synthetic_inputs: { sales_krw: true, direct_cost_krw: 1 } }), context)).status).toBe(400);
    expect(transport).toHaveBeenCalledTimes(2);
    expect(String(transport.mock.calls[1][0])).toContain('/trials?store_id=');
  });
  it('accepts margin or inventory trial inputs with an optional synthetic Decision, never both sources', async () => {
    const transport = upstream();
    const base = { command_id: COMMAND, draft_revision: 3, business_date: '2026-10-24' };
    expect((await trial(request({ ...base, synthetic_inputs: { shortage_count: 4, decision: 'unavailable' } }), context)).status).toBe(200);
    expect((await trial(request({ ...base, synthetic_inputs: { shortage_count: 4, sales_krw: 1, direct_cost_krw: 0 } }), context)).status).toBe(400);
    expect((await trial(request({ ...base, synthetic_inputs: { shortage_count: 2001 } }), context)).status).toBe(400);
    expect((await trial(request({ ...base, synthetic_inputs: { sales_krw: 1, direct_cost_krw: 0, decision: 'maybe' } }), context)).status).toBe(400);
    expect((await trial(request({ ...base, synthetic_inputs: { stale: true } }), context)).status).toBe(400);
    expect(transport).toHaveBeenCalledTimes(1);
  });
  it('forwards change-set listing, undo/cancel and standard checks with exact bodies only', async () => {
    const transport = upstream();
    const CHANGE = 'dddddddd-dddd-4ddd-8ddd-dddddddddddd';
    const closing = (changeId: string, action: string) => ({ params: Promise.resolve({ workflowId: WORKFLOW, changeId, action }) });
    expect((await changes(request(), context)).status).toBe(200);
    expect((await closeChange(request({ command_id: COMMAND }), closing(CHANGE, 'undo'))).status).toBe(200);
    expect((await closeChange(request({ command_id: COMMAND }), closing(CHANGE, 'cancel'))).status).toBe(200);
    expect((await check(request({ draft_revision: 3, business_date: '2026-10-25' }), context)).status).toBe(200);
    expect(transport.mock.calls.map(([url]) => new URL(String(url)).pathname)).toEqual([
      `/v1/manager/workflows/${WORKFLOW}/changes`,
      `/v1/manager/workflows/${WORKFLOW}/changes/${CHANGE}/undo`,
      `/v1/manager/workflows/${WORKFLOW}/changes/${CHANGE}/cancel`,
      `/v1/manager/workflows/${WORKFLOW}/check`,
    ]);
    expect((await closeChange(request({ command_id: COMMAND }), closing(CHANGE, 'apply'))).status).toBe(400);
    expect((await closeChange(request({ command_id: COMMAND }), closing('../intents', 'undo'))).status).toBe(400);
    expect((await closeChange(request({ command_id: COMMAND, expected_control_version: 1 }), closing(CHANGE, 'undo'))).status).toBe(400);
    expect((await check(request({ draft_revision: 3, business_date: 'tomorrow' }), context)).status).toBe(400);
    expect(transport).toHaveBeenCalledTimes(4);
  });
});

