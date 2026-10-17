import type { components } from '@/lib/api/generated';
import type { KeyedMutation } from '@/lib/manager-conversation-bff';

type QuestionDTO = components['schemas']['ManagerAgentQuestionDTO'];
export type ManagerQuestion = QuestionDTO & { href: string };
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const QUESTION_KEYS = ['note_id', 'case_id', 'store_id', 'kind', 'result_ref', 'body', 'created_at', 'conflicting_instructions'];
export const QUESTIONS_DETAILS = new Set(['questions_not_configured', 'questions_unavailable', 'invalid_questions_query']);
export const REPLY_DETAILS = new Set([...QUESTIONS_DETAILS, 'question_changed', 'invalid_questions']);
export function questionNoteId(value: unknown): value is string { return uuid(value); }
export function questionReplyMutation(raw: unknown): KeyedMutation<{ store_id: string; body: string }> | null {
  if (!exact(raw, ['store_id', 'body', 'idempotency_key']) || !uuid(raw.store_id)
    || typeof raw.body !== 'string' || !raw.body.trim() || new TextEncoder().encode(raw.body.trim()).length > 2000
    || typeof raw.idempotency_key !== 'string' || !/^[\x21-\x7e]{8,200}$/.test(raw.idempotency_key)) return null;
  return { body: { store_id: raw.store_id.toLowerCase(), body: raw.body.trim() }, idempotencyKey: raw.idempotency_key };
}
export function parseQuestionReply(raw: unknown, question: ManagerQuestion): components['schemas']['ManagerQuestionReplyDTO'] | null {
  if (!exact(raw, ['note_id', 'case_id', 'store_id', 'response_ref', 'case_version', 'next_check_at'])
    || raw.note_id !== question.note_id || raw.case_id !== question.case_id || raw.store_id !== question.store_id
    || typeof raw.response_ref !== 'string' || !uuid(raw.response_ref.replace(/^manager-owner-reply:/, ''))
    || !raw.response_ref.startsWith('manager-owner-reply:')
    || typeof raw.case_version !== 'number' || !Number.isSafeInteger(raw.case_version) || raw.case_version < 2
    || typeof raw.next_check_at !== 'string' || !/(?:Z|[+-]\d{2}:\d{2})$/.test(raw.next_check_at)
    || !Number.isFinite(Date.parse(raw.next_check_at))) return null;
  return raw as components['schemas']['ManagerQuestionReplyDTO'];
}

function exact(value: unknown, keys: readonly string[]): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    && Object.keys(value).sort().join(',') === [...keys].sort().join(',');
}
function uuid(value: unknown): value is string { return typeof value === 'string' && UUID.test(value); }
export function questionsQuery(params: URLSearchParams): { store_id: string } | null {
  const stores = params.getAll('store_id');
  return [...params.keys()].every((key) => key === 'store_id') && stores.length === 1 && uuid(stores[0])
    ? { store_id: stores[0].toLowerCase() } : null;
}
export function parseManagerQuestions(raw: unknown, storeId: string): ManagerQuestion[] | null {
  if (!uuid(storeId) || !exact(raw, ['items']) || !Array.isArray(raw.items) || raw.items.length > 100) return null;
  const ids = new Set<string>();
  const result: ManagerQuestion[] = [];
  for (const item of raw.items) {
    if (!exact(item, QUESTION_KEYS) || !uuid(item.note_id) || ids.has(item.note_id)
      || !uuid(item.case_id) || item.store_id !== storeId || item.kind !== 'question'
      || item.result_ref !== `manager-agent-case-question:${item.note_id}`
      || typeof item.conflicting_instructions !== 'boolean'
      || typeof item.body !== 'string' || !item.body.trim() || new TextEncoder().encode(item.body).length > 8000
      || typeof item.created_at !== 'string' || !/(?:Z|[+-]\d{2}:\d{2})$/.test(item.created_at)
      || !Number.isFinite(Date.parse(item.created_at))) return null;
    ids.add(item.note_id);
    result.push({ note_id: item.note_id, case_id: item.case_id, store_id: storeId, kind: 'question',
      result_ref: item.result_ref, body: item.body, created_at: item.created_at,
      conflicting_instructions: item.conflicting_instructions,
      href: `/cases/${encodeURIComponent(item.case_id)}?from=work` });
  }
  return result;
}
