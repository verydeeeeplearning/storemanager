import { describe, expect, it } from 'vitest';

import {
  CONVERSATION_DETAILS,
  INTENT_DETAILS,
  conversationCreateMutation,
  conversationListQuery,
  conversationMessageMutation,
  conversationMessagesQuery,
  intentConfirmMutation,
  intentDismissMutation,
  intentDraftQuery,
} from './manager-conversation-bff';

const STORE = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
it('preserves one bounded message window and rejects mixed cursors or foreign fields', () => {
  expect(conversationMessagesQuery(new URLSearchParams({ latest: '1', limit: '100' }))).toEqual({ latest: 'true', limit: '100' });
  expect(conversationMessagesQuery(new URLSearchParams({ anchor_message_id: STORE }))).toEqual({ anchor_message_id: STORE });
  expect(conversationMessagesQuery(new URLSearchParams({ latest: '1', cursor: 'old' }))).toBeNull();
  expect(conversationMessagesQuery(new URLSearchParams({ before_sequence: '0' }))).toBeNull();
  expect(conversationMessagesQuery(new URLSearchParams({ before_sequence: '2147483648' }))).toBeNull();
});
const CLIENT = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const INTENT = 'cccccccc-cccc-4ccc-8ccc-cccccccccccc';
const KEY = 'manager-key-0001';
const HASH = 'a'.repeat(64);

describe('conversation create', () => {
  it('moves the idempotency key out of the body', () => {
    expect(conversationCreateMutation({ store_ids: [STORE], idempotency_key: KEY })).toEqual({
      body: { store_ids: [STORE] },
      idempotencyKey: KEY,
    });
  });

  it.each([
    { store_ids: [], idempotency_key: KEY },
    { store_ids: [STORE, STORE], idempotency_key: KEY },
    { store_ids: ['not-a-uuid'], idempotency_key: KEY },
    { store_ids: [STORE], idempotency_key: 'short' },
    { store_ids: [STORE], idempotency_key: 'has space in it' },
    { store_ids: [STORE], idempotency_key: KEY, tenant_id: STORE },
    null,
  ])('rejects %j', (raw) => {
    expect(conversationCreateMutation(raw)).toBeNull();
  });
});

describe('conversation message', () => {
  const valid = {
    client_message_id: CLIENT,
    message: '오늘 상품별 마진을 확인해 줘',
    expected_version: 1,
    idempotency_key: KEY,
  };

  it('keeps the message and fixed client id for retries', () => {
    expect(conversationMessageMutation(valid)).toEqual({
      body: { client_message_id: CLIENT, message: valid.message, expected_version: 1 },
      idempotencyKey: KEY,
    });
  });

  it('keeps an existing Task target separate from new-work choices and server-owned versions', () => {
    expect(conversationMessageMutation({ ...valid, target_case_id: INTENT })?.body).toHaveProperty('target_case_id', INTENT);
    for (const extra of [{ interaction_mode: 'autonomous' }, { interaction_choice_required: true },
      { target_case_version: 1 }, { target_interaction_version: 1 }, { actor_id: STORE }]) {
      expect(conversationMessageMutation({ ...valid, target_case_id: INTENT, ...extra })).toBeNull();
    }
  });

  it('accepts an explicit store choice and omits an unselected store', () => {
    expect(conversationMessageMutation({ ...valid, selected_store_id: STORE })?.body).toMatchObject({ selected_store_id: STORE });
    expect(conversationMessageMutation({ ...valid, selected_store_id: null })?.body).not.toHaveProperty('selected_store_id');
    expect(conversationMessageMutation({ ...valid, selected_store_id: '../other-store' })).toBeNull();
  });

  it('preserves the selected interaction mode but rejects invented modes and authority', () => {
    expect(conversationMessageMutation({ ...valid, interaction_mode: 'collaborative' })?.body)
      .toMatchObject({ interaction_mode: 'collaborative' });
    expect(conversationMessageMutation({ ...valid, selected_store_id: STORE, interaction_mode: 'autonomous' })?.body)
      .toMatchObject({ selected_store_id: STORE, interaction_mode: 'autonomous' });
    expect(conversationMessageMutation({ ...valid, interaction_mode: 'approval' })).toBeNull();
    expect(conversationMessageMutation({ ...valid, interaction_mode: 'autonomous', actor_id: STORE })).toBeNull();
  });

  it.each([
    { ...valid, message: '   ' },
    { ...valid, message: '가'.repeat(700) },
    { ...valid, expected_version: 0 },
    { ...valid, expected_version: 1.5 },
    { ...valid, client_message_id: 'x' },
    { ...valid, role: 'owner' },
  ])('rejects %j', (raw) => {
    expect(conversationMessageMutation(raw)).toBeNull();
  });
});

describe('queries', () => {
  it('allowlists cursor and limit only', () => {
    expect(conversationListQuery(new URLSearchParams('cursor=abc.def&limit=20&tenant=x'))).toEqual({
      cursor: 'abc.def',
      limit: '20',
    });
    expect(conversationListQuery(new URLSearchParams())).toEqual({});
    expect(conversationListQuery(new URLSearchParams('limit=0'))).toBeNull();
    expect(conversationListQuery(new URLSearchParams('limit=101'))).toBeNull();
    expect(conversationListQuery(new URLSearchParams(`cursor=${'x'.repeat(2049)}`))).toBeNull();
    expect(conversationListQuery(new URLSearchParams('cursor=a&cursor=b'))).toBeNull();
  });

  it('requires one message id for intent drafts', () => {
    expect(intentDraftQuery(new URLSearchParams(`message_id=${CLIENT}`))).toEqual({
      message_id: CLIENT,
    });
    expect(intentDraftQuery(new URLSearchParams())).toBeNull();
    expect(intentDraftQuery(new URLSearchParams('message_id=nope'))).toBeNull();
  });
});

describe('intent confirm', () => {
  const item = {
    intent_id: INTENT,
    draft_version: 1,
    expected_version: 1,
    preview_hash: HASH,
    resolved_target_refs: ['target:1'],
  };

  it('accepts a reviewed batch', () => {
    expect(intentConfirmMutation({ items: [item], idempotency_key: KEY })).toEqual({
      body: { items: [item] },
      idempotencyKey: KEY,
    });
  });

  it.each([
    { items: [], idempotency_key: KEY },
    { items: [item, item], idempotency_key: KEY },
    { items: [{ ...item, preview_hash: 'ABC' }], idempotency_key: KEY },
    { items: [{ ...item, resolved_target_refs: Array(101).fill('t') }], idempotency_key: KEY },
    { items: [{ ...item, approve_external: true }], idempotency_key: KEY },
    { items: Array.from({ length: 21 }, () => item), idempotency_key: KEY },
  ])('rejects %j', (raw) => {
    expect(intentConfirmMutation(raw)).toBeNull();
  });
});

describe('detail allowlists', () => {
  it('lists only fixed backend vocabulary', () => {
    expect(CONVERSATION_DETAILS.has('manager_message_processing_not_configured')).toBe(true);
    expect(INTENT_DETAILS.has('manager_intent_conflict')).toBe(true);
    expect(CONVERSATION_DETAILS.has('feature_disabled')).toBe(false);
  });
});

describe('upstream parity edges', () => {
  it('judges blank messages the way the backend strip does', () => {
    const base = { client_message_id: CLIENT, expected_version: 1, idempotency_key: KEY };
    expect(conversationMessageMutation({ ...base, message: '\x1c' })).toBeNull();
    expect(conversationMessageMutation({ ...base, message: '　 ' })).toBeNull();
    expect(conversationMessageMutation({ ...base, message: '﻿' })).not.toBeNull();
  });

  it('accepts any UUID shape the backend accepts and sends store ids in one case', () => {
    const nil = '00000000-0000-0000-0000-000000000001';
    expect(
      conversationCreateMutation({ store_ids: [nil, STORE.toUpperCase()], idempotency_key: KEY })
        ?.body.store_ids,
    ).toEqual([nil, STORE]);
  });

  it('bounds versions to a PostgreSQL integer', () => {
    const base = { client_message_id: CLIENT, message: '안녕', idempotency_key: KEY };
    expect(conversationMessageMutation({ ...base, expected_version: 2_147_483_648 })).toBeNull();
  });
});

describe('intent dismiss', () => {
  const item = { intent_id: INTENT, draft_version: 1, expected_version: 1, preview_hash: HASH };

  it('passes only the exact review and moves the key to the header', () => {
    expect(intentDismissMutation({ ...item, idempotency_key: KEY })).toEqual({
      body: item,
      idempotencyKey: KEY,
    });
  });

  it.each([
    { ...item, idempotency_key: 'short' },
    { ...item, preview_hash: 'ABC', idempotency_key: KEY },
    { ...item, draft_version: 0, idempotency_key: KEY },
    { ...item, intent_id: 'not-a-uuid', idempotency_key: KEY },
    { ...item, resolved_target_refs: [], idempotency_key: KEY },
    { ...item, actor_id: INTENT, idempotency_key: KEY },
    item,
    null,
  ])('rejects %j', (raw) => {
    expect(intentDismissMutation(raw)).toBeNull();
  });
});
