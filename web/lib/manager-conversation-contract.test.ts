import { describe, expect, it } from 'vitest';

import { MESSAGE_PROCESSING_LABELS, projectManagerIntentWork } from './manager-conversation-contract';

/*
 * R68-08 의 웹 증거다. 메시지 처리 상태와 업무 접수·완료는 서로 다른 영수증이다. 투영 함수 중
 * 메시지 영수증, 다음 확인, 완료 확인은 호출처가 없어 지웠으므로(PLAN_70 8.5), 남은 두 경로인
 * 처리 상태 문구와 업무 접수 투영으로 같은 구분을 확인한다.
 */
describe('message processing is distinct from accepted work and completed work', () => {
  it('does not turn a completed answer into accepted work or completed work', () => {
    const answered = {
      message_id: 'message-1',
      conversation_id: 'conversation-1',
      processing: { status: 'completed', result_message_id: 'answer-1', error_code: null },
    };
    expect(projectManagerIntentWork(answered).state).toBe('unavailable');
    expect(MESSAGE_PROCESSING_LABELS.completed).toBe('메시지 처리가 끝났어요.');
    for (const label of Object.values(MESSAGE_PROCESSING_LABELS)) {
      expect(label).toContain('메시지');
      expect(label).not.toContain('업무 완료');
      expect(label).not.toContain('맡겼');
    }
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
    { message_id: 'message-1', processing: { status: 'completed', result_message_id: null, error_code: null } },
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
});
