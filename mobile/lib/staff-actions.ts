import type { OfflineActionKind } from './secure-offline-queue';

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
const DATE = /^\d{4}-(0[1-9]|1[0-2])-([0-2]\d|3[01])$/;
const CORRECTION_STATES = new Set(['pending', 'approved', 'rejected', 'withdrawn', 'disputed']);
const CORRECTION_ACTIONS = new Set(['dispute', 'withdraw']);
const VACANCY_RELATIONS = new Set(['affected_staff', 'candidate']);
const VACANCY_RESPONSES = new Set(['not_responded', 'available', 'unavailable', 'question', 'withdrawn']);
const VACANCY_ACTIONS = new Set(['submit_response', 'withdraw_response', 'submit_objection']);
const VACANCY_OPTIONS = new Set(['available', 'unavailable', 'question']);

type Json = Record<string, unknown>;

export type StaffActionRequest = {
  actionKind: Extract<
    OfflineActionKind,
    | 'vacancy_response'
    | 'vacancy_withdrawal'
    | 'vacancy_objection'
    | 'attendance_correction'
    | 'attendance_correction_dispute'
    | 'attendance_correction_withdrawal'
  >;
  idempotencyKey: string;
  purpose: string;
  path: string;
  body: Json;
};

export type AttendanceRecordView = {
  id: string;
  workDate: string;
  status: string;
  actualIn: string | null;
  actualOut: string | null;
};

export type AttendanceCorrectionView = {
  id: string;
  state: 'pending' | 'approved' | 'rejected' | 'withdrawn' | 'disputed';
  version: number;
  originalAttendanceId: string;
  originalWorkDate: string | null;
  originalStatus: string | null;
  availableActions: Array<'dispute' | 'withdraw'>;
};

export type VacancyResponse = 'available' | 'unavailable' | 'question';

export type VacancySelfView = {
  id: string;
  shiftStartAt: string;
  shiftEndAt: string;
  relations: Array<'affected_staff' | 'candidate'>;
  candidateEligible: boolean | null;
  responseState: 'not_responded' | 'available' | 'unavailable' | 'question' | 'withdrawn';
  objectionState: 'none' | 'pending' | 'reviewed';
  responseOptions: VacancyResponse[];
  availableActions: Array<'submit_response' | 'withdraw_response' | 'submit_objection'>;
};

function object(value: unknown): Json | null {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    ? value as Json
    : null;
}

function text(value: unknown): string | null {
  return typeof value === 'string' && value.length > 0 ? value : null;
}

function uuid(value: string, label: string): string {
  if (!UUID.test(value)) throw new Error(`invalid_${label}`);
  return value.toLowerCase();
}

function reason(value: string): string {
  const normalized = value.trim();
  if (normalized.length < 1 || normalized.length > 1000) throw new Error('invalid_reason');
  return normalized;
}

function iso(value: string, label: string): string {
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime()) || !/(?:z|[+-]\d\d:\d\d)$/i.test(value)) {
    throw new Error(`invalid_${label}`);
  }
  return parsed.toISOString();
}

function key(prefix: string, target: string, now: Date): string {
  if (Number.isNaN(now.getTime())) throw new Error('invalid_action_time');
  return `${prefix}:${target}:${now.getTime().toString(36)}`;
}

export function parseStaffActionUrl(url: string): {
  vacancyId: string | null;
  correctionId: string | null;
} {
  try {
    const parsed = new URL(url);
    const vacancy = parsed.searchParams.get('vacancy_id');
    const correction = parsed.searchParams.get('correction_id');
    return {
      vacancyId: vacancy && UUID.test(vacancy) ? vacancy.toLowerCase() : null,
      correctionId: correction && UUID.test(correction) ? correction.toLowerCase() : null,
    };
  } catch {
    return { vacancyId: null, correctionId: null };
  }
}

export function attendanceMonthPath(storeId: string, workDate: string): string {
  uuid(storeId, 'store_id');
  if (!DATE.test(workDate)) throw new Error('invalid_work_date');
  return `/v1/attendance?storeId=${encodeURIComponent(storeId)}&month=${workDate.slice(0, 7)}`;
}

export function projectAttendanceRecords(payload: unknown, actorId: string): AttendanceRecordView[] {
  uuid(actorId, 'actor_id');
  const root = object(payload);
  if (!root || !Array.isArray(root.items)) throw new Error('invalid_attendance_response');
  return root.items.map((value) => {
    const row = object(value);
    const id = text(row?.id);
    const staffId = text(row?.staff_id);
    const workDate = text(row?.work_date);
    const status = text(row?.status);
    if (!row || !id || !staffId || !workDate || !status || !UUID.test(id) || staffId !== actorId) {
      throw new Error('invalid_attendance_response');
    }
    const actualIn = row.actual_in === null ? null : text(row.actual_in);
    const actualOut = row.actual_out === null ? null : text(row.actual_out);
    if (actualIn === null && row.actual_in !== null && row.actual_in !== undefined) {
      throw new Error('invalid_attendance_response');
    }
    if (actualOut === null && row.actual_out !== null && row.actual_out !== undefined) {
      throw new Error('invalid_attendance_response');
    }
    return { id: id.toLowerCase(), workDate, status, actualIn, actualOut };
  });
}

export function vacancyResponseRequest(
  vacancyId: string,
  response: VacancyResponse,
  now = new Date(),
): StaffActionRequest {
  const target = uuid(vacancyId, 'vacancy_id');
  const idempotencyKey = key(`f03-response-${response}`, target, now);
  return {
    actionKind: 'vacancy_response',
    idempotencyKey,
    purpose: 'vacancy-response:v1',
    path: `/v1/vacancies/${target}/responses/me`,
    body: { response, idempotency_key: idempotencyKey },
  };
}

export function vacancySelfStatusPath(vacancyId: string): string {
  return `/v1/vacancies/${uuid(vacancyId, 'vacancy_id')}/me`;
}

export function projectVacancySelfStatus(
  payload: unknown,
  expectedVacancyId: string,
): VacancySelfView {
  const expected = uuid(expectedVacancyId, 'vacancy_id');
  const envelope = object(payload);
  const data = object(envelope?.data);
  const id = text(data?.id);
  const responseState = text(data?.response_state);
  const objectionState = text(data?.objection_state);
  const relations = data?.relations;
  const responseOptions = data?.available_response_options;
  const availableActions = envelope?.available_actions;
  if (
    !envelope
    || !data
    || id?.toLowerCase() !== expected
    || envelope.effect_capability !== 'PROPOSAL_ONLY'
    || data.external_effect_count !== 0
    || !responseState
    || !VACANCY_RESPONSES.has(responseState)
    || !['none', 'pending', 'reviewed'].includes(objectionState ?? '')
    || !Array.isArray(relations)
    || !relations.every((item) => typeof item === 'string' && VACANCY_RELATIONS.has(item))
    || !Array.isArray(responseOptions)
    || !responseOptions.every((item) => typeof item === 'string' && VACANCY_OPTIONS.has(item))
    || !Array.isArray(availableActions)
    || !availableActions.every((item) => typeof item === 'string' && VACANCY_ACTIONS.has(item))
    || (data.candidate_eligible !== null && typeof data.candidate_eligible !== 'boolean')
  ) {
    throw new Error('invalid_vacancy_self_response');
  }
  return {
    id: expected,
    shiftStartAt: iso(String(data.shift_start_at ?? ''), 'shift_start_at'),
    shiftEndAt: iso(String(data.shift_end_at ?? ''), 'shift_end_at'),
    relations: relations as VacancySelfView['relations'],
    candidateEligible: data.candidate_eligible,
    responseState: responseState as VacancySelfView['responseState'],
    objectionState: objectionState as VacancySelfView['objectionState'],
    responseOptions: responseOptions as VacancyResponse[],
    availableActions: availableActions as VacancySelfView['availableActions'],
  };
}

export function vacancyWithdrawalRequest(
  vacancyId: string,
  withdrawalReason: string,
  now = new Date(),
): StaffActionRequest {
  const target = uuid(vacancyId, 'vacancy_id');
  const idempotencyKey = key('f03-withdrawal', target, now);
  return {
    actionKind: 'vacancy_withdrawal',
    idempotencyKey,
    purpose: 'vacancy-response:v1',
    path: `/v1/vacancies/${target}/withdrawals/me`,
    body: { reason: reason(withdrawalReason), idempotency_key: idempotencyKey },
  };
}

export function vacancyObjectionRequest(
  vacancyId: string,
  objectionReason: string,
  now = new Date(),
): StaffActionRequest {
  const target = uuid(vacancyId, 'vacancy_id');
  const idempotencyKey = key('f03-objection', target, now);
  return {
    actionKind: 'vacancy_objection',
    idempotencyKey,
    purpose: 'vacancy-objection:v1',
    path: `/v1/vacancies/${target}/objections/me`,
    body: { reason: reason(objectionReason), evidence_refs: [], idempotency_key: idempotencyKey },
  };
}

export function attendanceCorrectionRequest(input: {
  storeId: string;
  actorId: string;
  attendanceId: string;
  actualIn?: string;
  actualOut?: string;
  correctionReason: string;
  now?: Date;
}): StaffActionRequest {
  const storeId = uuid(input.storeId, 'store_id');
  const actorId = uuid(input.actorId, 'actor_id');
  const attendanceId = uuid(input.attendanceId, 'attendance_id');
  const proposedChange: Json = {};
  if (input.actualIn?.trim()) proposedChange.actualIn = iso(input.actualIn.trim(), 'actual_in');
  if (input.actualOut?.trim()) proposedChange.actualOut = iso(input.actualOut.trim(), 'actual_out');
  if (Object.keys(proposedChange).length === 0) throw new Error('attendance_change_required');
  if (
    typeof proposedChange.actualIn === 'string'
    && typeof proposedChange.actualOut === 'string'
    && proposedChange.actualOut <= proposedChange.actualIn
  ) {
    throw new Error('actual_out_must_follow_actual_in');
  }
  const idempotencyKey = key('f04-correction', attendanceId, input.now ?? new Date());
  return {
    actionKind: 'attendance_correction',
    idempotencyKey,
    purpose: 'attendance-correction:v1',
    path: '/v1/attendance/corrections',
    body: {
      storeId,
      staffId: actorId,
      originalAttendanceId: attendanceId,
      proposedChange,
      reason: reason(input.correctionReason),
      evidenceRefs: [],
      idempotencyKey,
    },
  };
}

export function attendanceCorrectionStatusPath(correctionId: string): string {
  return `/v1/attendance/corrections/${uuid(correctionId, 'correction_id')}`;
}

function correctionFollowupRequest(
  action: 'dispute' | 'withdrawal',
  correctionId: string,
  version: number,
  followupReason: string,
  now: Date,
): StaffActionRequest {
  const target = uuid(correctionId, 'correction_id');
  if (!Number.isInteger(version) || version < 1) throw new Error('invalid_correction_version');
  const idempotencyKey = key(`f04-${action}`, target, now);
  return {
    actionKind: action === 'dispute'
      ? 'attendance_correction_dispute'
      : 'attendance_correction_withdrawal',
    idempotencyKey,
    purpose: 'attendance-correction:v1',
    path: `/v1/attendance/corrections/${target}/${action === 'dispute' ? 'dispute' : 'withdraw'}`,
    body: {
      expectedVersion: version,
      reason: reason(followupReason),
      ...(action === 'dispute' ? { evidenceRefs: [] } : {}),
    },
  };
}

export function attendanceCorrectionDisputeRequest(
  correctionId: string,
  version: number,
  disputeReason: string,
  now = new Date(),
): StaffActionRequest {
  return correctionFollowupRequest('dispute', correctionId, version, disputeReason, now);
}

export function attendanceCorrectionWithdrawalRequest(
  correctionId: string,
  version: number,
  withdrawalReason: string,
  now = new Date(),
): StaffActionRequest {
  return correctionFollowupRequest('withdrawal', correctionId, version, withdrawalReason, now);
}

function correctionView(
  correctionValue: unknown,
  actorId: string,
  originalValue?: unknown,
  actionsValue?: unknown,
): AttendanceCorrectionView {
  const correction = object(correctionValue);
  const original = originalValue === undefined ? null : object(originalValue);
  const id = text(correction?.id);
  const staffId = text(correction?.staff_id);
  const state = text(correction?.state);
  const originalAttendanceId = text(correction?.original_attendance_id);
  const version = correction?.version;
  if (
    !correction
    || !id
    || !UUID.test(id)
    || staffId !== actorId
    || !state
    || !CORRECTION_STATES.has(state)
    || !originalAttendanceId
    || !UUID.test(originalAttendanceId)
    || !Number.isInteger(version)
    || Number(version) < 1
  ) {
    throw new Error('invalid_correction_response');
  }
  const availableActions = actionsValue === undefined
    ? (state === 'pending' && correction.requested_by === actorId ? ['withdraw' as const] : [])
    : Array.isArray(actionsValue) && actionsValue.every(
      (item) => typeof item === 'string' && CORRECTION_ACTIONS.has(item),
    )
      ? actionsValue as Array<'dispute' | 'withdraw'>
      : (() => { throw new Error('invalid_correction_response'); })();
  return {
    id: id.toLowerCase(),
    state: state as AttendanceCorrectionView['state'],
    version: Number(version),
    originalAttendanceId: originalAttendanceId.toLowerCase(),
    originalWorkDate: text(original?.work_date),
    originalStatus: text(original?.status),
    availableActions,
  };
}

export function projectCreatedCorrection(
  payload: unknown,
  actorId: string,
): AttendanceCorrectionView {
  uuid(actorId, 'actor_id');
  return correctionView(payload, actorId);
}

export function projectCorrectionDetail(
  payload: unknown,
  actorId: string,
): AttendanceCorrectionView {
  uuid(actorId, 'actor_id');
  const envelope = object(payload);
  const data = object(envelope?.data);
  if (!envelope || !data) throw new Error('invalid_correction_response');
  return correctionView(data.correction, actorId, data.original_record, envelope.available_actions);
}
