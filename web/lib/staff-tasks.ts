import { ROLE_LABEL } from '@/lib/role-label';

/**
 * 업무 지시 어휘·파싱 (PLAN_54 C5 Phase 6).
 *
 * ## 🔴 무엇이 있었나 (실측 2026-08-23)
 *
 * 상류에 `POST`·`GET`·`PATCH /v1/staff-tasks` 세 라우트가 **다 있었는데** 웹 소비자가
 * 0건이었다. 그런데 알림 설정에는 이 항목이 이미 있고 사용자가 켤 수 있다:
 *
 *     { key: 'task_assigned', label: '업무 지시', why: '새 업무가 배정되면 알려 드립니다.' }
 *
 * **켤 수는 있는데 배정할 자리가 없었다.** 켠 사람에게는 영원히 아무것도 오지 않고,
 * 그것은 오류가 아니라 무신호라 고장으로 보이지도 않는다.
 *
 * 🔒 **의존이 없어야 한다.** 이 파일은 클라이언트 컴포넌트가 읽는다 — `next/headers` 를
 *    끌고 오는 파일에서 상수 하나만 가져와도 번들이 오염돼 페이지가 500 이 된다(실측
 *    2026-08-23, `role-label.ts` 가 그 이유로 갈라져 나왔다).
 */

/** 상류 `StaffTaskStatusBody.status` 의 세 값. 정본은 백엔드이고 여기는 번역이다. */
export const TASK_STATUS_LABEL: Record<string, string> = {
  todo: '대기',
  in_progress: '진행 중',
  done: '완료',
};

export function taskStatusLabel(value: string): string {
  return TASK_STATUS_LABEL[value] ?? value;
}

export type StaffTask = {
  readonly id: string;
  readonly title: string;
  readonly status: string;
  readonly assigneeId: string;
  readonly dueAt: string | null;
};

export type AssignableMember = {
  readonly assigneeId: string;
  readonly name: string | null;
  readonly role: string;
  readonly isSelf: boolean;
};

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function text(value: unknown): string | null {
  return typeof value === 'string' && value.length > 0 ? value : null;
}

/**
 * 목록 봉투 → 업무들.
 *
 * 🔒 **못 읽은 것과 빈 목록을 구별한다.** 실패를 `[]` 로 접으면 화면이 *"지시한 업무가
 *    없습니다"* 라고 말하는데, 그것은 정반대 결론이다.
 */
export function parseTaskList(payload: unknown): StaffTask[] | null {
  const items = record(payload)?.items;
  if (!Array.isArray(items)) return null;
  const tasks: StaffTask[] = [];
  for (const raw of items) {
    const row = record(raw);
    const id = text(row?.id);
    const title = text(row?.title);
    const status = text(row?.status);
    const assigneeId = text(row?.assignee_id);
    // 그릴 수 없는 한 줄이 목록 전체를 삼키지 않는다.
    if (!row || !id || !title || !status || !assigneeId) continue;
    tasks.push({ id, title, status, assigneeId, dueAt: text(row.due_at) });
  }
  return tasks;
}

export function parseAssignableMembers(payload: unknown): AssignableMember[] | null {
  const items = record(payload)?.items;
  if (!Array.isArray(items)) return null;
  const members: AssignableMember[] = [];
  for (const raw of items) {
    const row = record(raw);
    const assigneeId = text(row?.assignee_id);
    const role = text(row?.role);
    if (!row || !assigneeId || !role) continue;
    members.push({ assigneeId, name: text(row.name), role, isSelf: row.is_self === true });
  }
  return members;
}

/**
 * 사람을 화면에 부르는 말.
 *
 * 🔒 **인증 id 를 그대로 쓰지 않는다.** `assignee_id` 는 내부 주체 식별자다 — 화면에
 *    뜨면 은어가 새는 것이고, 사용자는 그것이 누구인지 알 수 없다.
 *
 * ⚠️ 이름은 **초대 수락**이 만든 `staff` 행에서 온다. 점주는 그 경로로 들어오지 않아
 *    이름이 없다. 그 자리를 역할 배지로 메우면 선택지에 *"ADMIN · 본사"* 가 사람 이름처럼
 *    뜨므로, 자기 자신이면 **"나"** 라고 부른다(서버가 `is_self` 로 판정해 준다).
 *    남이면서 이름도 없는 경우에만 역할로 떨어진다 — 지어내지는 않는다.
 */
export function memberLabel(member: AssignableMember): string {
  if (member.name) return member.name;
  if (member.isSelf) return '나';
  return ROLE_LABEL[member.role] ?? member.role;
}

/**
 * 다음 단계. 끝난 업무에는 다음이 없다.
 *
 * 🔒 백엔드가 거부할 행동에 버튼을 달지 않는다 — 누른 사람이 100% 실패한다.
 */
export function nextStatus(status: string): string | null {
  if (status === 'todo') return 'in_progress';
  if (status === 'in_progress') return 'done';
  return null;
}

/** 목록을 세는 말. 🔒 "0건 남음" 과 "아직 지시가 없음" 은 다른 사실이다. */
export function remainingTaskLabel(tasks: readonly StaffTask[]): string {
  if (tasks.length === 0) return '지시한 업무 없음';
  const open = tasks.filter((task) => task.status !== 'done').length;
  return open === 0 ? `${tasks.length}건 모두 완료` : `${tasks.length}건 중 ${open}건 진행 중`;
}
