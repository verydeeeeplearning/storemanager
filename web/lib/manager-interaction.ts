import type { KeyedMutation } from './manager-conversation-bff';

export type InteractionMode = 'autonomous' | 'collaborative';
export const INTERACTION_LABEL: Record<InteractionMode, string> = {
  autonomous: '알아서 진행', collaborative: '대화하며 진행',
};
export const INTERACTION_DETAILS = new Set(['interaction_not_configured', 'interaction_changed',
  'invalid_interaction', 'interaction_unavailable']);
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
export function interactionId(value: unknown): value is string {
  return typeof value === 'string' && UUID.test(value);
}
function record(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}
export function interactionMode(value: unknown): value is InteractionMode {
  return value === 'autonomous' || value === 'collaborative';
}
type Mutation = { store_id: string; mode: InteractionMode; expected_version: number };
export function interactionMutation(raw: unknown): KeyedMutation<Mutation> | null {
  if (!record(raw) || Object.keys(raw).sort().join(',') !== 'expected_version,idempotency_key,mode,store_id'
    || !interactionId(raw.store_id) || !interactionMode(raw.mode)
    || typeof raw.expected_version !== 'number' || !Number.isInteger(raw.expected_version)
    || raw.expected_version < 0 || raw.expected_version > 2147483647
    || typeof raw.idempotency_key !== 'string' || !/^[\x21-\x7e]{8,200}$/.test(raw.idempotency_key)) return null;
  return { body: { store_id: raw.store_id.toLowerCase(), mode: raw.mode, expected_version: raw.expected_version },
    idempotencyKey: raw.idempotency_key };
}
export type TaskInteraction = { case_id: string; store_id: string; mode: InteractionMode;
  source: 'task' | 'default' | 'inherited'; version: number; expires_at: string; feedback_artifact_ref: string | null;
  inherited_from_case_id?: string | null; inherited_from_version?: number | null };
export type InteractionDefault = Pick<TaskInteraction, 'store_id' | 'mode' | 'version' | 'expires_at'>;
export function readInteractionDefault(raw: unknown, storeId: string): InteractionDefault | null | undefined {
  if (!record(raw)) return undefined;
  if (raw.interaction === null) return null;
  const item = raw.interaction;
  if (!record(item) || item.store_id !== storeId || !interactionMode(item.mode)
    || typeof item.version !== 'number' || !Number.isInteger(item.version) || item.version < 1
    || typeof item.expires_at !== 'string' || !Number.isFinite(Date.parse(item.expires_at))
    || Date.parse(item.expires_at) <= Date.now()) return undefined;
  return item as InteractionDefault;
}
export function readInteraction(raw: unknown, caseId: string, storeId: string): TaskInteraction | null | undefined {
  if (!record(raw)) return undefined;
  if (raw.interaction === null) return null;
  const item = raw.interaction;
  if (!record(item) || item.case_id !== caseId || item.store_id !== storeId || !interactionMode(item.mode)
    || typeof item.source !== 'string' || !['task', 'default', 'inherited'].includes(item.source) || !Number.isInteger(item.version)
    || typeof item.version !== 'number' || item.version < 1 || typeof item.expires_at !== 'string'
    || !Number.isFinite(Date.parse(item.expires_at)) || Date.parse(item.expires_at) <= Date.now()
    || (item.feedback_artifact_ref !== null && typeof item.feedback_artifact_ref !== 'string')) return undefined;
  if (item.source === 'inherited') {
    if (!interactionId(item.inherited_from_case_id) || item.inherited_from_case_id === caseId
      || typeof item.inherited_from_version !== 'number' || !Number.isInteger(item.inherited_from_version)
      || item.inherited_from_version < 1) return undefined;
  } else if (item.inherited_from_case_id != null || item.inherited_from_version != null) return undefined;
  return item as TaskInteraction;
}
