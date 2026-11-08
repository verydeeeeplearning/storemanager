import { expect, it } from 'vitest';
import { draftMutation, readDraft } from './manager-conversation-draft';

const ID = '11111111-1111-4111-8111-111111111111';
const pending = { client_message_id: ID, message: '매출 확인', expected_version: 3,
  idempotency_key: 'original-message-key', interaction_mode: 'collaborative' };
const valid = { text: '', pending: [pending], selected_store_id: null,
  interaction_mode: 'collaborative', expected_version: 0, idempotency_key: 'draft-command-key' };
it('keeps unknown-send identity, body, mode and original conversation version', () => {
  expect(draftMutation(valid)?.body.pending).toEqual([pending]);
  const restored = readDraft({ draft: { ...valid, conversation_id: ID, version: 1,
    expires_at: '2099-01-01T00:00:00Z' } }, ID);
  expect(restored?.content.pending[0]).toMatchObject({ clientMessageId: ID, state: 'unknown',
    expectedVersion: 3, interactionMode: 'collaborative', idempotencyKey: 'original-message-key' });
});
it('rejects forged authority, duplicate pending ids, wrong scope and oversized UTF-8', () => {
  for (const value of [{ ...valid, actor_id: ID }, { ...valid, text: '가'.repeat(700) },
    { ...valid, pending: [pending, pending] }, { ...valid, pending: [{ ...pending, actor_id: ID }] },
    { ...valid, expected_version: true }]) expect(draftMutation(value)).toBeNull();
  expect(readDraft({ draft: { ...valid, conversation_id: 'other', version: 1,
    expires_at: '2099-01-01T00:00:00Z' } }, ID)).toBeUndefined();
});

it('accepts the server nullable target and preserves a targeted unknown send without turning it into a new task', () => {
  const legacy = readDraft({ draft: { ...valid, pending: [{ ...pending, target_case_id: null }],
    target_case_id: null, conversation_id: ID, version: 1, expires_at: '2099-01-01T00:00:00Z' } }, ID);
  expect(legacy?.content.pending[0]).toMatchObject({ text: pending.message, interactionMode: 'collaborative' });
  const targeted = { ...pending, interaction_mode: null, target_case_id: ID };
  const restored = readDraft({ draft: { ...valid, interaction_mode: null, target_case_id: ID,
    pending: [targeted], conversation_id: ID, version: 1, expires_at: '2099-01-01T00:00:00Z' } }, ID);
  expect(restored?.content).toMatchObject({ targetCaseId: ID, pending: [{ targetCaseId: ID,
    clientMessageId: ID, idempotencyKey: pending.idempotency_key, expectedVersion: 3 }] });
});
