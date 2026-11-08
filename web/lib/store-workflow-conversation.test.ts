import { describe, expect, it } from 'vitest';
import { conversationMessageMutation } from './manager-conversation-bff';
import { draftMutation, draftWire, readDraft } from './manager-conversation-draft';
import { newPendingMessage } from './manager-conversation-view';
const STORE = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const WORKFLOW = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const CONVERSATION = 'cccccccc-cccc-4ccc-8ccc-cccccccccccc';
const original = { client_message_id: CONVERSATION, message: '금요일만 한 시간 늦춰 주세요.', expected_version: 3,
  selected_store_id: STORE, selected_workflow_id: WORKFLOW, expected_workflow_revision: 7, idempotency_key: 'workflow-message-original' };
describe('workflow conversation envelopes', () => {
  it('accepts the matched workflow revision and rejects partial, foreign authority and conflicting targets', () => {
    expect(conversationMessageMutation(original)?.body).toMatchObject({ selected_workflow_id: WORKFLOW, expected_workflow_revision: 7 });
    for (const patch of [{ expected_workflow_revision: undefined }, { selected_workflow_id: undefined }, { expected_workflow_revision: 0 },
      { target_case_id: CONVERSATION }, { interaction_mode: 'autonomous' }, { interaction_choice_required: true }, { selected_store_id: undefined }, { actor_id: CONVERSATION }]) {
      expect(conversationMessageMutation({ ...original, ...patch })).toBeNull();
    }
  });
  it('freezes root and unknown pending context through server draft save and restore', () => {
    const pending = newPendingMessage(original.message, 3, STORE, undefined, false, undefined,
      { selectedWorkflowId: WORKFLOW, expectedWorkflowRevision: 7 });
    const content = { text: '이어 쓸 내용', pending: [{ ...pending, state: 'unknown' as const }], selectedStoreId: STORE,
      interactionMode: '' as const, replyTarget: null, pendingReply: null, selectedWorkflowId: WORKFLOW, expectedWorkflowRevision: 7 };
    const wire = draftWire(content);
    const mutation = draftMutation({ ...wire, expected_version: 1, idempotency_key: 'draft-original-key' });
    expect(mutation?.body.selected_workflow_id).toBe(WORKFLOW);
    const restored = readDraft({ draft: { ...wire, conversation_id: CONVERSATION, version: 2, expires_at: '2099-01-01T00:00:00Z' } }, CONVERSATION);
    expect(restored?.content).toEqual(content);
    expect(restored?.content.pending[0].clientMessageId).toBe(pending.clientMessageId);
    expect(restored?.content.pending[0].expectedWorkflowRevision).toBe(7);
    expect(draftMutation({ ...wire, target_case_id: CONVERSATION, expected_version: 1, idempotency_key: 'draft-original-key' })).toBeNull();
  });
});
