/**
 * PLAN68 U03/U04 화면 상태. 서버 응답을 화면 문구로 바꾸는 순수 함수만 둔다.
 *
 * 🔒 서버의 `error_code`, `detail`, 내부 ID 는 문구에 넣지 않는다. 문구는 아래 고정 표에서만 온다.
 */
import type { components } from '@/lib/api/generated';
import {
  MESSAGE_PROCESSING_LABELS,
  projectManagerIntentWork,
  type MessageProcessingStatus,
} from '@/lib/manager-conversation-contract';

type Schemas = components['schemas'];
export type ConversationMessage = Schemas['ManagerConversationMessageDTO'];
export type IntentDraft = Schemas['IntentReviewItemDTO'];
export type IntentOutcome = Schemas['IntentOutcomeDTO'];

/** 서버 로더가 첫 렌더에 넘기는 대화 목록, 또는 화면이 구분할 실패 상태와 본문. */
export type ManagerConversationsLoad =
  | { ok: true; page: unknown }
  | { ok: false; status: number; payload: unknown };

/** `{ items: [...] }` 봉투 가드. 항목 모양은 서버 `response_model` 이 고정한다. */
export function hasItems<T>(value: unknown): value is { items: T[]; next_cursor?: string | null } {
  return typeof value === 'object' && value !== null
    && Array.isArray((value as { items?: unknown }).items);
}

/** 서버가 복원한 원 접수만 현재 초안 버전에 연결한다. 조회 실패나 구 버전은 이어받지 않는다. */
export function restoredIntentOutcomes(
  payload: unknown,
  drafts: IntentDraft[],
): Record<string, IntentOutcome> {
  const values = typeof payload === 'object' && payload !== null
    ? (payload as { accepted_outcomes?: unknown }).accepted_outcomes : undefined;
  if (!Array.isArray(values)) return {};
  const current = new Map(drafts.map((draft) => [draft.intent_id, draft.draft_version]));
  const restored: Record<string, IntentOutcome> = {};
  for (const value of values as IntentOutcome[]) {
    if (typeof value === 'object' && value !== null
      && value.status === 'accepted' && value.intent_state === 'accepted'
      && current.get(value.intent_id) === value.draft_version
      && typeof value.command_receipt_id === 'string' && value.command_receipt_id.length > 0
      && typeof value.snapshot_id === 'string' && value.snapshot_id.length > 0
      && (value.acceptance_decision_id === null
        || (typeof value.acceptance_decision_id === 'string' && value.acceptance_decision_id.trim().length > 0))
      && Array.isArray(value.case_ids) && value.case_ids.length === 1
      && typeof value.case_ids[0] === 'string' && value.case_ids[0].length > 0) {
      restored[value.intent_id] = value;
    }
  }
  return restored;
}

/**
 * PLAN68 D68-17: 메시지가 대기 중인데 서버가 처리 작업자의 최근 성공을 확인하지 못했다는 뜻이다.
 * 메시지 실패가 아니므로 메시지 행의 상태 문구는 바꾸지 않고 화면에 안내 1개만 더한다.
 */
export const PROCESSING_DELAYED_NOTICE =
  '메시지 처리가 늦어지고 있어요. 접수된 메시지는 그대로 남아 있고, 처리가 다시 시작되면 이어서 확인해요.';

/** 상류 페이지가 처리 지연을 알렸는지. 값이 없거나 true 가 아니면 알리지 않은 것으로 본다. */
export function pageReportsDelay(payload: unknown): boolean {
  return typeof payload === 'object' && payload !== null
    && (payload as { processing_delayed?: unknown }).processing_delayed === true;
}

export type ManagerSurfaceErrorKind =
  | 'disabled'
  | 'processing_closed'
  | 'not_configured'
  | 'unavailable'
  | 'session'
  | 'forbidden'
  | 'not_found'
  | 'conflict'
  | 'invalid'
  | 'connection'
  | 'unknown';

export type ManagerSurfaceError = { kind: ManagerSurfaceErrorKind; message: string };

const ERROR_MESSAGES: Record<ManagerSurfaceErrorKind, string> = {
  disabled: '매니저 대화는 아직 열리지 않은 기능이에요.',
  processing_closed: '매니저가 메시지를 처리할 준비가 되지 않아 메시지를 보내지 않았어요.',
  not_configured: '매니저 대화 저장소가 아직 연결되지 않았어요.',
  unavailable: '매니저 대화를 지금 불러올 수 없어요. 잠시 후 다시 시도해 주세요.',
  session: '로그인이 만료되었어요. 다시 로그인해 주세요.',
  forbidden: '이 매장이나 역할로는 볼 수 없는 대화예요.',
  not_found: '대화를 찾지 못했어요. 목록에서 다시 선택해 주세요.',
  conflict: '다른 변경이 먼저 반영됐어요. 최신 내용을 확인한 뒤 다시 시도해 주세요.',
  invalid: '보낸 내용을 확인한 뒤 다시 시도해 주세요.',
  connection: '운영 서버에 연결하지 못했어요. 잠시 후 다시 시도해 주세요.',
  unknown: '요청을 처리하지 못했어요.',
};

const NOT_CONFIGURED = new Set([
  'manager_conversations_not_configured',
  'manager_intents_not_configured',
  'identity_not_configured',
]);

function field(payload: unknown, name: string): unknown {
  return typeof payload === 'object' && payload !== null
    ? (payload as Record<string, unknown>)[name]
    : undefined;
}

function errorKind(status: number, payload: unknown): ManagerSurfaceErrorKind {
  const code = field(payload, 'code');
  const detail = field(payload, 'detail');
  if (code === 'manager_upstream_feature_disabled') return 'disabled';
  if (detail === 'manager_message_processing_not_configured') return 'processing_closed';
  if (typeof detail === 'string' && NOT_CONFIGURED.has(detail)) return 'not_configured';
  if (code === 'manager_upstream_not_configured') return 'not_configured';
  if (status === 503) return 'unavailable';
  if (status === 401) return 'session';
  if (status === 403) return 'forbidden';
  if (status === 404 || status === 410) return 'not_found';
  if (status === 409) return 'conflict';
  if (status === 400 || status === 422) return 'invalid';
  // 0 은 응답을 받지 못한 경우다(연결 실패·응답 유실).
  if (status === 0 || status === 502 || status === 504) return 'connection';
  return 'unknown';
}

export function managerSurfaceError(status: number, payload: unknown): ManagerSurfaceError {
  const kind = errorKind(status, payload);
  return { kind, message: ERROR_MESSAGES[kind] };
}

/** 기존 의도와 native 선언의 사람 말. API 종류와 라벨은 계약 센서가 대조한다. */
export const INTENT_KIND_LABELS: Record<IntentDraft['kind'], string> = {
  question: '질문',
  task: '이번 업무',
  check: '예정 확인',
  responsibility: '계속 살피기',
  change: '변경',
  stop: '중단',
};

/**
 * 업무 근거가 요구할 수 있는 결과 사실(`result:<키>`)의 사람 말 (PLAN68 U04).
 * 대조는 `test_manager_conversation_label_parity.py` 가 `manager_workload_catalog.MANAGER_RESULT_FACTS` 와 한다.
 */
export const COMPLETION_RESULT_LABELS: Record<string, string> = {
  margin_assessment: '상품별 마진 판단 결과',
  staffing_assessment: '근무 배치 판단 결과',
  grant_assessment: '지원사업 판단 결과',
  inventory_assessment: '재고·납기·입고 확인 결과',
};

const RESULT_FACT_PREFIX = 'result:';

const DESCRIBED_COMPLETION_KEYS = new Set([
  'required_facts',
  'human_attestation_required',
]);

/**
 * 검토 카드의 완료 기준 문장. 설명할 수 없는 조건이 하나라도 있으면 `null` 을 돌려준다.
 *
 * 🔒 아는 결과 사실만 문장으로 옮긴다. 승인, 외부 수신 확인처럼 이 문장이 다루지 않는 조건이
 *    계약에 있으면 일부만 보여 주지 않고 확인하지 못했다고 표시한다.
 */
export function completionCriterion(contract: Record<string, unknown>): string | null {
  const facts = contract.required_facts;
  if (!Array.isArray(facts) || facts.length === 0) return null;
  for (const [key, value] of Object.entries(contract)) {
    if (DESCRIBED_COMPLETION_KEYS.has(key)) continue;
    if (key.startsWith('required_') && Array.isArray(value) && value.length > 0) return null;
  }
  const labels: string[] = [];
  for (const fact of facts) {
    if (typeof fact !== 'string' || !fact.startsWith(RESULT_FACT_PREFIX)) return null;
    const key = fact.slice(RESULT_FACT_PREFIX.length);
    if (!Object.hasOwn(COMPLETION_RESULT_LABELS, key)) return null;
    labels.push(COMPLETION_RESULT_LABELS[key]);
  }
  const results = labels.join(', ');
  return contract.human_attestation_required === true
    ? `${results}를 받고, 점주님이 결과를 확인하면 완료돼요.`
    : `${results}를 받으면 완료돼요.`;
}

/**
 * 서버 접수 전의 로컬 메시지.
 *
 * 🔒 응답 유실 재확인은 ID, 멱등 키, **최초 `expectedVersion`** 을 그대로 보낸다. 상류는
 *    세 값을 요청 해시에 넣으므로, 그사이 대화 버전이 올랐다고 새 버전을 실으면 같은 키의
 *    다른 요청(409)이 되고 사용자는 이미 접수된 메시지를 한 번 더 보내게 된다.
 */
export type PendingMessage = {
  clientMessageId: string;
  idempotencyKey: string;
  text: string;
  expectedVersion: number;
  selectedStoreId?: string;
  interactionMode?: 'autonomous' | 'collaborative';
  interactionChoiceRequired?: boolean;
  targetCaseId?: string;
  selectedWorkflowId?: string;
  expectedWorkflowRevision?: number;
  state: 'sending' | 'unknown' | 'not_received';
};

export function newPendingMessage(text: string, expectedVersion: number, selectedStoreId?: string, interactionMode?: PendingMessage['interactionMode'], interactionChoiceRequired = false, targetCaseId?: string,
  workflow?: { selectedWorkflowId: string; expectedWorkflowRevision: number }): PendingMessage {
  const clientMessageId = crypto.randomUUID();
  return {
    clientMessageId,
    idempotencyKey: `manager-message-${clientMessageId}`,
    text,
    expectedVersion,
    ...(selectedStoreId ? { selectedStoreId } : {}),
    ...(interactionMode ? { interactionMode } : {}),
    ...(interactionChoiceRequired ? { interactionChoiceRequired: true } : {}),
    ...(targetCaseId ? { targetCaseId } : {}),
    ...(workflow && !targetCaseId ? workflow : {}),
    state: 'sending',
  };
}

/** 접수가 거절로 확정된 실패. 나머지 실패는 서버가 접수했을 수 있다. */
const REFUSED: ReadonlySet<ManagerSurfaceErrorKind> = new Set([
  'disabled',
  'processing_closed',
  'not_configured',
  'session',
  'forbidden',
  'not_found',
  'conflict',
  'invalid',
]);

export function sendFailureState(error: ManagerSurfaceError): 'unknown' | 'not_received' {
  return REFUSED.has(error.kind) ? 'not_received' : 'unknown';
}

/** 서버 접수 전 상태는 백엔드 어휘가 아니라 이 화면의 상태라 함수로 둔다. */
function pendingLabel(state: PendingMessage['state']): string {
  if (state === 'sending') return '보내는 중이에요.';
  if (state === 'unknown') return '접수 여부를 아직 확인하지 못했어요.';
  return '아직 접수되지 않았어요.';
}

export type TimelineRow = {
  key: string;
  role: 'user' | 'assistant';
  text: string;
  /** 서버가 받은 시각. 접수 전 메시지는 `null`. */
  at: string | null;
  status: MessageProcessingStatus | PendingMessage['state'] | null;
  label: string | null;
  /** 검토할 초안을 읽을 사용자 메시지. 답변 행에만 붙는다. */
  reviewMessageId: string | null;
  pending: PendingMessage | null;
  targetCaseId?: string;
  selectedWorkflowId?: string;
};

function processingLabel(message: ConversationMessage): Pick<TimelineRow, 'status' | 'label'> {
  const status = message.role === 'user' ? message.processing?.status : undefined;
  if (message.role === 'user' && message.agent_running === true) {
    return { status: status ?? null, label: '매니저가 계속 확인하고 있어요.' };
  }
  return status ? { status, label: MESSAGE_PROCESSING_LABELS[status] } : { status: null, label: null };
}

const REVIEW_UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

/** Additional native declarations stay private review data; missing legacy fields remain valid. */
export function intentReviewDrafts(payload: unknown): IntentDraft[] | null {
  if (!hasItems<IntentDraft>(payload) || payload.items.length > 20) return null;
  const seen = new Set<string>();
  const goals = new Map<string, IntentDraft>();
  for (const item of payload.items) {
    if (!item || typeof item !== 'object' || typeof item.intent_id !== 'string'
      || seen.has(item.intent_id)) return null;
    seen.add(item.intent_id);
    const title = item.goal_title;
    if (title !== undefined && title !== null && (typeof title !== 'string'
      || !title.trim() || title.length > 240)) return null;
    const conditions = item.declared_completion_conditions;
    if (conditions !== undefined && conditions !== null && (!Array.isArray(conditions)
      || conditions.length > 20 || conditions.some((value) => typeof value !== 'string'
        || !value.trim() || value.length > 1000))) return null;
    const goal = item.goal_id;
    if (goal !== undefined && goal !== null) {
      if (typeof goal !== 'string' || !REVIEW_UUID.test(goal) || !title) return null;
      const first = goals.get(goal);
      if (first && (first.goal_title !== title || first.store_id !== item.store_id
        || first.conversation_id !== item.conversation_id
        || first.source_message_id !== item.source_message_id
        || first.producer_run_id !== item.producer_run_id)) return null;
      goals.set(goal, item);
    } else if (title !== undefined && title !== null) return null;
  }
  return payload.items;
}

export type IntentReviewGroup = { goalId: string | null; title: string | null; items: IntentDraft[] };

export function intentReviewGroups(drafts: readonly IntentDraft[]): IntentReviewGroup[] {
  const groups: IntentReviewGroup[] = [];
  const goals = new Map<string, IntentReviewGroup>();
  for (const item of drafts) {
    const goal = item.goal_id;
    const prior = goal ? goals.get(goal) : undefined;
    if (prior) prior.items.push(item);
    else {
      const group = { goalId: goal ?? null, title: item.goal_title ?? null, items: [item] };
      groups.push(group);
      if (goal) goals.set(goal, group);
    }
  }
  return groups;
}

/** Exact hashes and targets are enough for confirm; private labels are never sent back as authority. */
export function intentConfirmationItems(drafts: readonly IntentDraft[]) {
  return [...drafts].sort((a, b) => a.intent_id.localeCompare(b.intent_id)).map((item) => ({
    intent_id: item.intent_id,
    draft_version: item.draft_version,
    expected_version: item.draft_version,
    preview_hash: item.preview_hash,
    resolved_target_refs: [...item.target_refs],
  }));
}

/** Receipt completion records the answer; the bound agent may still be producing a draft. */
export function messageIsWorking(message: ConversationMessage): boolean {
  return message.role === 'user' && (message.agent_running === true
    || message.processing?.status === 'pending' || message.processing?.status === 'processing');
}

/** 커서 페이지를 이어 붙인다. 페이지 경계에서 겹친 메시지는 ID 로 한 번만 남긴다. */
export function mergeMessagePages(
  pages: readonly (readonly ConversationMessage[])[],
): ConversationMessage[] {
  const byId = new Map<string, ConversationMessage>();
  for (const page of pages) for (const message of page) byId.set(message.message_id, message);
  return [...byId.values()].sort((a, b) => a.sequence - b.sequence);
}

export function conversationTimeline(
  messages: readonly ConversationMessage[],
  pending: readonly PendingMessage[],
): TimelineRow[] {
  const ordered = [...messages].sort((a, b) => a.sequence - b.sequence);
  const sourceOf = new Map<string, string>();
  const targetOf = new Map(ordered.filter((message) => message.role === 'user'
    && typeof message.target_case_id === 'string' && REVIEW_UUID.test(message.target_case_id))
    .map((message) => [message.message_id, message.target_case_id!]));
  const workflowMessages = new Map(ordered.filter((message) => message.role === 'user'
    && message.selected_workflow_id && REVIEW_UUID.test(message.selected_workflow_id))
    .map((message) => [message.message_id, message.selected_workflow_id!]));
  const visible = new Set(ordered.map((message) => message.message_id));
  for (const message of ordered) {
    const result = message.processing?.result_message_id;
    if (message.role === 'user' && result) sourceOf.set(result, message.message_id);
  }
  const rows: TimelineRow[] = ordered.map((message) => {
    const targetCaseId = targetOf.get(message.role === 'user' ? message.message_id : sourceOf.get(message.message_id) ?? '');
    const selectedWorkflowId = workflowMessages.get(message.role === 'user' ? message.message_id : sourceOf.get(message.message_id) ?? '');
    return {
      key: message.message_id,
      role: message.role,
      text: message.role === 'user' && message.workflow_run_id && REVIEW_UUID.test(message.workflow_run_id)
        ? '등록된 업무 흐름을 실행합니다.' : message.text,
      at: message.created_at,
      ...processingLabel(message),
      reviewMessageId:
        targetCaseId || selectedWorkflowId ? null : message.role === 'assistant' ? (sourceOf.get(message.message_id) ?? null)
          : (message.processing?.status === 'failed' || message.processing?.status === 'completed')
            && (!message.processing.result_message_id || !visible.has(message.processing.result_message_id)) ? message.message_id : null,
      pending: null,
      ...(targetCaseId ? { targetCaseId } : {}),
      ...(selectedWorkflowId ? { selectedWorkflowId } : {}),
    };
  });
  for (const item of pending) {
    rows.push({
      key: item.clientMessageId,
      role: 'user',
      text: item.text,
      at: null,
      status: item.state,
      label: pendingLabel(item.state),
      reviewMessageId: null,
      pending: item,
      ...(item.targetCaseId ? { targetCaseId: item.targetCaseId } : {}),
      ...(item.selectedWorkflowId ? { selectedWorkflowId: item.selectedWorkflowId } : {}),
    });
  }
  return rows;
}

/**
 * U04 '접수하지 않음' 을 고른 항목의 고정 문구. 업무가 생기지 않았다는 뜻이다.
 * 기각 표시는 검토 항목의 `review_state` 와 이 화면의 기각 응답으로만 한다. 확정 응답은 기각된
 * 초안을 충돌(409)로 거부하므로 확정 결과 사유로는 분기하지 않는다.
 */
export const DISMISSED_LABEL = '접수하지 않기로 했어요.';

/** 확정 결과 문구. 서버가 Case 나 책임 ID 를 돌려준 경우에만 접수로 말한다. */
export function intentCardLabel(outcome: IntentOutcome): string {
  if (outcome.status === 'needs_review') return '내용이 바뀌어 다시 확인이 필요해요.';
  if (outcome.status === 'unsupported') return '이 요청은 아직 맡길 수 없어요.';
  return projectManagerIntentWork(outcome).label;
}

/** 확정 버튼 문구. 종류마다 맡기는 일이 다르다. */
export function confirmLabel(kind: IntentDraft['kind']): string {
  if (kind === 'responsibility') return '계속 살피도록 맡기기';
  if (kind === 'change') return '이 변경 맡기기';
  if (kind === 'stop') return '중단 맡기기';
  return '이 업무 맡기기';
}
