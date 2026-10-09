import { describe, expect, it } from 'vitest';

import { memoryEditMutation, memoryForgetMutation, memoryListQuery, memoryWriteMutation, parseMemory, parseMemoryPage } from './manager-memory';

const STORE = 'aaaaaaaa-1111-1111-1111-111111111111';
const ID = '33333333-3333-3333-3333-333333333333';
const KEY = 'memory-key-0001';
const row = { memory_id: ID, store_id: STORE, category: 'store_fact', text: '월요일은 휴무',
  version: 1, status: 'active', expires_at: '2026-11-09T00:00:00+00:00', approval_id: null, preview_hash: null, review_status: 'not_required' };

describe('memory response boundary', () => {
  it('reads only the selected store and refuses a fabricated approval flag', () => {
    expect(parseMemoryPage({ items: [row] }, STORE)).toEqual([row]);
    expect(parseMemoryPage({ items: [row] }, ID)).toBeNull();
    expect(parseMemoryPage({ items: [] }, 'invalid-store')).toBeNull();
    expect(parseMemory({ ...row, store_id: 'invalid-store' }, 'invalid-store')).toBeNull();
    expect(parseMemory({ ...row, category: 'behavior_rule', approved: true }, STORE)).toBeNull();
    expect(parseMemory({ ...row, category: 'behavior_rule', approval_id: ID, preview_hash: 'a'.repeat(64), review_status: 'approved' }, STORE)).not.toBeNull();
  });

  it.each([
    { ...row, version: 0 }, { ...row, status: 'approved' }, { ...row, expires_at: 'invalid' },
    { ...row, text: '가'.repeat(1400) }, { ...row, status: 'forgotten' },
    { ...row, category: 'unknown' },
  ])('rejects an invalid or falsely active wire value: %j', (value) => {
    expect(parseMemory(value, STORE)).toBeNull();
  });
});

describe('memory BFF request boundary', () => {
  const body = { store_id: STORE, category: 'store_fact', text: '월요일 휴무', idempotency_key: KEY };
  it('moves the key to a header and keeps only the exact request', () => {
    expect(memoryWriteMutation(body)).toEqual({ body: { store_id: STORE, category: 'store_fact', text: '월요일 휴무' }, idempotencyKey: KEY });
    expect(memoryEditMutation({ ...body, expected_version: 2 })?.body.expected_version).toBe(2);
    expect(memoryForgetMutation({ store_id: STORE, expected_version: 2, idempotency_key: KEY })).toEqual({ query: { store_id: STORE, expected_version: '2' }, idempotencyKey: KEY });
  });

  it('requires one store and rejects browser authority and version claims', () => {
    expect(memoryListQuery(new URLSearchParams())).toBeNull();
    expect(memoryListQuery(new URLSearchParams(`store_id=${STORE}&store_id=${ID}`))).toBeNull();
    expect(memoryListQuery(new URLSearchParams(`store_id=${STORE}&tenant_id=${ID}`))).toEqual({ store_id: STORE });
    expect(memoryWriteMutation({ ...body, approved: true })).toBeNull();
    expect(memoryWriteMutation({ ...body, actor_id: ID })).toBeNull();
    expect(memoryEditMutation({ ...body, expected_version: 0 })).toBeNull();
    expect(memoryForgetMutation({ store_id: STORE, idempotency_key: KEY })).toBeNull();
  });
});
