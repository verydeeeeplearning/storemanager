import { describe, expect, it } from 'vitest';
import { interactionMutation, readInteraction } from './manager-interaction';

const ID = '11111111-1111-4111-8111-111111111111';
describe('private Task interaction boundary', () => {
  it('shows inherited choices only with a distinct parent and exact source revision', () => {
    const inherited = { case_id: ID, store_id: ID, mode: 'collaborative', source: 'inherited', version: 1,
      expires_at: '2099-01-01T00:00:00Z', feedback_artifact_ref: null,
      inherited_from_case_id: '22222222-2222-4222-8222-222222222222', inherited_from_version: 3 };
    expect(readInteraction({ interaction: inherited }, ID, ID)?.source).toBe('inherited');
    for (const changes of [{ inherited_from_case_id: null }, { inherited_from_case_id: ID },
      { inherited_from_version: true }, { inherited_from_version: 0 }, { source: 'task' }]) {
      expect(readInteraction({ interaction: { ...inherited, ...changes } }, ID, ID)).toBeUndefined();
    }
  });
  it('accepts only bounded mode, version, store and retry key', () => {
    const valid = { store_id: ID, mode: 'collaborative', expected_version: 0, idempotency_key: 'interaction-123' };
    expect(interactionMutation(valid)?.body).toEqual({ store_id: ID, mode: 'collaborative', expected_version: 0 });
    for (const invalid of [{ ...valid, expected_version: true }, { ...valid, mode: 'approval' },
      { ...valid, actor_id: ID }, { ...valid, expected_version: 2147483648 }]) {
      expect(interactionMutation(invalid)).toBeNull();
    }
  });
  it('refuses to present another Task setting as this Task', () => {
    const record = { case_id: ID, store_id: ID, mode: 'autonomous', source: 'task', version: 1,
      expires_at: '2099-01-01T00:00:00Z', feedback_artifact_ref: null };
    expect(readInteraction({ interaction: record }, ID, ID)?.mode).toBe('autonomous');
    expect(readInteraction({ interaction: { ...record, case_id: 'other' } }, ID, ID)).toBeUndefined();
    expect(readInteraction({ interaction: { ...record, mode: 'approval' } }, ID, ID)).toBeUndefined();
    expect(readInteraction({ interaction: { ...record, source: ['task'] } }, ID, ID)).toBeUndefined();
    expect(readInteraction({ interaction: null }, ID, ID)).toBeNull();
  });
});
