/**
 * PLAN68 U03/U04 BFF 입력 검사. 브라우저 본문은 여기서 엄격히 다시 만든다.
 *
 * 🔒 멱등 키는 본문 필드(`idempotency_key`)로 받아 상류의 `Idempotency-Key` 헤더로 옮긴다.
 *    본문을 통째로 넘기지 않으므로 브라우저가 끼운 역할·tenant 주장은 상류에 닿지 않는다.
 */

// 상류(pydantic `UUID`)는 버전과 변종을 가리지 않으므로 여기서도 모양만 본다.
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const KEY = /^[\x21-\x7e]{8,200}$/;
const HASH = /^[0-9a-f]{64}$/;
const MAX_MESSAGE_BYTES = 2000;
const MAX_CURSOR_LENGTH = 2048;
/** 도메인의 참조 상한(`manager_responsibility.py`)과 같다. */
const MAX_REF_LENGTH = 512;
/** 대화·초안 버전은 PostgreSQL integer 다. */
const MAX_VERSION = 2_147_483_647;
/**
 * 파이썬 `str.strip()` 이 지우는 공백. JS `trim()` 과 달리 U+FEFF 는 지우지 않고
 * U+001C~U+001F, U+0085 는 지운다. 상류와 같은 판정을 해야 422 대신 400 으로 먼저 막는다.
 */
const PY_WHITESPACE = /[\t\n\v\f\r \x1c-\x1f\x85\xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]/g;

/**
 * 화면이 상태를 구분해야 하는 상류 `detail` 고정 어휘(`manager_conversations.py`).
 * 403 `forbidden` 처럼 상태 번호만으로 구분되는 코드는 두지 않는다.
 */
export const CONVERSATION_DETAILS: ReadonlySet<string> = new Set([
  'identity_not_configured',
  'manager_conversations_not_configured',
  'manager_message_processing_not_configured',
  'manager_conversation_unavailable',
  'conversation_not_found',
  'manager_conversation_conflict',
  'invalid_conversation_request',
]);

/** 같은 규칙의 intent 어휘(`manager_intents.py`). */
export const INTENT_DETAILS: ReadonlySet<string> = new Set([
  'identity_not_configured',
  'manager_intent_role_forbidden',
  'manager_intents_not_configured',
  'manager_intent_unavailable',
  'intent_not_found',
  'manager_intent_conflict',
  'invalid_intent_request',
]);

type JsonRecord = Record<string, unknown>;

export type KeyedMutation<T> = { body: T; idempotencyKey: string };

function exact(value: unknown, keys: readonly string[]): value is JsonRecord {
  if (typeof value !== 'object' || value === null || Array.isArray(value)) return false;
  return Object.keys(value).sort().join(',') === [...keys].sort().join(',');
}

function uuid(value: unknown): value is string {
  return typeof value === 'string' && UUID.test(value);
}

function positive(value: unknown): value is number {
  return Number.isInteger(value) && Number(value) >= 1 && Number(value) <= MAX_VERSION;
}

function pyBlank(value: string): boolean {
  return value.replace(PY_WHITESPACE, '') === '';
}

function key(value: unknown): value is string {
  return typeof value === 'string' && KEY.test(value);
}

export function conversationCreateMutation(
  raw: unknown,
): KeyedMutation<{ store_ids: string[] }> | null {
  if (!exact(raw, ['store_ids', 'idempotency_key']) || !key(raw.idempotency_key)) return null;
  const stores = raw.store_ids;
  if (!Array.isArray(stores) || stores.length < 1 || stores.length > 100) return null;
  if (!stores.every(uuid)) return null;
  const storeIds = stores.map((store) => store.toLowerCase());
  if (new Set(storeIds).size !== storeIds.length) return null;
  return { body: { store_ids: storeIds }, idempotencyKey: raw.idempotency_key };
}

export function conversationMessageMutation(raw: unknown): KeyedMutation<{
  client_message_id: string;
  message: string;
  expected_version: number;
  selected_store_id?: string;
  interaction_mode?: 'autonomous' | 'collaborative';
  interaction_choice_required?: boolean;
  target_case_id?: string;
  selected_workflow_id?: string;
  expected_workflow_revision?: number;
}> | null {
  const marker = typeof raw === 'object' && raw !== null && 'interaction_choice_required' in raw;
  if (marker && typeof raw.interaction_choice_required !== 'boolean') return null;
  const target = typeof raw === 'object' && raw !== null && 'target_case_id' in raw;
  const workflow = typeof raw === 'object' && raw !== null && ('selected_workflow_id' in raw || 'expected_workflow_revision' in raw);
  const optional = [...(marker ? ['interaction_choice_required'] : []), ...(target ? ['target_case_id'] : []),
    ...(workflow ? ['selected_workflow_id', 'expected_workflow_revision'] : [])];
  if (
    !(exact(raw, ['client_message_id', 'message', 'expected_version', 'idempotency_key', ...optional])
      || exact(raw, ['client_message_id', 'message', 'expected_version', 'idempotency_key', 'selected_store_id', ...optional])
      || exact(raw, ['client_message_id', 'message', 'expected_version', 'idempotency_key', 'interaction_mode', ...optional])
      || exact(raw, ['client_message_id', 'message', 'expected_version', 'idempotency_key', 'selected_store_id', 'interaction_mode', ...optional]))
    || !uuid(raw.client_message_id)
    || !positive(raw.expected_version)
    || !key(raw.idempotency_key)
    || typeof raw.message !== 'string'
    || pyBlank(raw.message)
    || new TextEncoder().encode(raw.message).length > MAX_MESSAGE_BYTES
    || (raw.selected_store_id !== undefined && raw.selected_store_id !== null && !uuid(raw.selected_store_id))
    || (raw.interaction_mode !== undefined && raw.interaction_mode !== 'autonomous' && raw.interaction_mode !== 'collaborative')
    || (raw.target_case_id != null && !uuid(raw.target_case_id))
    || (raw.target_case_id != null && (raw.interaction_mode !== undefined || raw.interaction_choice_required === true))
    || (workflow && (!uuid(raw.selected_workflow_id) || !positive(raw.expected_workflow_revision)
      || !uuid(raw.selected_store_id) || raw.target_case_id != null || raw.interaction_mode !== undefined || raw.interaction_choice_required === true))
  ) {
    return null;
  }
  return {
    body: {
      client_message_id: raw.client_message_id,
      message: raw.message,
      expected_version: raw.expected_version,
      ...(typeof raw.selected_store_id === 'string' ? { selected_store_id: raw.selected_store_id.toLowerCase() } : {}),
      ...(raw.interaction_mode ? { interaction_mode: raw.interaction_mode as 'autonomous' | 'collaborative' } : {}),
      ...(marker ? { interaction_choice_required: raw.interaction_choice_required as boolean } : {}),
      ...(typeof raw.target_case_id === 'string' ? { target_case_id: raw.target_case_id.toLowerCase() } : {}),
      ...(workflow ? { selected_workflow_id: String(raw.selected_workflow_id).toLowerCase(), expected_workflow_revision: raw.expected_workflow_revision as number } : {}),
    },
    idempotencyKey: raw.idempotency_key,
  };
}

type IntentReviewItem = {
  intent_id: string;
  draft_version: number;
  expected_version: number;
  preview_hash: string;
  resolved_target_refs: string[];
  interaction_mode?: 'autonomous' | 'collaborative';
};

function reviewItem(raw: unknown): IntentReviewItem | null {
  const withMode = typeof raw === 'object' && raw !== null && 'interaction_mode' in raw;
  if (
    !exact(raw, [
      'intent_id',
      'draft_version',
      'expected_version',
      'preview_hash',
      'resolved_target_refs',
      ...(withMode ? ['interaction_mode'] : []),
    ])
    || !uuid(raw.intent_id)
    || !positive(raw.draft_version)
    || !positive(raw.expected_version)
    || typeof raw.preview_hash !== 'string'
    || !HASH.test(raw.preview_hash)
    || !Array.isArray(raw.resolved_target_refs)
    || raw.resolved_target_refs.length > 100
    || !raw.resolved_target_refs.every((ref) => typeof ref === 'string' && ref.length <= MAX_REF_LENGTH)
    || (withMode && raw.interaction_mode !== 'autonomous' && raw.interaction_mode !== 'collaborative')
  ) {
    return null;
  }
  return {
    intent_id: raw.intent_id,
    draft_version: raw.draft_version,
    expected_version: raw.expected_version,
    preview_hash: raw.preview_hash,
    resolved_target_refs: raw.resolved_target_refs,
    ...(withMode ? { interaction_mode: raw.interaction_mode as 'autonomous' | 'collaborative' } : {}),
  };
}

export function intentConfirmMutation(
  raw: unknown,
): KeyedMutation<{ items: IntentReviewItem[] }> | null {
  if (!exact(raw, ['items', 'idempotency_key']) || !key(raw.idempotency_key)) return null;
  if (!Array.isArray(raw.items) || raw.items.length < 1 || raw.items.length > 20) return null;
  const items = raw.items.map(reviewItem);
  if (!items.every((item): item is IntentReviewItem => item !== null)) return null;
  if (new Set(items.map((item) => item.intent_id.toLowerCase())).size !== items.length) return null;
  return { body: { items }, idempotencyKey: raw.idempotency_key };
}

type IntentDismissBody = {
  intent_id: string;
  draft_version: number;
  expected_version: number;
  preview_hash: string;
};

/**
 * U04 '접수하지 않음'. 확정과 달리 대상을 고르지 않으므로 `resolved_target_refs` 를 받지 않는다.
 * 정확히 한 초안의 현재 검토(버전·hash)만 상류로 보낸다.
 */
export function intentDismissMutation(raw: unknown): KeyedMutation<IntentDismissBody> | null {
  if (
    !exact(raw, ['intent_id', 'draft_version', 'expected_version', 'preview_hash', 'idempotency_key'])
    || !key(raw.idempotency_key)
    || !uuid(raw.intent_id)
    || !positive(raw.draft_version)
    || !positive(raw.expected_version)
    || typeof raw.preview_hash !== 'string'
    || !HASH.test(raw.preview_hash)
  ) {
    return null;
  }
  return {
    body: {
      intent_id: raw.intent_id,
      draft_version: raw.draft_version,
      expected_version: raw.expected_version,
      preview_hash: raw.preview_hash,
    },
    idempotencyKey: raw.idempotency_key,
  };
}

/** 대화·메시지 목록 쿼리. `cursor`, `limit` 외의 값은 버린다. */
export function conversationListQuery(params: URLSearchParams): Record<string, string> | null {
  const query: Record<string, string> = {};
  const cursors = params.getAll('cursor');
  const limits = params.getAll('limit');
  if (cursors.length > 1 || limits.length > 1) return null;
  if (cursors.length === 1) {
    if (!cursors[0] || cursors[0].length > MAX_CURSOR_LENGTH) return null;
    query.cursor = cursors[0];
  }
  if (limits.length === 1) {
    const limit = Number(limits[0]);
    if (!/^\d{1,3}$/.test(limits[0]) || limit < 1 || limit > 100) return null;
    query.limit = limits[0];
  }
  return query;
}

export function intentDraftQuery(params: URLSearchParams): { message_id: string } | null {
  const values = params.getAll('message_id');
  return values.length === 1 && uuid(values[0]) ? { message_id: values[0].toLowerCase() } : null;
}

export function conversationMessagesQuery(params: URLSearchParams): Record<string, string> | null {
  const query = conversationListQuery(params);
  if (!query) return null;
  let windows = 0;
  for (const key of ['latest', 'before_sequence', 'anchor_message_id']) {
    const values = params.getAll(key);
    if (values.length > 1) return null;
    if (!values.length) continue;
    const value = values[0];
    if (key === 'latest' ? !['1', 'true'].includes(value)
      : key === 'before_sequence' ? !/^\d{1,10}$/.test(value) || Number(value) < 1 || Number(value) > MAX_VERSION
        : !uuid(value)) return null;
    query[key] = key === 'latest' ? 'true' : value;
    windows += 1;
  }
  return windows > 1 || windows && query.cursor ? null : query;
}

export function managerResourceId(value: string): string | null {
  return uuid(value) ? value.toLowerCase() : null;
}
