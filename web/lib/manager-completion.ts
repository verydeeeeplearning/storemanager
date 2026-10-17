import type { components } from '@/lib/api/generated';
import type { KeyedMutation } from '@/lib/manager-conversation-bff';

export type CompletionReview = components['schemas']['ManagerCompletionReviewDTO'];
export type CompletionConfirmation = components['schemas']['ManagerCompletionConfirmationDTO'];
type ConfirmationBody = components['schemas']['ManagerCompletionConfirmationBody'];
export type PendingCompletionConfirmation = ConfirmationBody & { idempotency_key: string };
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const HASH = /^[0-9a-f]{64}$/;
const KEY = /^[\x21-\x7e]{8,200}$/;
export const COMPLETION_DETAILS = new Set(['completion_confirmation_not_configured',
  'completion_confirmation_unavailable', 'completion_confirmation_conflict', 'invalid_completion_confirmation']);

function exact(value: unknown, keys: readonly string[]): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    && Object.keys(value).sort().join(',') === [...keys].sort().join(',');
}
function uuid(value: unknown): value is string { return typeof value === 'string' && UUID.test(value); }
function version(value: unknown): value is number {
  return typeof value === 'number' && Number.isInteger(value) && value >= 1 && value <= 2_147_483_647;
}
function time(value: unknown): value is string {
  return typeof value === 'string' && /(?:Z|[+-]\d{2}:\d{2})$/.test(value)
    && Number.isFinite(Date.parse(value));
}

export function completionReviewQuery(params: URLSearchParams): { store_id: string } | null {
  const stores = params.getAll('store_id');
  return [...params.keys()].every((key) => key === 'store_id') && stores.length === 1 && uuid(stores[0])
    ? { store_id: stores[0].toLowerCase() } : null;
}

export function completionConfirmMutation(raw: unknown): KeyedMutation<ConfirmationBody> | null {
  if (!exact(raw, ['store_id', 'accepted_snapshot_id', 'contract_hash', 'expected_case_version',
    'confirmed', 'idempotency_key']) || !uuid(raw.store_id) || !uuid(raw.accepted_snapshot_id)
    || typeof raw.contract_hash !== 'string' || !HASH.test(raw.contract_hash)
    || !version(raw.expected_case_version) || typeof raw.confirmed !== 'boolean'
    || typeof raw.idempotency_key !== 'string' || !KEY.test(raw.idempotency_key)) return null;
  return { body: { store_id: raw.store_id.toLowerCase(), accepted_snapshot_id: raw.accepted_snapshot_id.toLowerCase(),
    contract_hash: raw.contract_hash, expected_case_version: raw.expected_case_version, confirmed: raw.confirmed },
  idempotencyKey: raw.idempotency_key };
}

export function parseCompletionConfirmation(raw: unknown): CompletionConfirmation | null {
  if (!exact(raw, ['attestation_id', 'confirmed', 'recorded_at']) || !uuid(raw.attestation_id)
    || typeof raw.confirmed !== 'boolean' || !time(raw.recorded_at)) return null;
  return { attestation_id: raw.attestation_id, confirmed: raw.confirmed, recorded_at: raw.recorded_at };
}

export function parseCompletionReview(raw: unknown, caseId: string, storeId: string): CompletionReview | null {
  if (!exact(raw, ['case_id', 'store_id', 'accepted_snapshot_id', 'contract_hash', 'case_version',
    'completion_conditions', 'human_confirmation_required', 'latest_confirmation'])
    || raw.case_id !== caseId || raw.store_id !== storeId || !uuid(raw.case_id) || !uuid(raw.store_id)
    || !uuid(raw.accepted_snapshot_id) || typeof raw.contract_hash !== 'string' || !HASH.test(raw.contract_hash)
    || !version(raw.case_version) || typeof raw.human_confirmation_required !== 'boolean'
    || !Array.isArray(raw.completion_conditions) || raw.completion_conditions.length > 20
    || !raw.completion_conditions.every((item) => typeof item === 'string' && item.trim() && item.length <= 1000)) return null;
  const latest = raw.latest_confirmation === null ? null : parseCompletionConfirmation(raw.latest_confirmation);
  if (raw.latest_confirmation !== null && latest === null) return null;
  return { case_id: raw.case_id, store_id: raw.store_id, accepted_snapshot_id: raw.accepted_snapshot_id,
    contract_hash: raw.contract_hash, case_version: raw.case_version,
    completion_conditions: raw.completion_conditions, human_confirmation_required: raw.human_confirmation_required,
    latest_confirmation: latest };
}
