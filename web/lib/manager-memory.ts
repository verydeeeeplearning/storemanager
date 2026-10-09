/** PLAN_70 A1: strict wire values and store-bound memory commands. */

import type { components } from '@/lib/api/generated';

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const KEY = /^[\x21-\x7e]{8,200}$/;
const HASH = /^[0-9a-f]{64}$/;
const TIMESTAMP = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$/;
export const MAX_MEMORY_BYTES = 4000;

export type MemoryItem = components['schemas']['ManagerMemoryDTO'];
export type MemoryCategory = MemoryItem['category'];

export const MEMORY_CATEGORY_LABELS: Record<MemoryCategory, string> = {
  store_fact: '매장 정보',
  owner_preference: '사장님 선호',
  behavior_rule: '행동 규칙',
};

export const MEMORY_DETAILS: ReadonlySet<string> = new Set([
  'identity_not_configured', 'memory_not_configured', 'memory_unavailable',
  'invalid_memory', 'memory_conflict',
]);

function record(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function exact(value: unknown, fields: string[]): value is Record<string, unknown> {
  return record(value) && Object.keys(value).sort().join(',') === [...fields].sort().join(',');
}

export function memoryId(value: unknown): string | null {
  return typeof value === 'string' && UUID.test(value) ? value.toLowerCase() : null;
}

function positive(value: unknown): value is number {
  return Number.isSafeInteger(value) && Number(value) > 0 && Number(value) <= 2_147_483_647;
}

function category(value: unknown): value is MemoryCategory {
  return value === 'store_fact' || value === 'owner_preference' || value === 'behavior_rule';
}

function text(value: unknown): value is string {
  return typeof value === 'string' && value.trim().length > 0
    && new TextEncoder().encode(value).length <= MAX_MEMORY_BYTES;
}

export function parseMemory(raw: unknown, storeId: string): MemoryItem | null {
  const selectedStore = memoryId(storeId);
  if (!selectedStore || !record(raw) || !memoryId(raw.memory_id) || memoryId(raw.store_id) !== selectedStore
    || !category(raw.category) || !positive(raw.version)
    || (raw.status !== 'active' && raw.status !== 'pending_approval' && raw.status !== 'forgotten')
    || typeof raw.expires_at !== 'string' || !TIMESTAMP.test(raw.expires_at)
    || !Number.isFinite(Date.parse(raw.expires_at))) return null;
  const forgotten = raw.status === 'forgotten';
  if (forgotten ? raw.text !== '' : !text(raw.text)) return null;
  const approvedReference = memoryId(raw.approval_id) !== null
    && typeof raw.preview_hash === 'string' && HASH.test(raw.preview_hash);
  const noReference = raw.approval_id === null && raw.preview_hash === null;
  if (raw.category === 'behavior_rule' && !forgotten) {
    if (raw.review_status !== 'pending' && raw.review_status !== 'approved'
      && raw.review_status !== 'rejected' && raw.review_status !== 'stale') return null;
    if ((raw.review_status === 'approved') !== (raw.status === 'active')) return null;
    if (raw.review_status === 'stale' ? !approvedReference && !noReference : !approvedReference) return null;
  } else if (raw.review_status !== 'not_required' || !noReference || raw.status === 'pending_approval') return null;
  return {
    memory_id: memoryId(raw.memory_id)!, store_id: memoryId(raw.store_id)!,
    category: raw.category, text: raw.text as string, version: raw.version,
    status: raw.status, expires_at: raw.expires_at,
    approval_id: raw.approval_id as string | null, preview_hash: raw.preview_hash as string | null,
    review_status: raw.review_status as MemoryItem['review_status'],
  };
}

export function parseMemoryPage(raw: unknown, storeId: string): MemoryItem[] | null {
  if (!memoryId(storeId) || !record(raw) || !Array.isArray(raw.items) || raw.items.length > 100) return null;
  const items = raw.items.map((value) => parseMemory(value, storeId));
  if (!items.every((value): value is MemoryItem => value !== null && value.status !== 'forgotten')) return null;
  return new Set(items.map((item) => item.memory_id)).size === items.length ? items : null;
}

export function memoryListQuery(params: URLSearchParams): { store_id: string } | null {
  const storeId = memoryId(params.get('store_id'));
  return params.getAll('store_id').length === 1 && storeId ? { store_id: storeId } : null;
}

type WriteBody = { store_id: string; category: MemoryCategory; text: string };
type Keyed<T> = { body: T; idempotencyKey: string };

function writeBody(raw: Record<string, unknown>): WriteBody | null {
  const storeId = memoryId(raw.store_id);
  return storeId && category(raw.category) && text(raw.text)
    ? { store_id: storeId, category: raw.category, text: raw.text } : null;
}

export function memoryWriteMutation(raw: unknown): Keyed<WriteBody> | null {
  if (!exact(raw, ['store_id', 'category', 'text', 'idempotency_key'])
    || typeof raw.idempotency_key !== 'string' || !KEY.test(raw.idempotency_key)) return null;
  const body = writeBody(raw);
  return body ? { body, idempotencyKey: raw.idempotency_key } : null;
}

export function memoryEditMutation(raw: unknown): Keyed<WriteBody & { expected_version: number }> | null {
  if (!exact(raw, ['store_id', 'category', 'text', 'expected_version', 'idempotency_key'])
    || !positive(raw.expected_version) || typeof raw.idempotency_key !== 'string'
    || !KEY.test(raw.idempotency_key)) return null;
  const body = writeBody(raw);
  return body ? { body: { ...body, expected_version: raw.expected_version }, idempotencyKey: raw.idempotency_key } : null;
}

export function memoryForgetMutation(raw: unknown): {
  query: { store_id: string; expected_version: string }; idempotencyKey: string;
} | null {
  if (!exact(raw, ['store_id', 'expected_version', 'idempotency_key'])
    || !positive(raw.expected_version) || typeof raw.idempotency_key !== 'string'
    || !KEY.test(raw.idempotency_key)) return null;
  const storeId = memoryId(raw.store_id);
  return storeId ? { query: { store_id: storeId, expected_version: String(raw.expected_version) },
    idempotencyKey: raw.idempotency_key } : null;
}
