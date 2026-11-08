import { describe, expect, it } from 'vitest';

import {
  confirmLabel,
  INTENT_KIND_LABELS,
  conversationTimeline,
  mergeMessagePages,
  messageIsWorking,
  intentReviewDrafts,
  intentReviewGroups,
  intentConfirmationItems,
  newPendingMessage,
  sendFailureState,
  intentCardLabel,
  managerSurfaceError,
  type PendingMessage,
  pageReportsDelay,
  restoredIntentOutcomes,
  type IntentDraft,
} from './manager-conversation-view';

describe('native goal review', () => {
  const base = {
    intent_id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', draft_version: 1,
    preview_hash: 'a'.repeat(64), target_refs: ['store:one'],
    goal_id: 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb', goal_title: '검토할 원래 목표',
    declared_completion_conditions: ['점주가 원가 근거를 확인합니다'],
    conversation_id: 'private-one', source_message_id: 'message-one', store_id: 'store-one',
    producer_run_id: 'run-one',
  };
  const second = { ...base, intent_id: 'cccccccc-cccc-4ccc-8ccc-cccccccccccc' };

  it('groups every exact item under the original private title and keeps legacy singles', () => {
    const legacy = { ...base, goal_id: null, goal_title: null, intent_id: 'legacy' };
    const drafts = intentReviewDrafts({ items: [base, legacy, second] });
    expect(drafts).not.toBeNull();
    expect(intentReviewGroups(drafts!)).toMatchObject([
      { goalId: base.goal_id, title: base.goal_title, items: [base, second] },
      { goalId: null, items: [legacy] },
    ]);
  });

  it('accepts absent or null legacy fields but rejects malformed or inconsistent grouped metadata', () => {
    const { goal_id: _goal, goal_title: _title, declared_completion_conditions: _conditions, ...legacy } = base;
    expect(intentReviewDrafts({ items: [legacy] })).not.toBeNull();
    expect(intentReviewDrafts({ items: [{ ...legacy, declared_completion_conditions: null }] })).not.toBeNull();
    for (const changed of [
      { goal_title: null }, { goal_title: 7 }, { declared_completion_conditions: [''] },
      { declared_completion_conditions: [8] }, { goal_id: 'forged' },
    ]) expect(intentReviewDrafts({ items: [{ ...base, ...changed }] })).toBeNull();
    expect(intentReviewDrafts({ items: [base, { ...second, goal_title: '다른 제목' }] })).toBeNull();
    expect(intentReviewDrafts({ items: [base, { ...second, source_message_id: 'other' }] })).toBeNull();
    expect(intentReviewDrafts({ items: [base, base] })).toBeNull();
  });

  it('builds stable exact review items regardless of response ordering without sending private text', () => {
    const items = intentConfirmationItems([second, base] as never);
    expect(items).toEqual(intentConfirmationItems([base, second] as never));
    expect(items).toEqual([
      { intent_id: base.intent_id, draft_version: 1, expected_version: 1, preview_hash: base.preview_hash, resolved_target_refs: base.target_refs },
      { intent_id: second.intent_id, draft_version: 1, expected_version: 1, preview_hash: second.preview_hash, resolved_target_refs: second.target_refs },
    ]);
    expect(JSON.stringify(items)).not.toContain(base.goal_title);
    expect(JSON.stringify(items)).not.toContain(base.declared_completion_conditions[0]);
  });
});

describe('managerSurfaceError', () => {
  it.each([
    [503, { code: 'manager_upstream_feature_disabled' }, 'disabled'],
    [503, { code: 'manager_upstream_503', detail: 'manager_message_processing_not_configured' }, 'processing_closed'],
    [503, { code: 'manager_upstream_503', detail: 'manager_conversations_not_configured' }, 'not_configured'],
    [503, { code: 'manager_upstream_503', detail: 'manager_intents_not_configured' }, 'not_configured'],
    [503, { code: 'manager_upstream_503', detail: 'identity_not_configured' }, 'not_configured'],
    [503, { code: 'manager_upstream_not_configured' }, 'not_configured'],
    [503, { code: 'manager_upstream_503', detail: 'manager_conversation_unavailable' }, 'unavailable'],
    [503, { code: 'manager_upstream_503' }, 'unavailable'],
    [401, { code: 'unauthorized' }, 'session'],
    [403, { code: 'manager_upstream_403' }, 'forbidden'],
    [404, { code: 'manager_upstream_404' }, 'not_found'],
    [409, { code: 'manager_upstream_409' }, 'conflict'],
    [422, { code: 'manager_upstream_422' }, 'invalid'],
    [400, { code: 'invalid_message' }, 'invalid'],
    [502, { code: 'manager_upstream_unavailable' }, 'connection'],
    [504, { code: 'manager_upstream_timeout' }, 'connection'],
  ])('%i %j is %s', (status, payload, kind) => {
    const error = managerSurfaceError(status, payload);
    expect(error.kind).toBe(kind);
    expect(error.message).not.toMatch(/manager_|_not_configured|detail/);
  });

  it('never shows an unknown upstream detail', () => {
    const error = managerSurfaceError(503, { detail: 'internal cred://leak' });
    expect(JSON.stringify(error)).not.toContain('cred://');
  });
});

describe('conversationTimeline', () => {
  const accepted = {
    message_id: 'm1',
    sequence: 1,
    role: 'user' as const,
    text: '마진 확인해 줘',
    created_at: '2026-10-04T01:00:00Z',
    processing: { status: 'completed' as const, result_message_id: 'a1', error_code: 'x' },
  };
  const answer = {
    message_id: 'a1',
    sequence: 2,
    role: 'assistant' as const,
    text: '검토할 업무 1건을 준비했어요.',
    created_at: '2026-10-04T01:00:05Z',
  };

  it('orders server messages and labels processing without error codes', () => {
    const rows = conversationTimeline([answer, accepted], []);
    expect(rows.map((row) => row.key)).toEqual(['m1', 'a1']);
    expect(rows[0]).toMatchObject({ role: 'user', status: 'completed', label: '메시지 처리가 끝났어요.' });
    expect(JSON.stringify(rows)).not.toContain('error_code');
    expect(rows[1]).toMatchObject({ role: 'assistant', reviewMessageId: 'm1' });
  });

  it('keeps existing Task targets in history and pending rows without offering a new intake review', () => {
    const targetCaseId = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
    const pending = newPendingMessage('이 업무는 알아서 진행해 주세요.', 3, undefined, undefined, false, targetCaseId);
    const rows = conversationTimeline([{ ...accepted, target_case_id: targetCaseId }, answer], [pending]);
    expect(rows.every((row) => row.targetCaseId === targetCaseId && row.reviewMessageId === null)).toBe(true);
  });

  it('keeps an unreceived local message with its original ids until the server has it', () => {
    const pending: PendingMessage = {
      clientMessageId: 'c1',
      idempotencyKey: 'manager-message-c1',
      text: '재고도 봐 줘',
      expectedVersion: 3,
      state: 'sending',
    };
    const rows = conversationTimeline([accepted], [pending]);
    expect(rows.at(-1)).toMatchObject({ key: 'c1', status: 'sending', label: '보내는 중이에요.' });
    const unknown = conversationTimeline([accepted], [{ ...pending, state: 'unknown' }]);
    expect(unknown.at(-1)?.label).toBe('접수 여부를 아직 확인하지 못했어요.');
    const failed = conversationTimeline([accepted], [{ ...pending, state: 'not_received' }]);
    expect(failed.at(-1)?.label).toBe('아직 접수되지 않았어요.');
  });

  it('keeps a pending receipt as pending even with a previous error code', () => {
    const rows = conversationTimeline(
      [{ ...accepted, processing: { status: 'pending', result_message_id: null, error_code: 'lease_expired' } }],
      [],
    );
    expect(rows[0]).toMatchObject({ status: 'pending', label: '메시지가 접수됐어요.' });
  });

  it('keeps checking the actual agent after a completed answer receipt', () => {
    const message = { ...accepted, agent_running: true };
    expect(messageIsWorking(message)).toBe(true);
    expect(conversationTimeline([message], [])[0]).toMatchObject({
      status: 'completed', label: '매니저가 계속 확인하고 있어요.',
    });
    expect(message.processing.status).toBe('completed');
  });

  it('ends checking on false or absent agent metadata and ignores truthy malformed values', () => {
    expect(messageIsWorking(accepted)).toBe(false);
    expect(messageIsWorking({ ...accepted, agent_running: false })).toBe(false);
    expect(messageIsWorking({ ...accepted, agent_running: 'true' } as never)).toBe(false);
    expect(messageIsWorking({ ...answer, agent_running: true })).toBe(false);
  });
});

describe('intentCardLabel', () => {
  it('only says the work was handed over after a server receipt with ids', () => {
    expect(
      intentCardLabel({
        intent_id: 'i1',
        draft_version: 1,
        status: 'accepted',
        intent_state: 'accepted',
        reason_code: null,
        command_receipt_id: 'r1',
        accepted_at: '2026-10-04T01:00:00Z',
        case_ids: ['case-1'],
        responsibility_ids: [],
        snapshot_id: null,
        acceptance_decision_id: null,
      }),
    ).toBe('업무가 접수됐어요.');
    expect(
      intentCardLabel({
        intent_id: 'i1',
        draft_version: 1,
        status: 'accepted',
        intent_state: 'accepted',
        reason_code: null,
        command_receipt_id: 'r1',
        accepted_at: '2026-10-04T01:00:00Z',
        case_ids: [],
        responsibility_ids: [],
        snapshot_id: null,
        acceptance_decision_id: null,
      }),
    ).toBe('업무 접수를 확인하지 못했어요.');
  });
});

describe('send failure states', () => {
  it('treats a lost or 5xx response as unknown and a refusal as not received', () => {
    expect(sendFailureState(managerSurfaceError(0, null))).toBe('unknown');
    expect(sendFailureState(managerSurfaceError(502, { code: 'x' }))).toBe('unknown');
    expect(sendFailureState(managerSurfaceError(503, { code: 'manager_upstream_503' }))).toBe('unknown');
    expect(
      sendFailureState(
        managerSurfaceError(503, { detail: 'manager_message_processing_not_configured' }),
      ),
    ).toBe('not_received');
    expect(sendFailureState(managerSurfaceError(409, {}))).toBe('not_received');
  });

  it('pins the first expected version with fresh ids', () => {
    const first = newPendingMessage('a', 3);
    const second = newPendingMessage('a', 3);
    expect(first).toMatchObject({ expectedVersion: 3, state: 'sending' });
    expect(first.idempotencyKey).toBe(`manager-message-${first.clientMessageId}`);
    expect(second.clientMessageId).not.toBe(first.clientMessageId);
  });

  it('pins the explicit selected store with the original version', () => {
    const pending = newPendingMessage('매장 확인', 3, 'selected-store');
    expect(pending).toMatchObject({ expectedVersion: 3, selectedStoreId: 'selected-store' });
    expect(newPendingMessage('고르지 않음', 3).selectedStoreId).toBeUndefined();
  });
});

describe('accepted outcome restoration without a decision ledger', () => {
  const drafts = [{ intent_id: 'intent-1', draft_version: 1 }] as IntentDraft[];
  const outcome = { intent_id: 'intent-1', draft_version: 1, status: 'accepted', intent_state: 'accepted',
    command_receipt_id: 'receipt-1', snapshot_id: 'snapshot-1', acceptance_decision_id: null,
    accepted_at: '2026-10-09T00:00:00Z', case_ids: ['case-1'], responsibility_ids: [], reason_code: null };

  it('restores an accepted snapshot with no acceptance decision', () => {
    expect(restoredIntentOutcomes({ accepted_outcomes: [outcome] }, drafts)).toEqual({ 'intent-1': outcome });
    expect(restoredIntentOutcomes({ accepted_outcomes: [{ ...outcome, acceptance_decision_id: 'old-decision' }] }, drafts)).not.toEqual({});
  });

  it.each([
    { ...outcome, command_receipt_id: null }, { ...outcome, snapshot_id: null },
    { ...outcome, draft_version: 2 }, { ...outcome, case_ids: [] },
    { ...outcome, case_ids: ['case-1', 'case-2'] }, { ...outcome, case_ids: [true] },
    { ...outcome, acceptance_decision_id: true },
  ])('rejects missing or changed acceptance bindings %j', (value) => {
    expect(restoredIntentOutcomes({ accepted_outcomes: [value] }, drafts)).toEqual({});
  });
});

describe('mergeMessagePages', () => {
  it('orders by sequence and keeps one copy across page edges', () => {
    const message = (id: string, sequence: number) => ({
      message_id: id,
      sequence,
      role: 'user' as const,
      text: id,
      created_at: '2026-10-04T01:00:00Z',
    });
    const merged = mergeMessagePages([
      [message('a', 1), message('b', 2)],
      [message('b', 2), message('c', 3)],
    ]);
    expect(merged.map((item) => item.message_id)).toEqual(['a', 'b', 'c']);
  });
});

describe('confirmLabel', () => {
  it('names what is handed over', () => {
    expect(confirmLabel('task')).toBe('이 업무 맡기기');
    expect(INTENT_KIND_LABELS.check).toBe('예정 확인');
    expect(confirmLabel('check')).toBe('이 업무 맡기기');
    expect(confirmLabel('responsibility')).toBe('계속 살피도록 맡기기');
  });
});

describe('pageReportsDelay', () => {
  it('reports a delay only when the server says so explicitly', () => {
    expect(pageReportsDelay({ items: [], next_cursor: null, processing_delayed: true })).toBe(true);
    for (const value of [false, 'true', 1, null, undefined]) {
      expect(pageReportsDelay({ items: [], processing_delayed: value })).toBe(false);
    }
    expect(pageReportsDelay({ items: [] })).toBe(false);
    expect(pageReportsDelay(null)).toBe(false);
  });
});
