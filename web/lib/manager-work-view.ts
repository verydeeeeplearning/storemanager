/**
 * '맡긴 일' 목록 (PLAN68 U02 · M1).
 *
 * 🔒 업무 상세는 기존 `/cases/[caseId]` 가 정본 경로다. 새 상세 화면을 만들지 않는다.
 * 🔒 모르는 상태를 완료나 진행으로 바꾸지 않는다. 사람이 상태를 확인하지 못했다는 사실을 본다.
 * 🔒 업무 목록은 대화와 다른 기능 플래그로 잠긴다. 따라서 셸이 열려도 목록은 닫혀 있을 수 있고,
 *    그 경우를 장애로 표시하지 않는다.
 */

import { LIFECYCLE_LABEL, dropInternalText } from '@/lib/case-labels';
import {
  hasItems,
  managerSurfaceError,
  type ManagerConversationsLoad,
} from '@/lib/manager-conversation-view';
import { isManagerCaseSummary, type ManagerBriefingItem } from '@/lib/manager-types';

export type ManagerWorkRow = {
  id: string;
  title: string;
  state: string;
  updatedAt: string;
  href: `/cases/${string}`;
  section: 'attention' | 'progress' | 'waiting' | 'closed' | 'unknown';
  guidance: string | null;
  dueAt: string | null;
  nextCheckAt: string | null;
};

export const MANAGER_WORK_SECTIONS = [
  ['attention', '사람의 판단 필요'],
  ['unknown', '상태 확인 필요'],
  ['progress', '확인·진행 중'],
  ['waiting', '준비·대기'],
  ['closed', '끝난 일과 중지 이력'],
] as const;

export function managerWorkRows(payload: unknown, briefing: readonly ManagerBriefingItem[] = []): ManagerWorkRow[] | null {
  if (!hasItems<unknown>(payload) || !payload.items.every(isManagerCaseSummary)) return null;
  const instant = (value: unknown): string | null => typeof value === 'string'
    && /(?:Z|[+-]\d{2}:\d{2})$/.test(value) && Number.isFinite(Date.parse(value)) ? value : null;
  return [...payload.items].sort((a, b) => {
    const attention = (item: typeof a) => item.user_attention === 'immediate' ? 0 : 1;
    const severity = (item: typeof a) => {
      const rank = ['critical', 'urgent', 'attention', 'normal', 'info'].indexOf(item.severity);
      return rank < 0 ? 5 : rank;
    };
    return attention(a) - attention(b) || severity(a) - severity(b) || Date.parse(b.updated_at) - Date.parse(a.updated_at);
  }).map((item) => {
    // Another store or an older briefing head must not supply this Case's decision or promise.
    const current = briefing.find((entry) => entry.case_id === item.case_id && entry.case_version === item.version && entry.store?.id === item.store_id);
    return {
    id: item.case_id,
    title: item.title,
    state: LIFECYCLE_LABEL[item.lifecycle] ?? '상태를 확인하지 못했습니다',
    updatedAt: item.updated_at,
    href: `/cases/${item.case_id}?from=work`,
    section: item.lifecycle === 'resolved' || item.lifecycle === 'cancelled' ? 'closed'
      : !Object.hasOwn(LIFECYCLE_LABEL, item.lifecycle) ? 'unknown'
      : item.user_attention === 'decision' || item.user_attention === 'immediate'
        || ['failed', 'needs_takeover', 'awaiting_approval'].includes(item.lifecycle)
        || item.execution_status === 'failed_takeover' ? 'attention'
      : item.lifecycle === 'assessing' || item.lifecycle === 'executing' ? 'progress' : 'waiting',
    guidance: current?.next_user_action ? dropInternalText(current.next_user_action.label) || null : null,
    dueAt: instant(current?.due_at),
    nextCheckAt: ['scheduled', 'overdue'].includes(current?.next_check_state ?? '') ? instant(current?.next_check_at) : null,
  } as ManagerWorkRow; });
}

/** 닫힌 목록 안내. 🔒 다시 시도하라고 말하지 않는다. */
const WORK_CLOSED_MESSAGES = {
  disabled: '업무 목록은 아직 열리지 않았어요.',
  not_configured: '업무 저장소가 아직 연결되지 않았어요.',
  forbidden: '이 역할이나 매장으로는 업무 목록을 볼 수 없어요.',
  session: '로그인이 만료되었어요. 다시 로그인해 주세요.',
} as const;

export type ManagerWorkView =
  | { kind: 'rows'; rows: ManagerWorkRow[] }
  | { kind: 'closed'; message: string }
  | { kind: 'failed' };

export function managerWorkView(load: ManagerConversationsLoad, briefing: readonly ManagerBriefingItem[] = []): ManagerWorkView {
  if (load.ok) {
    const rows = managerWorkRows(load.page, briefing);
    return rows ? { kind: 'rows', rows } : { kind: 'failed' };
  }
  const { kind } = managerSurfaceError(load.status, load.payload);
  return kind in WORK_CLOSED_MESSAGES
    ? { kind: 'closed', message: WORK_CLOSED_MESSAGES[kind as keyof typeof WORK_CLOSED_MESSAGES] }
    : { kind: 'failed' };
}
