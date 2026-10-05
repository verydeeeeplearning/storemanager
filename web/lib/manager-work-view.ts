/**
 * '맡긴 일' 목록 (PLAN68 U02 · M1).
 *
 * 🔒 업무 상세는 기존 `/cases/[caseId]` 가 정본 경로다. 새 상세 화면을 만들지 않는다.
 * 🔒 모르는 상태를 완료나 진행으로 바꾸지 않는다. 사람이 상태를 확인하지 못했다는 사실을 본다.
 * 🔒 업무 목록은 대화와 다른 기능 플래그로 잠긴다. 따라서 셸이 열려도 목록은 닫혀 있을 수 있고,
 *    그 경우를 장애로 표시하지 않는다.
 */

import { LIFECYCLE_LABEL } from '@/lib/case-labels';
import {
  hasItems,
  managerSurfaceError,
  type ManagerConversationsLoad,
} from '@/lib/manager-conversation-view';
import { isManagerCaseSummary } from '@/lib/manager-types';

export type ManagerWorkRow = {
  id: string;
  title: string;
  state: string;
  updatedAt: string;
  href: `/cases/${string}`;
};

export function managerWorkRows(payload: unknown): ManagerWorkRow[] | null {
  if (!hasItems<unknown>(payload) || !payload.items.every(isManagerCaseSummary)) return null;
  return payload.items.map((item) => ({
    id: item.case_id,
    title: item.title,
    state: LIFECYCLE_LABEL[item.lifecycle] ?? '상태를 확인하지 못했습니다',
    updatedAt: item.updated_at,
    href: `/cases/${item.case_id}?from=work`,
  }));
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

export function managerWorkView(load: ManagerConversationsLoad): ManagerWorkView {
  if (load.ok) {
    const rows = managerWorkRows(load.page);
    return rows ? { kind: 'rows', rows } : { kind: 'failed' };
  }
  const { kind } = managerSurfaceError(load.status, load.payload);
  return kind in WORK_CLOSED_MESSAGES
    ? { kind: 'closed', message: WORK_CLOSED_MESSAGES[kind as keyof typeof WORK_CLOSED_MESSAGES] }
    : { kind: 'failed' };
}
