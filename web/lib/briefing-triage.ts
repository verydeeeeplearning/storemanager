/**
 * 브리핑 분류 — 긴급 인터럽트 판정 (PLAN_49 M4 · `42` §3 · 데모 `W-TODAY`).
 *
 * 🔒 **긴급은 메뉴 탐색 대상이 아니라 인터럽트다** (`42` §1.1). F09 사고와 F01 긴급
 *    카드는 *"어느 화면에서든 상단 배너로 침투"* 하고 **수신 해제가 불가능**하다 —
 *    안전 관련이라 사용자가 끌 수 있으면 안 된다(데모 `W-TODAY` states 4항).
 *
 * 🔒 **여기서 세지 않고 나누기만 한다.** 서버가 준 항목을 어느 칸에 놓을지만 정한다 —
 *    없는 지표를 합성하면 화면이 서버보다 많이 아는 것이 된다.
 *
 * 순수 함수라 브리핑 렌더 없이 단독으로 검증한다.
 */

import type { ManagerBriefing, ManagerBriefingItem } from '@/lib/manager-types';

/** 즉시 개입이 필요한 심각도. 🔒 넓히는 쪽이 안전하다 — 좁히면 긴급이 묻힌다. */
const URGENT_SEVERITY = new Set(['urgent', 'critical']);

export function isUrgent(item: ManagerBriefingItem): boolean {
  return item.user_attention === 'immediate' || URGENT_SEVERITY.has(item.severity);
}

/** 서버의 항목을 현재 실행 증거로 나눕니다. 미실행·미확인은 자동 진행으로 세지 않습니다. */
export function briefingSections(briefing: ManagerBriefing): {
  decisions: ManagerBriefingItem[]; inProgress: ManagerBriefingItem[]; waiting: ManagerBriefingItem[];
} {
  const decisions = [...briefing.decision_items];
  const seen = new Set(decisions.map((item) => item.id));
  const inProgress: ManagerBriefingItem[] = [];
  const waiting: ManagerBriefingItem[] = [];
  for (const item of briefing.in_progress_items) {
    if (seen.has(item.id)) continue;
    seen.add(item.id);
    if (isUrgent(item) || item.user_attention === 'decision' || item.next_user_action
      || item.execution_status === 'failed_takeover' || item.execution_status === 'approval_required'
      || item.execution_status === 'expired_unexecuted' || item.retry_state === 'MANUAL_REQUIRED'
      || item.retry_state === 'EXHAUSTED') decisions.push(item);
    else if (['approved_queued', 'ready_for_dispatch', 'dispatched_unconfirmed'].includes(item.execution_status)
      || (item.execution_status === 'failed_retryable' && item.retry_state === 'SCHEDULED')) inProgress.push(item);
    else waiting.push(item);
  }
  return { decisions, inProgress, waiting };
}

export type Triage = {
  /** 상단 배너로 침투하는 항목. 결정/진행 중 **양쪽**에서 걷어낸다. */
  urgent: ManagerBriefingItem[];
  /** 사람 승인이 필요한 항목 (`next_user_action.kind === 'APPROVE'`). */
  awaitingApproval: ManagerBriefingItem[];
  /** 나머지 결정 항목. */
  decisions: ManagerBriefingItem[];
  inProgress: ManagerBriefingItem[];
};

export function triage(briefing: ManagerBriefing | null): Triage {
  if (!briefing) return { urgent: [], awaitingApproval: [], decisions: [], inProgress: [] };

  // 🔒 진행 중 항목에서도 긴급을 걷어낸다. "결정 칸에 있는 것만 긴급일 수 있다"고 보면
  //    Agent 가 처리 중인 사고가 배너에 뜨지 않는다 — 사고는 처리 중에도 긴급이다.
  const urgent = [...briefing.decision_items, ...briefing.in_progress_items].filter(isUrgent);
  const urgentIds = new Set(urgent.map((item) => item.id));

  const rest = briefing.decision_items.filter((item) => !urgentIds.has(item.id));
  return {
    urgent,
    awaitingApproval: rest.filter((item) => item.next_user_action?.kind === 'APPROVE'),
    decisions: rest.filter((item) => item.next_user_action?.kind !== 'APPROVE'),
    inProgress: briefing.in_progress_items.filter((item) => !urgentIds.has(item.id)),
  };
}

/**
 * 자동 종결 건수 — `normal_summary` 가 준 값만 쓴다.
 *
 * 🔒 **숨기지 않는다** (`W-TODAY` "자동 종결은 투명 노출(L4)"). 사람 판단 없이 끝난 일을
 *    감추면 점주는 시스템이 무엇을 했는지 모른 채 책임만 진다.
 * 🔒 값이 없으면 `null` 이다 — 0 으로 떨어뜨리면 "자동 종결이 없었다"는 **주장**이 된다.
 */
export function autoClosedCount(briefing: ManagerBriefing | null): number | null {
  const raw = briefing?.normal_summary?.auto_closed_count;
  return typeof raw === 'number' && Number.isFinite(raw) ? raw : null;
}
