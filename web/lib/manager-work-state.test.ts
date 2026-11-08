import { describe, expect, it } from 'vitest';
import { nextCheckDisplay, workStatus } from './manager-work-state';
import type { ManagerCaseDetail } from './manager-types';

const detail = {
  state: 'needs_takeover', execution_status: 'failed_takeover',
} as ManagerCaseDetail;

describe('workStatus', () => {
  it('distinguishes optional artifact feedback from mandatory facts', () => {
    const shown = workStatus({ ...detail, execution_status: 'waiting_for_feedback',
      waiting_for: { kind: 'PROVIDE_FEEDBACK', label: '산출물 의견 남기기', required_role: 'store_mgr', expires_at: null, is_expired: false } });
    expect(shown.state).toBe('산출물 의견 기다림');
    expect(shown.execution).not.toContain('실패');
  });
  it('keeps the actual question visible while its own producer is stopping', () => {
    const shown = workStatus({ ...detail, waiting_for: { kind: 'PROVIDE_FACTS', label: '매니저 질문 확인', required_role: 'owner', expires_at: null, is_expired: false }, stop_progress: { state: 'requested', delivery: 'none' } });
    expect(shown.state).toBe('점주 답변 기다림');
    expect(shown.execution).toBe('중단 요청됨 · 현재 단계 후 중단');
  });
  it.each([
    ['requested', '중단 요청됨 · 현재 단계 후 중단'],
    ['stopped', '자동 처리 중단 확인'],
    ['unknown', '중단 상태 확인 필요'],
  ] as const)('shows stop %s separately from the execution failure projection', (state, text) => {
    const shown = workStatus({ ...detail, stop_progress: { state, delivery: 'none' } });
    expect(shown.state).toBe(text);
    expect(shown.execution).not.toContain('실패');
  });

  it('keeps failures visible when there is no stop request', () => {
    expect(workStatus(detail).execution).toContain('실패');
  });

  it('never claims a sent or unknown external effect was cancelled', () => {
    const sent = workStatus({ ...detail, stop_progress: { state: 'stopped', delivery: 'already_sent' } });
    const unknown = workStatus({ ...detail, stop_progress: { state: 'requested', delivery: 'unknown' } });
    expect(sent.delivery).toContain('이미 발송');
    expect(unknown.delivery).toContain('확인 필요');
    expect(sent.delivery).not.toContain('취소 완료');
    expect(unknown.delivery).not.toContain('취소 완료');
  });
});

describe('nextCheckDisplay', () => {
  it.each(['scheduled', 'overdue'] as const)('does not infer a healthy consumer for old API state %s', (state) => {
    expect(nextCheckDisplay({ ...detail, next_check_state: state })).toBe('disconnected');
    expect(nextCheckDisplay({ ...detail, next_check_state: state, next_check_display: state })).toBe(state);
  });
});
