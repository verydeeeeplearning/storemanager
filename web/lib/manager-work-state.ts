import { EXECUTION_LABEL, LIFECYCLE_LABEL, label } from './case-labels';
import type { ManagerCaseDetail } from './manager-types';

const STOP_LABEL = {
  requested: '중단 요청됨 · 현재 단계 후 중단',
  stopped: '자동 처리 중단 확인',
  unknown: '중단 상태 확인 필요',
} as const;

const DELIVERY_LABEL = {
  none: null,
  cancelled: '아직 보내지 않은 발송 작업의 취소를 확인했습니다.',
  already_sent: '이미 발송된 작업은 되돌릴 수 없습니다. 수신 확인 기록을 확인해 주세요.',
  pending: '발송 작업의 중단을 확인하고 있습니다.',
  unknown: '발송 결과 확인 필요 · 발송 작업의 중단을 확인할 수 없습니다.',
} as const;

/** 표시만 바꾼다. lifecycle과 실행 권한은 서버 계약이 소유한다. */
export function workStatus(detail: ManagerCaseDetail) {
  const stop = detail.stop_progress;
  const stopped = stop?.state && stop.state !== 'none' ? STOP_LABEL[stop.state] : null;
  const waitingForFacts = detail.state === 'needs_takeover' && detail.waiting_for?.kind === 'PROVIDE_FACTS';
  const waitingForFeedback = detail.state === 'needs_takeover' && detail.waiting_for?.kind === 'PROVIDE_FEEDBACK';
  return {
    state: waitingForFeedback ? '산출물 의견 기다림' : waitingForFacts ? '점주 답변 기다림' : stopped ?? label(LIFECYCLE_LABEL, detail.state),
    execution: stopped ?? label(EXECUTION_LABEL, detail.execution_status),
    delivery: stop?.delivery ? DELIVERY_LABEL[stop.delivery] : null,
  };
}

export function nextCheckDisplay(detail: ManagerCaseDetail) {
  if (detail.next_check_display) return detail.next_check_display;
  const state = detail.next_check_state ?? 'none';
  return state === 'scheduled' || state === 'overdue' ? 'disconnected' : state;
}
