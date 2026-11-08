export const STORE_WORKFLOWS_PATH = '/store/workflows';

export type WorkflowNodeType = 'start' | 'read' | 'calculate' | 'condition' | 'decide' | 'verify' | 'notify';
export type WorkflowNode = { id: string; type: WorkflowNodeType; label: string; parameters: Record<string, string | number> };
export type WorkflowEdge = { id: string; source: string; target: string; branch: 'next' | 'yes' | 'no' };
export type WorkflowDefinition = {
  schema_version: 1; title: string;
  trigger: { kind: 'manual' | 'daily'; time?: string; timezone?: string; weekdays?: number[]; friday_time?: string };
  nodes: WorkflowNode[]; edges: WorkflowEdge[];
};
export type WorkflowLayout = { positions: { node_id: string; x: number; y: number }[] };
export type WorkflowValidation = { valid: boolean; issues: { code: string; path: string; message: string }[] };
export type StoreWorkflow = {
  workflow_id: string; store_id: string; title: string;
  draft_revision: number; active_revision: number | null; layout_revision: number;
  control_version: number; cancellation_epoch: number;
  schedule: { next_due_at: string | null; timezone: string | null; last_error: string | null; last_checked_at: string | null };
  state: 'draft' | 'active' | 'paused' | 'stopped'; definition: WorkflowDefinition; layout: WorkflowLayout;
  validation: WorkflowValidation; semantic_digest: string; updated_at: string;
};
export type WorkflowCapabilities = {
  schema_version: 1; node_types: { type: WorkflowNodeType; label: string; parameters: Record<string, unknown> }[];
  unsupported: string[];
  execution_configured?: boolean; scheduling_configured?: boolean;
  trials_configured?: boolean; checks_configured?: boolean; change_sets_configured?: boolean;
  decision_available?: boolean;
  execution_worker?: { status: 'running' | 'busy' | 'stale' | 'stopped' | 'unconfigured' | 'offline'; workflow_ids?: string[] | null; last_poll_at?: string | null; last_success_at?: string | null; last_error?: string | null };
};
export type WorkflowTrial = {
  trial_id: string; workflow_id: string; revision: number; business_date: string; created_at: string;
  simulation_only: true; status: 'completed' | 'failed'; error_code: string | null;
  input_snapshot: { sales_krw?: number; direct_cost_krw?: number; shortage_count?: number; incomplete: boolean; stale: boolean;
    decision?: WorkflowDecisionAnswer };
  steps: { node_id: string; node_type: string; ordinal: number; output: Record<string, unknown> }[];
  simulation_result: { simulated_verified?: boolean; reason_codes?: string[]; message?: string; result_kind?: string;
    shortage?: { count?: number } | null;
    margin?: { total_direct_cost_margin_krw?: number | null; direct_cost_margin_rate?: number | null } | null };
};
export type WorkflowRunStep = {
  node_id: string; node_type: string; ordinal: number; output: Record<string, unknown>;
  status?: 'completed' | 'withheld' | null; reason_codes?: string[]; source_refs?: string[]; branch?: 'yes' | 'no' | null;
  started_at?: string | null; finished_at?: string | null; duration_ms?: number | null;
};
export type WorkflowCheckIssue = { code: string; case_id: string | null; path: string | null; message: string };
export type WorkflowCheckReport = {
  status: 'passed' | 'warning' | 'blocked'; blocking: WorkflowCheckIssue[]; warnings: WorkflowCheckIssue[];
  cases: { case_id: string; label: string; expected_status: string; passed: boolean;
    outcome: { status: string; branches: Record<string, string>; error_code: string | null } | null }[];
  semantic_digest?: string; draft_revision?: number; business_date?: string;
};
export type WorkflowChange = {
  change_id: string; workflow_id: string; store_id: string; actor_id: string; origin: 'manager' | 'studio'; source_message_id: string | null;
  status: 'applied' | 'blocked' | 'cancelled' | 'undone' | 'save_failed'; operations: Record<string, unknown>[]; summary: string[];
  base_draft_revision: number; base_active_revision: number | null; base_control_version: number; base_state: StoreWorkflow['state'];
  proposed_semantic_digest: string; check: WorkflowCheckReport; result_revision: number | null; undo_revision: number | null;
  failure_code: string | null; created_at: string; updated_at: string; closed_at: string | null;
};
export type WorkflowRun = {
  steps?: WorkflowRunStep[];
  run_id?: string; workflow_id?: string; store_id?: string; case_id?: string; revision?: number; business_date?: string;
  status?: string; state?: string; created_at?: string; updated_at?: string; finished_at?: string;
  trigger_kind?: 'manual' | 'schedule'; scheduled_for_at?: string | null; coalesced_from_at?: string | null;
  conversation_id?: string | null; message_id?: string | null; agent_run_id?: string | null; trace_id?: string | null; error_code?: string | null;
  result?: { status?: string; business_date?: string; verified?: boolean; reason_codes?: string[]; source_refs?: string[]; message?: string;
    result_kind?: 'direct_cost_margin' | 'inventory_shortage'; shortage?: WorkflowShortage | null;
    margin?: { total_sales_krw?: number | null; total_direct_ingredient_cost_krw?: number | null;
      total_direct_cost_margin_krw?: number | null; direct_cost_margin_rate?: number | null } | null } | null;
};

export type WorkflowDecisionAnswer = 'yes' | 'no' | 'unavailable';
export type WorkflowShortage = { count?: number; as_of?: string; items?: { sku?: string; unit?: string | null;
  available_quantity?: string | null; reorder_on?: string | null; depletion_on?: string | null }[] };

export const WORKFLOW_BLOCKS: Record<WorkflowNodeType, { label: string; description: string; parameters: WorkflowNode['parameters'] }> = {
  start: { label: '시작하기', description: '이 업무를 시작하는 조건', parameters: {} },
  read: { label: '자료 확인', description: '매출·직접원가 또는 재고 자료를 확인합니다', parameters: { source: 'store_margin' } },
  calculate: { label: '계산·비교', description: '마진이나 재주문 시점이 된 재고 품목을 계산합니다', parameters: { operation: 'direct_cost_margin' } },
  condition: { label: '조건 나누기', description: '자료, 금액, 부족 품목 수에 따라 다음 일을 나눕니다', parameters: { predicate: 'data_complete' } },
  decide: { label: 'Decision 분기', description: '확인한 근거를 보고 예·아니요로 다음 일을 나눕니다',
    parameters: { question: '오늘 점주가 바로 확인해야 하는 상황인가요?' } },
  verify: { label: '결과 확인', description: '원천 자료와 결과를 대조합니다', parameters: { check: 'source_reconciliation' } },
  notify: { label: '알려 주기', description: '이 앱에서 결과를 확인합니다', parameters: { channel: 'in_app' } },
};

/** Condition and Decision steps branch yes/no; notify ends the flow; every other step has one next. */
export function workflowBranches(type: WorkflowNodeType): readonly WorkflowEdge['branch'][] {
  return type === 'notify' ? [] : type === 'condition' || type === 'decide' ? ['yes', 'no'] : ['next'];
}

export function newWorkflowNode(type: WorkflowNodeType): WorkflowNode {
  return { id: `step_${crypto.randomUUID().replaceAll('-', '')}`, type, label: WORKFLOW_BLOCKS[type].label,
    parameters: { ...WORKFLOW_BLOCKS[type].parameters } };
}

export function initialWorkflow(template: boolean): { definition: WorkflowDefinition; layout: WorkflowLayout } {
  const types: WorkflowNodeType[] = template ? ['start', 'read', 'calculate', 'verify', 'notify'] : ['start'];
  const nodes = types.map(newWorkflowNode);
  return { definition: { schema_version: 1, title: template ? '매출·직접원가 확인' : '새 업무 방식',
    trigger: { kind: 'manual' }, nodes,
    edges: nodes.slice(1).map((node, index) => ({ id: `link_${index}`, source: nodes[index].id, target: node.id, branch: 'next' })) },
  layout: { positions: nodes.map((node, index) => ({ node_id: node.id, x: 32 + index % 2 * 272, y: 32 + Math.floor(index / 2) * 160 })) } };
}

/** One outgoing connection per named branch; cycles are refused before saving. */
export function connectWorkflow(definition: WorkflowDefinition, source: string, target: string, branch: WorkflowEdge['branch']): WorkflowDefinition {
  const from = definition.nodes.find((node) => node.id === source);
  const to = definition.nodes.find((node) => node.id === target);
  if (!from || !to || source === target || to.type === 'start') throw new Error('시작 블록 이외의 다른 단계를 선택해 주세요.');
  if (from.type === 'notify') throw new Error('알려 주기는 마지막 단계입니다. 그 앞에 필요한 일을 연결해 주세요.');
  if (!workflowBranches(from.type).includes(branch)) throw new Error('이 단계에 맞는 경로를 선택해 주세요.');
  const edges = definition.edges.filter((edge) => edge.source !== source || edge.branch !== branch);
  const pending = [target]; const seen = new Set<string>();
  while (pending.length) {
    const id = pending.pop()!;
    if (id === source) throw new Error('같은 일을 끝없이 반복하는 연결은 만들 수 없습니다.');
    if (seen.has(id)) continue;
    seen.add(id); pending.push(...edges.filter((edge) => edge.source === id).map((edge) => edge.target));
  }
  return { ...definition, edges: [...edges, { id: `link_${crypto.randomUUID().replaceAll('-', '')}`, source, target, branch }] };
}

export class WorkflowRequestError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

function record(value: unknown): value is Record<string, unknown> { return typeof value === 'object' && value !== null && !Array.isArray(value); }
function validationResult(value: unknown): boolean {
  return record(value) && typeof value.valid === 'boolean' && Array.isArray(value.issues)
    && value.issues.every((issue) => record(issue) && ['code', 'path', 'message'].every((key) => typeof issue[key] === 'string'));
}
function scheduleResult(value: unknown): boolean {
  return record(value) && ['next_due_at', 'timezone', 'last_error', 'last_checked_at'].every((key) => value[key] === null || typeof value[key] === 'string');
}
function workflowResult(value: unknown): boolean {
  if (!record(value) || !['workflow_id', 'store_id', 'title'].every((key) => typeof value[key] === 'string')
    || !['draft_revision', 'layout_revision'].every((key) => Number.isSafeInteger(value[key]) && Number(value[key]) > 0)
    || !['control_version', 'cancellation_epoch'].every((key) => Number.isSafeInteger(value[key]) && Number(value[key]) >= 0)
    || !scheduleResult(value.schedule)
    || !(value.active_revision === null || Number.isSafeInteger(value.active_revision) && Number(value.active_revision) > 0)
    || !['draft', 'active', 'paused', 'stopped'].includes(String(value.state)) || !validationResult(value.validation)) return false;
  const d = value.definition; const layout = value.layout;
  return record(d) && d.schema_version === 1 && typeof d.title === 'string' && record(d.trigger)
    && ['manual', 'daily'].includes(String(d.trigger.kind)) && (d.trigger.weekdays === undefined || Array.isArray(d.trigger.weekdays))
    && Array.isArray(d.nodes) && d.nodes.every((node) => record(node) && typeof node.id === 'string' && typeof node.label === 'string'
      && Object.hasOwn(WORKFLOW_BLOCKS, String(node.type)) && record(node.parameters))
    && Array.isArray(d.edges) && d.edges.every((edge) => record(edge) && ['id', 'source', 'target'].every((key) => typeof edge[key] === 'string')
      && ['next', 'yes', 'no'].includes(String(edge.branch)))
    && record(layout) && Array.isArray(layout.positions) && layout.positions.every((p) => record(p) && typeof p.node_id === 'string'
      && typeof p.x === 'number' && Number.isFinite(p.x) && typeof p.y === 'number' && Number.isFinite(p.y));
}
const CHANGE_STATUSES = ['applied', 'blocked', 'cancelled', 'undone', 'save_failed'];
function checkResult(value: unknown): boolean {
  return record(value) && ['passed', 'warning', 'blocked'].includes(String(value.status))
    && Array.isArray(value.blocking) && Array.isArray(value.warnings) && Array.isArray(value.cases)
    && [...value.blocking, ...value.warnings].every((issue) => record(issue) && typeof issue.code === 'string' && typeof issue.message === 'string');
}
function changeResult(value: unknown): boolean {
  return record(value) && typeof value.change_id === 'string' && CHANGE_STATUSES.includes(String(value.status))
    && Array.isArray(value.summary) && value.summary.every((line) => typeof line === 'string')
    && Number.isSafeInteger(value.base_draft_revision) && checkResult(value.check)
    && [value.result_revision, value.undo_revision].every((revision) => revision === null || Number.isSafeInteger(revision));
}
function resultMatches(value: unknown, suffix: string, method: string): boolean {
  if (!record(value)) return false;
  if (/\/changes\/[^/]+\/(undo|cancel)$/.test(suffix)) return changeResult(value);
  if (suffix.endsWith('/changes')) return Array.isArray(value.changes) && value.changes.every(changeResult);
  if (suffix.endsWith('/check')) return checkResult(value);
  if (suffix === 'capabilities') return value.schema_version === 1 && Array.isArray(value.node_types)
    && value.node_types.every((item) => record(item) && typeof item.type === 'string');
  if (!suffix && method === 'GET') return Array.isArray(value.workflows) && value.workflows.every(workflowResult);
  if (suffix.endsWith('/validate')) return validationResult(value);
  if (suffix.endsWith('/runs')) return method === 'GET' ? Array.isArray(value.runs) && value.runs.every(record)
    : typeof value.run_id === 'string';
  if (suffix.endsWith('/trials')) {
    const trial = (item: unknown) => record(item) && typeof item.trial_id === 'string' && item.simulation_only === true
      && Number.isSafeInteger(item.revision) && ['completed', 'failed'].includes(String(item.status))
      && record(item.input_snapshot) && record(item.simulation_result) && Array.isArray(item.steps);
    return method === 'GET' ? Array.isArray(value.trials) && value.trials.every(trial) : trial(value);
  }
  if (suffix.endsWith('/revisions')) return Array.isArray(value.revisions);
  return workflowResult(value);
}

export async function workflowRequest<T>(storeId: string, suffix = '', body?: unknown, method = 'POST', signal?: AbortSignal): Promise<T> {
  const path = suffix === 'capabilities' ? '/api/manager/workflow-capabilities' : `/api/manager/workflows${suffix}`;
  let response: Response;
  try {
    response = await fetch(`${path}?store_id=${encodeURIComponent(storeId)}`, {
      method: body === undefined ? 'GET' : method, cache: 'no-store', signal,
      ...(body === undefined ? {} : { headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) }),
    });
  } catch (error) {
    if (signal?.aborted) throw error;
    throw new WorkflowRequestError(0, '서버의 응답을 확인하지 못했습니다. 다시 보내기 전에 최신 상태를 조회해 주세요.');
  }
  const value = await response.json().catch(() => null);
  if (!response.ok) throw new WorkflowRequestError(response.status,
    response.status === 409 ? '다른 화면에서 바뀐 내용이 있습니다. 작성한 내용과 최신본을 비교해 주세요.'
      : response.status === 401 ? '다시 로그인해 주세요.'
        : response.status === 403 ? '이 매장에서 업무 방식을 바꿀 권한이 없습니다.'
          : response.status === 503 ? '지금은 이 요청을 처리할 수 없습니다. 연결 상태와 실행 준비를 확인해 주세요.'
            : value?.message ?? '요청을 처리하지 못했습니다. 입력한 설정을 확인해 주세요.');
  if (!resultMatches(value, suffix, body === undefined ? 'GET' : method)) throw new WorkflowRequestError(502, '서버의 저장 결과를 확인하지 못했습니다. 최신 상태를 조회해 주세요.');
  return value as T;
}
