/**
 * 직원 근태 이력·정정 신청 판정 `F3b` (`SPEC_화면_배선` §7.1).
 *
 * 백엔드 계약(2026-08-17 `app.openapi()` + 핸들러 원문):
 * - `GET /v1/attendance?storeId=<uuid>&month=YYYY-MM` → `{status, items:[<attendance_records 행>]}`
 *   🔒 `storeId` 는 **camelCase** 다. 같은 접두사의 `/v1/attendance/exceptions` 는 snake 라
 *      접두사로 추측하면 틀린다. `month` 는 **필수** — 빠지면 422.
 *   🔒 직원이면 백엔드가 `staff_id` 를 **본인으로 덮어쓴다**. 남의 id 를 명시하면 403 이다.
 *      그래서 화면은 `staffId` 를 아예 보내지 않는다.
 * - `POST /v1/attendance/corrections` (플래그 `F04_ATTENDANCE_CORRECTIONS`) — 본문은 camel.
 *   🔒 `originalAttendanceId` 는 **실재하고 그 직원 것**이어야 한다(아니면 422). 그래서
 *      정정은 근태 행에서만 시작할 수 있다 — 빈 폼에 날짜를 받는 형태는 성립하지 않는다.
 *   🔒 `proposedChange` 는 **최소 한 필드**가 있어야 한다. 빈 객체는 422.
 */

export type AttendanceStatus =
  | 'on_time'
  | 'late'
  | 'record_missing'
  | 'confirmed_absence'
  | 'sick_leave'
  | 'early_leave'
  | 'unscheduled';

const STATUSES: readonly string[] = [
  'on_time', 'late', 'record_missing', 'confirmed_absence',
  'sick_leave', 'early_leave', 'unscheduled',
];

/** `src/domain/value_objects/attendance.py` 의 주석을 그대로 옮긴다. */
const STATUS_LABEL: Record<AttendanceStatus, string> = {
  on_time: '정상',
  late: '지각',
  // 🔒 "결근"이 아니다. 사실 확인 전 **중립** 상태이고, 그걸 결근으로 그리면 직원은
  //    자기가 무단결근으로 기록됐다고 읽는다. 정정을 요청할 대상이 바로 이 상태다.
  record_missing: '기록 없음',
  confirmed_absence: '결근(확인됨)',
  sick_leave: '병가',
  early_leave: '조기 퇴근',
  unscheduled: '스케줄 외 근무',
};

export type AttendanceRow = {
  readonly id: string;
  /**
   * 🔴 이 필드가 **없었다** (PLAN_54 C6 Phase 2). 파서가 직원 한 사람을 위해 만들어져
   *    `staff_id` 를 읽지 않고 버렸는데, 같은 엔드포인트를 점주가 부르면 매장 **전원**의
   *    한 달이 온다(`list_attendance` 는 호출자가 직원일 때만 본인으로 좁힌다).
   *    누구 것인지 없는 목록은 점주에게 아무 행동도 만들어 주지 못한다.
   */
  readonly staffId: string;
  readonly workDate: string;
  readonly status: AttendanceStatus;
  readonly lateMinutes: number;
  readonly earlyMinutes: number;
  readonly workedHours: number;
  readonly plannedHours: number;
  readonly earlyLeaveReason: string | null;
};

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;
const HHMM = /^([01]\d|2[0-3]):([0-5]\d)$/;

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function finite(value: unknown): number {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0 ? value : 0;
}

/** 이번 달(KST). 서버·클라이언트 시간대가 달라도 같은 달을 본다. */
export function koreaMonth(now: Date = new Date()): string {
  return new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Asia/Seoul', year: 'numeric', month: '2-digit',
  }).format(now).slice(0, 7);
}

export function attendanceStatusLabel(status: AttendanceStatus): string {
  return STATUS_LABEL[status];
}

/**
 * `GET /api/attendance` 응답을 읽는다.
 *
 * 🔒 **모르면 `null` 이다 — 빈 배열이 아니다.** 못 읽은 것을 "이 달에 기록 없음"으로
 *    그리면 직원은 자기 근무가 기록되지 않았다고 읽고 점주에게 전화한다. 그리고 정정
 *    요청이라는 진짜 수단을 쓰지 않는다.
 *
 * 🔒 **행 하나가 이상하면 그 행만 버린다.** 전체를 `null` 로 접으면 한 행의 결함이
 *    한 달치를 통째로 감춘다.
 */
export function parseAttendanceList(value: unknown): AttendanceRow[] | null {
  const envelope = record(value);
  if (!envelope || !Array.isArray(envelope.items)) return null;

  const rows: AttendanceRow[] = [];
  for (const raw of envelope.items) {
    const item = record(raw);
    if (!item) continue;
    const id = item.id;
    const staffId = item.staff_id;
    const workDate = item.work_date;
    const status = item.status;
    if (typeof id !== 'string' || !UUID.test(id)) continue;
    // 🔒 주인 없는 행은 버린다. 남기면 점주 화면에 *"이름 없는 지각 1건"* 이 생기고,
    //    누구를 확인해야 하는지 알 수 없으니 그 줄은 아무 행동으로도 이어지지 않는다.
    if (typeof staffId !== 'string' || staffId.length === 0) continue;
    if (typeof workDate !== 'string' || !ISO_DATE.test(workDate)) continue;
    if (typeof status !== 'string' || !STATUSES.includes(status)) continue;
    rows.push({
      id,
      staffId,
      workDate,
      status: status as AttendanceStatus,
      lateMinutes: Math.floor(finite(item.late_minutes)),
      earlyMinutes: Math.floor(finite(item.early_minutes)),
      workedHours: finite(item.worked_hours),
      plannedHours: finite(item.planned_hours),
      earlyLeaveReason:
        typeof item.early_leave_reason === 'string' && item.early_leave_reason.length > 0
          ? item.early_leave_reason
          : null,
    });
  }
  rows.sort((left, right) => (left.workDate < right.workDate ? 1 : left.workDate > right.workDate ? -1 : 0));
  return rows;
}

/**
 * 점주가 **확인해야 하는** 상태. 나머지는 사실 기록이지 할 일이 아니다.
 *
 * 🔒 `unscheduled`(스케줄 외 근무)는 빠진다. 근무는 실제로 있었고 기록도 맞다 —
 *    근무표에 없었을 뿐이다. 이것까지 세면 숫자가 늘 커서 점주가 목록을 보지 않게 된다.
 * 🔒 `record_missing` 은 **결근이 아니다.** 그래도 확인 대상인 이유는 정정 요청이
 *    시작되는 자리가 정확히 그 상태이기 때문이다.
 */
const ATTENTION: ReadonlySet<AttendanceStatus> = new Set([
  'late', 'record_missing', 'confirmed_absence', 'sick_leave', 'early_leave',
]);

export type StaffAttendanceSummary = {
  readonly staffId: string;
  readonly total: number;
  readonly attention: number;
  readonly lateMinutes: number;
  readonly rows: readonly AttendanceRow[];
};

/**
 * 매장 한 달치를 **사람별로** 묶는다 (PLAN_54 C6 Phase 2).
 *
 * 🔒 확인이 필요한 사람이 위로 온다. 날짜순 한 줄로 늘어놓으면 점주는 30줄을 훑어야
 *    누가 문제인지 알 수 있고, 그러면 이 화면은 열리지 않는다.
 * ⚠️ 정렬은 **결정적**이어야 한다 — 건수가 같으면 id 순이다. 안 그러면 새로고침마다
 *    순서가 흔들려 점주가 방금 본 줄을 다시 못 찾는다.
 */
export function summarizeAttendance(
  rows: readonly AttendanceRow[],
): readonly StaffAttendanceSummary[] {
  const byStaff = new Map<string, AttendanceRow[]>();
  for (const row of rows) {
    const bucket = byStaff.get(row.staffId);
    if (bucket) bucket.push(row);
    else byStaff.set(row.staffId, [row]);
  }
  return [...byStaff.entries()]
    .map(([staffId, staffRows]) => ({
      staffId,
      total: staffRows.length,
      attention: staffRows.filter((row) => ATTENTION.has(row.status)).length,
      lateMinutes: staffRows.reduce((sum, row) => sum + row.lateMinutes, 0),
      rows: staffRows,
    }))
    .sort((left, right) =>
      right.attention - left.attention
      || right.lateMinutes - left.lateMinutes
      || (left.staffId < right.staffId ? -1 : left.staffId > right.staffId ? 1 : 0),
    );
}

function plusOneDay(date: string): string {
  return new Date(Date.parse(`${date}T00:00:00Z`) + 86_400_000).toISOString().slice(0, 10);
}

/**
 * `YYYY-MM-DD` + `HH:MM` → 한국시간 오프셋을 **명시한** ISO 문자열.
 *
 * 🔒 오프셋 없이 보내면 백엔드가 422 로 거절한다(`timestamps must include a timezone`).
 *    브라우저 로컬 시간대로 접으면 해외에서 접속한 점주·직원의 시각이 조용히 어긋난다.
 */
export function koreaTimestamp(workDate: string, time: string, nextDay = false): string | null {
  if (!ISO_DATE.test(workDate) || !HHMM.test(time)) return null;
  return `${nextDay ? plusOneDay(workDate) : workDate}T${time}:00+09:00`;
}

export type CorrectionDraft = {
  readonly actualIn: string;
  readonly actualOut: string;
  /** 🔒 야간 근무 — 퇴근이 다음 날인 경우. 자동으로 넘기지 않는다(아래 참조). */
  readonly overnight: boolean;
  readonly breakMinutes: string;
  readonly status: '' | AttendanceStatus;
  readonly reason: string;
};

export const emptyCorrectionDraft: CorrectionDraft = {
  actualIn: '', actualOut: '', overnight: false, breakMinutes: '', status: '', reason: '',
};

/**
 * 제출 전에 화면이 막아야 하는 것들. 빈 배열이면 제출 가능.
 *
 * 🔒 **백엔드 검증을 앞당기는 것이지 대신하는 것이 아니다.** 서버는 여전히 전부 다시 본다.
 *    여기서 막는 이유는 422 가 화면에 *"불러오지 못했습니다"* 로만 보이기 때문이다.
 */
export function correctionDraftIssues(draft: CorrectionDraft, workDate: string): readonly string[] {
  const issues: string[] = [];

  const reason = draft.reason.trim();
  if (reason.length === 0) issues.push('정정 사유를 적어 주세요.');
  else if (draft.reason.length > 1000) issues.push('사유는 1000자까지 쓸 수 있습니다.');

  for (const [value, label] of [[draft.actualIn, '출근'], [draft.actualOut, '퇴근']] as const) {
    if (value !== '' && !HHMM.test(value)) issues.push(`${label} 시각을 24시간 형식(예: 09:30)으로 적어 주세요.`);
  }

  if (draft.breakMinutes !== '') {
    const minutes = Number(draft.breakMinutes);
    if (!Number.isInteger(minutes) || minutes < 0 || minutes > 1440) {
      issues.push('휴게 시간은 0분에서 1440분 사이의 정수로 적어 주세요.');
    }
  }

  const changed = draft.actualIn !== ''
    || draft.actualOut !== ''
    || draft.breakMinutes !== ''
    || draft.status !== '';
  if (!changed) issues.push('무엇을 고쳐야 하는지 한 가지 이상 골라 주세요.');

  // 🔒 **자동으로 다음 날로 넘기지 않는다.** 09:00 출근 / 08:00 퇴근을 20:00 오타로
  //    보고 조용히 넘기면 23시간짜리 근무가 만들어지고, 그건 급여로 이어진다.
  //    야간 근무는 사용자가 **명시**하게 한다.
  const opening = koreaTimestamp(workDate, draft.actualIn);
  const closing = koreaTimestamp(workDate, draft.actualOut, draft.overnight);
  if (opening && closing && Date.parse(closing) <= Date.parse(opening)) {
    issues.push('퇴근이 출근보다 빠릅니다. 야간 근무라면 "퇴근은 다음 날"을 선택해 주세요.');
  }

  return issues;
}

export type CorrectionRequest = {
  readonly storeId: string;
  readonly staffId: string;
  readonly originalAttendanceId: string;
  readonly proposedChange: Record<string, unknown>;
  readonly reason: string;
  readonly evidenceRefs: readonly string[];
  readonly idempotencyKey: string;
};

/**
 * BFF(`featureMutation('attendance-correction')`)와 백엔드가 함께 받는 정확한 본문.
 *
 * 🔒 **키 이름을 화면에서 손으로 적지 않는다.** `originalAttendanceId`·`proposedChange`·
 *    `idempotencyKey` 는 전부 camel 인데, 같은 기능의 `/v1/schedules` 쪽은 snake 다.
 *    손으로 적으면 반드시 한 곳이 틀리고, 틀린 곳은 422 로만 보인다(§0 의 오류 2).
 */
export function correctionRequestBody(input: {
  draft: CorrectionDraft;
  storeId: string;
  staffId: string;
  row: AttendanceRow;
  idempotencyKey: string;
}): CorrectionRequest | null {
  const { draft, row } = input;
  if (correctionDraftIssues(draft, row.workDate).length > 0) return null;

  const change: Record<string, unknown> = {};
  const opening = koreaTimestamp(row.workDate, draft.actualIn);
  const closing = koreaTimestamp(row.workDate, draft.actualOut, draft.overnight);
  if (opening) change.actualIn = opening;
  if (closing) change.actualOut = closing;
  if (draft.breakMinutes !== '') change.breakMinutes = Number(draft.breakMinutes);
  if (draft.status !== '') change.status = draft.status;
  if (Object.keys(change).length === 0) return null;

  return {
    storeId: input.storeId,
    staffId: input.staffId,
    originalAttendanceId: row.id,
    proposedChange: change,
    reason: draft.reason.trim(),
    evidenceRefs: [],
    idempotencyKey: input.idempotencyKey,
  };
}

export type CorrectionOutcome =
  | { kind: 'ok'; message: string }
  | { kind: 'already'; message: string }
  | { kind: 'gated'; message: string }
  | { kind: 'denied'; message: string }
  | { kind: 'failed'; message: string };

/**
 * 정정 신청 응답을 사용자가 할 행동으로 번역한다 (`SPEC_화면_배선` §5.6).
 *
 * 🔒 **409 는 실패가 아니다.** 같은 근태 행에 이미 열린(`pending`·`disputed`) 정정이 있다는
 *    **사실**이다(`OperationsConflict` → `record_conflict`). 직원이 할 일은 재시도가 아니라
 *    기다리는 것이다. 그런데 BFF 의 `UPSTREAM_SAFE_ACTION` 기본 문구는 *"잠시 후 다시"* 라
 *    여기서 갈라 주지 않으면 직원은 될 때까지 다시 누른다.
 *
 * 🔒 목록 엔드포인트가 없어 **미리 잠글 수가 없다** — 그래서 이 갈래가 유일한 방어다.
 */
export function correctionOutcome(status: number, payload: unknown): CorrectionOutcome {
  if (status >= 200 && status < 300) {
    return { kind: 'ok', message: '정정 요청을 접수했습니다. 점주 확인 뒤 반영됩니다.' };
  }
  if (status === 409) {
    return {
      kind: 'already',
      message: '이 근무일에는 이미 접수된 정정 요청이 있습니다. 점주가 확인하면 결과가 반영됩니다.',
    };
  }
  const body = record(payload);
  if (status === 503 && body && Object.hasOwn(body, 'featureFlag')) {
    return { kind: 'gated', message: '근태 정정 기능이 아직 열리지 않았습니다. 점주에게 문의해 주세요.' };
  }
  if (status === 403) {
    return { kind: 'denied', message: '본인의 근태만 정정을 요청할 수 있습니다.' };
  }
  return { kind: 'failed', message: '정정 요청을 보내지 못했습니다. 입력을 확인한 뒤 다시 시도해 주세요.' };
}
