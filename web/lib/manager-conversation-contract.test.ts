import { describe, expect, it } from 'vitest';

import {
  projectManagerCompletion,
  projectManagerIntentWork,
  projectManagerMessageReceipt,
  projectManagerNextCheck,
  type ManagerMessageReceipt,
} from './manager-conversation-contract';

function receipt(status: ManagerMessageReceipt['processing']['status'] = 'pending'): ManagerMessageReceipt {
  return {
    message_id: 'message-1',
    client_message_id: 'client-message-1',
    conversation_id: 'conversation-1',
    sequence: 1,
    conversation_version: 2,
    accepted_at: '2026-10-03T09:00:00+09:00',
    processing: { status, result_message_id: null, error_code: null },
  };
}

describe('durable message receipt is distinct from work acceptance and completion', () => {
  it.each(['pending', 'processing', 'completed', 'failed'] as const)(
    'keeps the persisted receipt while processing is %s', (status) => {
      const wire = receipt(status);
      if (status === 'failed') wire.processing.error_code = 'processing_failed';
      const view = projectManagerMessageReceipt(wire);
      expect(view.state).toBe(status);
      expect(view.receipt?.message_id).toBe('message-1');
      expect(view.label).toContain('메시지');
      expect(view.label).not.toContain('업무 완료');
      expect(view.label).not.toContain('맡겼');
    },
  );

  it('does not turn a completed answer into accepted work or completed work', () => {
    const wire = receipt('completed');
    wire.processing.result_message_id = 'answer-1';
    expect(projectManagerMessageReceipt(wire).label).toBe('메시지 처리가 끝났어요.');
    expect(projectManagerCompletion(wire).state).toBe('unverified');
  });

  it.each([
    null,
    undefined,
    {},
    { status: 201, message: '접수됐습니다' },
    { ...receipt(), accepted_at: null },
    { ...receipt(), accepted_at: '2026-10-03T09:00:00' },
    { ...receipt(), accepted_at: 'not-a-date' },
    { ...receipt(), sequence: 0 },
    { ...receipt(), sequence: 1.5 },
    { ...receipt(), conversation_version: 0 },
    { ...receipt(), message_id: '' },
    { ...receipt(), client_message_id: ' ' },
    { ...receipt(), conversation_id: null },
    { ...receipt(), processing: { status: 'succeeded', result_message_id: null, error_code: null } },
    { ...receipt(), processing: { status: 'pending' } },
  ])('does not claim a server receipt for missing or malformed data %#', (wire) => {
    expect(projectManagerMessageReceipt(wire)).toMatchObject({ state: 'not_received', receipt: null });
  });

  it('does not render raw processing error codes as user text', () => {
    const wire = receipt('failed');
    wire.processing.error_code = 'internal_sensitive_debug';
    const view = projectManagerMessageReceipt(wire);
    expect(view.state).toBe('failed');
    expect(view.label).not.toContain('internal_sensitive_debug');
  });

  it('keeps a scheduled retry pending despite the previous attempt error code', () => {
    const wire = receipt('pending');
    wire.processing.error_code = 'model_unavailable';
    const view = projectManagerMessageReceipt(wire);
    expect(view.state).toBe('pending');
    expect(view.receipt?.message_id).toBe('message-1');
    expect(view.receipt?.processing.error_code).toBe('model_unavailable');
    expect(view.label).not.toContain('model_unavailable');
  });
});

describe('an intent draft is distinct from accepted work', () => {
  const accepted = {
    intent_state: 'accepted',
    intent_id: 'intent-1',
    draft_version: 2,
    command_receipt_id: 'command-receipt-1',
    accepted_at: '2026-10-03T09:05:00+09:00',
    case_ids: ['case-1'],
    responsibility_ids: [],
  };

  it('keeps a draft under review even when unrelated receipt fields exist', () => {
    expect(projectManagerIntentWork({ ...accepted, intent_state: 'draft' })).toEqual({
      state: 'draft', label: '맡길 내용을 확인해 주세요.', intentId: 'intent-1', draftVersion: 2,
    });
  });

  it('shows accepted work only with a command receipt and real work references', () => {
    expect(projectManagerIntentWork(accepted)).toMatchObject({
      state: 'accepted', commandReceiptId: 'command-receipt-1', caseIds: ['case-1'],
    });
  });

  it('allows an accepted responsibility without inventing a child case', () => {
    expect(projectManagerIntentWork({ ...accepted, case_ids: [], responsibility_ids: ['responsibility-1'] }))
      .toMatchObject({ state: 'accepted', caseIds: [], responsibilityIds: ['responsibility-1'] });
  });

  it.each([
    receipt('completed'),
    { ...accepted, command_receipt_id: null },
    { ...accepted, command_receipt_id: '' },
    { ...accepted, accepted_at: null },
    { ...accepted, case_ids: [], responsibility_ids: [] },
    { ...accepted, case_ids: [''] },
    { ...accepted, responsibility_ids: null },
    { ...accepted, draft_version: 0 },
    { ...accepted, intent_id: '' },
    { ...accepted, intent_state: 'proposed' },
  ])('does not report work accepted for an incomplete or different receipt %#', (wire) => {
    expect(projectManagerIntentWork(wire).state).toBe('unavailable');
  });

  it('does not equate accepted work with a registered next check or completion', () => {
    expect(projectManagerNextCheck(accepted).state).toBe('unavailable');
    expect(projectManagerCompletion(accepted).state).toBe('unverified');
  });
});

describe('a next-check candidate becomes a promise only with durable registration', () => {
  it('shows an unregistered suggestion as a candidate even when a date exists', () => {
    expect(projectManagerNextCheck({
      registration_state: 'unregistered', due_at: '2026-10-04T09:00:00+09:00',
    })).toMatchObject({ state: 'candidate' });
  });

  it('shows a registered commitment and its exact server timestamp', () => {
    expect(projectManagerNextCheck({
      registration_state: 'registered', commitment_id: 'wake-1', due_at: '2026-10-04T00:00:00Z',
    })).toMatchObject({ state: 'scheduled', commitmentId: 'wake-1', dueAt: '2026-10-04T00:00:00Z' });
  });

  it('does not schedule a failed registration even if a candidate date remains', () => {
    expect(projectManagerNextCheck({
      registration_state: 'failed', commitment_id: 'wake-1', due_at: '2026-10-04T00:00:00Z',
    })).toMatchObject({ state: 'registration_failed' });
  });

  it.each([
    {},
    { next_check_at: '2026-10-04T00:00:00Z' },
    { registration_state: 'registered', due_at: '2026-10-04T00:00:00Z' },
    { registration_state: 'registered', commitment_id: 'wake-1' },
    { registration_state: 'registered', commitment_id: ' ', due_at: '2026-10-04T00:00:00Z' },
    { registration_state: 'registered', commitment_id: 'wake-1', due_at: 'tomorrow' },
    { registration_state: 'registered', commitment_id: 'wake-1', due_at: '2026-10-04T09:00:00' },
  ])('does not invent a registered next check for incomplete data %#', (wire) => {
    expect(projectManagerNextCheck(wire).state).toBe('unavailable');
  });
});

describe('completion follows the server verification and evidence references together', () => {
  it('shows the server-verified completion with nonempty evidence', () => {
    expect(projectManagerCompletion({
      completion_state: 'verified', evidence_refs: ['receipt:1', 'human-attestation:2'],
    })).toMatchObject({ state: 'verified', evidenceRefs: ['receipt:1', 'human-attestation:2'] });
  });

  it.each([
    null,
    { completion_state: 'verified', evidence_refs: [] },
    { completion_state: 'verified', evidence_refs: [''] },
    { completion_state: 'verified', evidence_refs: ['receipt:1', null] },
    { completion_state: 'verified' },
    { completion_state: 'unverified', evidence_refs: ['receipt:1'] },
    { completion_state: 'pending', evidence_refs: ['receipt:1'] },
    { status: 'completed', text: '완료했습니다', receipt_id: 'receipt:1' },
  ])('does not substitute text, transport success, or evidence presence for verification %#', (wire) => {
    expect(projectManagerCompletion(wire).state).toBe('unverified');
  });
});
