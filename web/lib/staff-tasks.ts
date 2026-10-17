import { displayTime } from '@/lib/display-date';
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
  /** 완료로 표시한 사람과 시각(P71-F022). 기록이 없으면 두 값 모두 없다. */
  readonly completedBy?: string;
  readonly completedAt?: string;
};

/**
 * 완료 기록 한 문장 (P71-F022). 요청(배정)과 수행(누가 언제 완료로 표시했나)을 구별한다.
 *
 * 🔒 완료자나 시각이 없으면 `null` 이다. 기록 도입 전의 완료에 문장을 지어 붙이지 않는다.
 *    담당자와 다른 사람이 표시했으면 '대신' 이라고 말한다.
 */
export function completionNote(input: {
  completedBy: string | null | undefined;
  completedAt: string | null | undefined;
  assigneeId: string | null | undefined;
}): string | null {
  const time = displayTime(input.completedAt);
  if (!input.completedBy || !time) return null;
  return input.completedBy === input.assigneeId
    ? `담당자가 ${time}에 완료 표시`
    : `관리자가 ${time}에 대신 완료 표시`;
}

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
    const completedBy = text(row.completed_by);
    const completedAt = text(row.completed_at);
    tasks.push({
      id, title, status, assigneeId, dueAt: text(row.due_at),
      ...(completedBy && completedAt ? { completedBy, completedAt } : {}),
    });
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

const ISO_DATE = /^[0-9]{4}-[0-9]{2}-[0-9]{2}$/;

export type StaffTaskBody = {
  readonly storeId: string;
  readonly assigneeId: string;
  readonly title: string;
  readonly dueAt: string;
};

/**
 * 업무 지시 생성 payload.
 *
 * 🔴 **`dueAt` 없이 보내면 그 지시는 직원 화면에 영원히 뜨지 않는다** (실측 2026-08-24).
 *    상류는 `(due_at AT TIME ZONE 'Asia/Seoul')::date = 오늘` 로 거르는데(`operations.py`
 *    `get_daily_operation_status`), `due_at` 이 NULL 이면 그 비교가 **NULL 이라 한 번도
 *    참이 되지 않는다.** 그런데 점주 목록과 DB 에는 멀쩡히 남으므로 세 화면 중 둘이
 *    정상으로 보인다 — 결함이 직원 쪽에서만 드러나고, 그래서 오래 안 보였다.
 *
 * 🔒 **오프셋을 명시한다.** `new Date('2026-08-24')` 는 UTC 자정이고, 그것은 서울로
 *    **8월 24일 09:00** 이다. 날짜만 적어 보내면 KST 00~09 시 구간에서 하루가 밀리는데
 *    낮에 확인하면 영원히 정상으로 보인다 — 이 레포가 여러 번 겪은 모양이다.
 *
 * 🔒 **하루의 끝으로 잡는다.** 사용자가 고른 것은 시각이 아니라 *"그날까지"* 다.
 */
export function staffTaskBody(input: {
  storeId: string;
  assigneeId: string;
  title: string;
  dueDate: string;
}): StaffTaskBody | null {
  const storeId = input.storeId.trim();
  const assigneeId = input.assigneeId.trim();
  const title = input.title.trim();
  const dueDate = input.dueDate.trim();
  if (!storeId || !assigneeId || !title || !ISO_DATE.test(dueDate)) return null;
  const dueAt = new Date(`${dueDate}T23:59:00+09:00`);
  // 🔒 정규식은 `2026-13-99` 도 통과시킨다. 형태가 아니라 **날짜인지**를 여기서 묻는다.
  if (Number.isNaN(dueAt.getTime())) return null;
  return { storeId, assigneeId, title, dueAt: dueAt.toISOString() };
}

/** 자동배정에서 고를 수 있는 마감 시각 — **서울 기준**. */
export const AUTO_ASSIGN_DUE_TIMES = ['18:00', '20:00', '22:00'] as const;

export type StaffTaskAutoAssignBody = {
  readonly storeId: string;
  readonly title: string;
  readonly dueAt: string;
};

/**
 * 자동배정 payload — **담당자를 담지 않는다** (PLAN_57 Phase 5).
 *
 * 🔒 담당자를 담으면 *"자동배정인데 사람이 고른 것"* 이 되고, 백엔드가 남기는
 *    `assignment_origin='auto'` 라는 기록이 거짓이 된다. 상류도 `extra="forbid"` 로
 *    그것을 거부한다.
 *
 * 🔴 **여기는 `staffTaskBody` 와 달리 23:59 로 잡지 않는다.** 자동배정은 *"그 시각에
 *    근무 중인 사람"* 을 고르는데, 23:59 까지 일하는 사람은 보통 없다 — 하루의 끝으로
 *    잡으면 이 기능은 **언제나 `no_candidate` 로 거절**한다. 그래서 마감 시각을
 *    실제로 받는다.
 *
 * ⚠️ `datetime-local` 을 쓰지 않는 이유: 그 값은 **브라우저의 지역 시간**이고 그것이
 *    서울이라는 보장이 없다. 날짜 + 정해진 시각으로 받아 `+09:00` 을 **명시**한다
 *    ([[timezone-boundary-defects]]).
 */
export function staffTaskAutoAssignBody(input: {
  storeId: string;
  title: string;
  dueDate: string;
  dueTime: string;
}): StaffTaskAutoAssignBody | null {
  const storeId = input.storeId.trim();
  const title = input.title.trim();
  const dueDate = input.dueDate.trim();
  const dueTime = input.dueTime.trim();
  if (!storeId || !title || !ISO_DATE.test(dueDate)) return null;
  // 🔒 시각은 **우리가 제시한 것만** 받는다. 자유 입력을 그대로 이어 붙이면
  //    `2026-08-25T25:99:00+09:00` 같은 문자열이 만들어지고, 그 실패는 상류에서 난다.
  if (!(AUTO_ASSIGN_DUE_TIMES as readonly string[]).includes(dueTime)) return null;
  const dueAt = new Date(`${dueDate}T${dueTime}:00+09:00`);
  if (Number.isNaN(dueAt.getTime())) return null;
  return { storeId, title, dueAt: dueAt.toISOString() };
}

/**
 * 자동배정을 **하지 않은 이유** → 점주가 읽는 말 (PLAN_57 Phase 5).
 *
 * 🔒 셋을 한 문장으로 뭉치지 않는다. *정책이 없다* · *점주가 껐다* · *근무자가 없다* 는
 *    점주가 해야 할 행동이 전부 다르다 — 뭉치면 화면은 세 상태에 대해 같은 말을 한다.
 *
 * 🔒 어휘의 정본은 `src/domain/services/task_auto_assignment.AutoAssignRefusal` 이고,
 *    둘이 갈리는 것은 `test_task_auto_assignment.py` 가 이 파일을 읽어 막는다 —
 *    경계를 넘는 계약은 **양쪽에 닿는 언어**에서 고정한다
 *    ([[sensor-cannot-reach-across-the-boundary]]).
 */
export const AUTO_ASSIGN_REFUSAL_COPY = {
  policy_absent: '자동배정을 위임한 적이 없습니다. 정책에서 먼저 허용해 주세요.',
  policy_forbids: '정책에서 자동배정을 금지해 두셨습니다.',
  no_candidate: '그 시각에 근무하는 사람이 없습니다. 담당을 직접 골라 주세요.',
} as const;

/** 모르는 이유는 **지어내지 않는다** — 상류가 새 이유를 만들면 여기가 먼저 비어 보인다. */
export function autoAssignRefusalCopy(reason: unknown): string {
  return typeof reason === 'string' && reason in AUTO_ASSIGN_REFUSAL_COPY
    ? AUTO_ASSIGN_REFUSAL_COPY[reason as keyof typeof AUTO_ASSIGN_REFUSAL_COPY]
    : '자동배정을 하지 못했습니다. 담당을 직접 골라 주세요.';
}
