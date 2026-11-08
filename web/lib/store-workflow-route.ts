import { managerResourceId } from './manager-conversation-bff';
import { invalidManagerRequest, readBoundedJson } from './manager-conversation-route';
import { proxyManagerGet, proxyManagerJson, proxyManagerPatch } from './manager-bff';
import { managerProxyContext } from './manager-route';

const FIELDS: Record<string, readonly string[]> = {
  create: ['command_id', 'definition', 'layout'], draft: ['command_id', 'expected_revision', 'definition'],
  layout: ['command_id', 'expected_revision', 'layout'], validate: ['draft_revision'],
  activate: ['command_id', 'draft_revision', 'expected_active_revision', 'expected_control_version'],
  control: ['command_id', 'expected_active_revision', 'expected_control_version', 'action'], runs: ['command_id', 'draft_revision'],
  trials: ['command_id', 'draft_revision', 'business_date', 'synthetic_inputs'],
  check: ['draft_revision', 'business_date'],
};
function record(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}
function exact(value: unknown, fields: readonly string[]): value is Record<string, unknown> {
  return record(value) && Object.keys(value).sort().join(',') === [...fields].sort().join(',');
}
function revision(value: unknown) { return Number.isSafeInteger(value) && Number(value) > 0; }
function validBody(raw: unknown, action: string): boolean {
  const fields = FIELDS[action];
  const optional = action === 'control' && record(raw) && 'expected_draft_revision' in raw ? ['expected_draft_revision'] : [];
  if (!fields || !exact(raw, [...fields, ...optional])) return false;
  if ('command_id' in raw && (typeof raw.command_id !== 'string' || !managerResourceId(raw.command_id))) return false;
  if ('expected_revision' in raw && !revision(raw.expected_revision)) return false;
  if ('draft_revision' in raw && !revision(raw.draft_revision)) return false;
  if ('expected_draft_revision' in raw && !revision(raw.expected_draft_revision)) return false;
  if ('expected_control_version' in raw && (!Number.isSafeInteger(raw.expected_control_version) || Number(raw.expected_control_version) < 0)) return false;
  if ('expected_active_revision' in raw && raw.expected_active_revision !== null && !revision(raw.expected_active_revision)) return false;
  if ('action' in raw && !['pause', 'resume', 'stop'].includes(String(raw.action))) return false;
  if ((action === 'trials' || action === 'check')
    && (typeof raw.business_date !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(raw.business_date))) return false;
  if (action === 'trials') {
    // One source per trial: margin amounts or an inventory shortage count, plus an optional synthetic Decision.
    const inputs = raw.synthetic_inputs;
    if (!record(inputs) || Object.keys(inputs).some((key) => !['sales_krw', 'direct_cost_krw', 'shortage_count', 'incomplete', 'stale', 'decision'].includes(key))) return false;
    const margin = 'sales_krw' in inputs || 'direct_cost_krw' in inputs; const inventory = 'shortage_count' in inputs;
    if (margin === inventory
      || (margin && !['sales_krw', 'direct_cost_krw'].every((key) => Number.isSafeInteger(inputs[key]) && Number(inputs[key]) >= 0 && Number(inputs[key]) <= 1e12))
      || (inventory && !(Number.isSafeInteger(inputs.shortage_count) && Number(inputs.shortage_count) >= 0 && Number(inputs.shortage_count) <= 2000))
      || !['incomplete', 'stale'].every((key) => !(key in inputs) || typeof inputs[key] === 'boolean')
      || ('decision' in inputs && !['yes', 'no', 'unavailable'].includes(String(inputs.decision)))) return false;
  }
  if ('definition' in raw) {
    const d = raw.definition;
    if (!exact(d, ['schema_version', 'title', 'trigger', 'nodes', 'edges']) || d.schema_version !== 1
      || typeof d.title !== 'string' || !record(d.trigger) || !Array.isArray(d.nodes) || d.nodes.length > 100
      || !Array.isArray(d.edges) || d.edges.length > 200) return false;
    if (!d.nodes.every((node) => exact(node, ['id', 'type', 'label', 'parameters']) && record(node.parameters))) return false;
    if (!d.edges.every((edge) => exact(edge, ['id', 'source', 'target', 'branch']))) return false;
  }
  if ('layout' in raw && (!exact(raw.layout, ['positions']) || !Array.isArray(raw.layout.positions)
    || raw.layout.positions.length > 100 || !raw.layout.positions.every((p) => exact(p, ['node_id', 'x', 'y'])
      && typeof p.node_id === 'string' && typeof p.x === 'number' && Number.isFinite(p.x) && typeof p.y === 'number' && Number.isFinite(p.y)))) return false;
  return true;
}

/** Verified session and one store query; no browser identity claims reach the API. */
export async function proxyWorkflow(request: Request, workflowId?: string, action?: string) {
  const storeValues = new URL(request.url).searchParams.getAll('store_id');
  const storeId = storeValues.length === 1 ? managerResourceId(storeValues[0]) : null;
  const id = workflowId === undefined ? undefined : managerResourceId(workflowId);
  if (!storeId || id === null) return invalidManagerRequest('invalid_workflow_scope', '현재 매장과 업무를 확인해 주세요.');
  const context = await managerProxyContext(['owner', 'hq_admin', 'store_manager']);
  if (!context.ok) return context.response;
  const path = action === 'capabilities' ? '/v1/manager/workflow-capabilities'
    : `/v1/manager/workflows${id ? `/${id}` : ''}${action && action !== 'create' ? `/${action}` : ''}`;
  const input = { ...context, path, query: { store_id: storeId }, requestSignal: request.signal };
  if (request.method === 'GET') return proxyManagerGet(input);
  const body = await readBoundedJson(request);
  if (!validBody(body, action ?? 'create')) return invalidManagerRequest('invalid_workflow_request', '업무 방식의 요청 내용을 확인해 주세요.');
  return (request.method === 'PATCH' ? proxyManagerPatch : proxyManagerJson)({ ...input, body });
}

/** Undo or cancel one recorded change; the server decides which versions it touches. */
export async function proxyWorkflowChange(request: Request, workflowId: string, changeId: string, action: string) {
  const storeValues = new URL(request.url).searchParams.getAll('store_id');
  const storeId = storeValues.length === 1 ? managerResourceId(storeValues[0]) : null;
  const id = managerResourceId(workflowId); const change = managerResourceId(changeId);
  if (!storeId || !id || !change || !['undo', 'cancel'].includes(action)) return invalidManagerRequest('invalid_workflow_scope', '현재 매장과 변경 내용을 확인해 주세요.');
  const context = await managerProxyContext(['owner', 'hq_admin', 'store_manager']);
  if (!context.ok) return context.response;
  const body = await readBoundedJson(request);
  if (!exact(body, ['command_id']) || typeof body.command_id !== 'string' || !managerResourceId(body.command_id)) {
    return invalidManagerRequest('invalid_workflow_request', '변경 처리 요청을 확인해 주세요.');
  }
  return proxyManagerJson({ ...context, path: `/v1/manager/workflows/${id}/changes/${change}/${action}`,
    query: { store_id: storeId }, requestSignal: request.signal, body });
}
