import type { KeyedMutation } from './manager-conversation-bff';
import { interactionId } from './manager-interaction';
import { questionReplyMutation } from './manager-questions';

export const FEEDBACK_DETAILS = new Set(['feedback_not_configured', 'feedback_changed', 'invalid_feedback', 'feedback_unavailable', 'conversation_not_found']);
export type TaskFeedback = { note_id: string; case_id: string; store_id: string; artifact_ref: string;
  interaction_version: number; body: string; created_at: string; expires_at: string;
  artifact_body: string; artifact_created_at: string };
function record(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}
function artifact(value: unknown): value is string {
  return typeof value === 'string' && value.startsWith('manager-agent-case-result:')
    && interactionId(value.slice('manager-agent-case-result:'.length));
}
export function feedbackReplyMutation(raw: unknown): KeyedMutation<{ store_id: string; body: string;
  artifact_ref: string; expected_interaction_version: number; conversation_id?: string }> | null {
  const keys = ['artifact_ref', 'body', 'expected_interaction_version', 'idempotency_key', 'store_id'];
  if (!record(raw) || !keys.every((key) => Object.hasOwn(raw, key))
    || Object.keys(raw).some((key) => ![...keys, 'conversation_id'].includes(key))
    || !artifact(raw.artifact_ref) || typeof raw.expected_interaction_version !== 'number'
    || !Number.isInteger(raw.expected_interaction_version) || raw.expected_interaction_version < 1
    || raw.expected_interaction_version > 2147483647) return null;
  const base = questionReplyMutation({ store_id: raw.store_id, body: raw.body, idempotency_key: raw.idempotency_key,
    ...(raw.conversation_id === undefined ? {} : { conversation_id: raw.conversation_id }) });
  return base ? { body: { ...base.body, artifact_ref: raw.artifact_ref,
    expected_interaction_version: raw.expected_interaction_version }, idempotencyKey: base.idempotencyKey } : null;
}
export function parseTaskFeedback(raw: unknown, storeId: string, caseId?: string): TaskFeedback[] | null {
  if (!record(raw) || !Array.isArray(raw.items) || raw.items.length > 100 || !interactionId(storeId)) return null;
  const seen = new Set<string>();
  for (const item of raw.items) {
    if (!record(item) || !interactionId(item.note_id) || seen.has(item.note_id) || !interactionId(item.case_id)
      || item.store_id !== storeId || (caseId && item.case_id !== caseId) || !artifact(item.artifact_ref)
      || typeof item.interaction_version !== 'number' || !Number.isInteger(item.interaction_version)
      || item.interaction_version < 1 || typeof item.body !== 'string' || !item.body.trim()
      || new TextEncoder().encode(item.body).length > 8000 || typeof item.created_at !== 'string'
      || typeof item.artifact_body !== 'string' || !item.artifact_body.trim()
      || new TextEncoder().encode(item.artifact_body).length > 8000 || typeof item.artifact_created_at !== 'string'
      || !Number.isFinite(Date.parse(item.artifact_created_at))
      || !Number.isFinite(Date.parse(item.created_at)) || typeof item.expires_at !== 'string'
      || !Number.isFinite(Date.parse(item.expires_at)) || Date.parse(item.expires_at) <= Date.now()) return null;
    seen.add(item.note_id);
  }
  return raw.items as TaskFeedback[];
}
