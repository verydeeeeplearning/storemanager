import { describe, expect, it } from 'vitest';

import {
  confirmLabel,
  conversationTimeline,
  mergeMessagePages,
  newPendingMessage,
  sendFailureState,
  DISMISSED_LABEL,
  intentCardLabel,
  managerSurfaceError,
  type PendingMessage,
  pageReportsDelay,
} from './manager-conversation-view';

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

  it('names a dismissed item instead of asking to review it again', () => {
    expect(
      intentCardLabel({
        intent_id: 'i1',
        draft_version: 1,
        status: 'needs_review',
        intent_state: 'draft',
        reason_code: 'intent_dismissed',
        command_receipt_id: null,
        accepted_at: null,
        case_ids: [],
        responsibility_ids: [],
        snapshot_id: null,
        acceptance_decision_id: null,
      }),
    ).toBe(DISMISSED_LABEL);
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
