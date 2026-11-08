/**
 * F04 근태 예외/정정 표면 파서 (PLAN_40C §4.4·§4.7).
 * upstream FeatureEnvelopeDTO(`/v1/attendance/exceptions`·`/v1/attendance/corrections/{id}`)와
 * 결정 응답(AttendanceCorrectionDTO)을 방어적으로 파싱한다. 정직성 가드:
 *  - normal_records_folded=true·employee_fault_inference=false 아니면 렌더 거부
 *  - original_record_mutated=false·external_effect=false 아니면 렌더 거부
 * 파싱 실패 = null → 화면은 숫자를 지어내지 않고 비가용으로 떨어진다.
 */

function record(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function array(value: unknown): Record<string, unknown>[] | null {
  return Array.isArray(value) && value.every(record) ? value : null;
}

function string(value: unknown): string | null {
  return typeof value === 'string' ? value : null;
}

function integer(value: unknown): number | null {
  return typeof value === 'number' && Number.isInteger(value) ? value : null;
}

export type AttendanceExceptionItem = {
  recordRef: string;
  workDate: string;
  staffId: string;
  type: string;
  factLine: string;
  payrollImpact: boolean;
  correction: { id: string; state: string; version: number; approvalContract: 'A2' } | null;
  /**
   * 확정 근무는 끝났는데 출퇴근 기록이 전혀 없는 날의 후보이면 그 근거 코드(P71-F020).
   * 기록 행이 있는 예외는 `null` 이다. 후보는 원본 기록 행이 없어 정정 요청이 이어지지 않는다.
   */
  candidateBasis?: string | null;
  /** 후보의 확정 근무 id. 기록을 여는 요청에 이 값만 싣는다. 기록 행이 있는 예외는 `null`. */
  shiftId?: string | null;
  /** 퇴근을 누르지 않은 출근 세션 후보의 세션 id. 닫는 요청의 경로에만 쓴다. */
  sessionId?: string | null;
  /** 세션 후보의 출근 시각(서버 값). */
  actualIn?: string | null;
  /** 점주가 직접 입력했거나 닫은 기록이면 그 출처. 직원이 찍은 기록은 `null`. */
  provenance?: { kind: 'direct_input' | 'forgotten_clock_out'; enteredBy: string; reason: string | null } | null;
};

export type AttendanceExceptionsView = {
  exceptions: AttendanceExceptionItem[];
  normalHiddenCount: number;
  /** 기간 안에서 점주가 직접 입력하거나 닫은 근태 기록 수. 서버가 없으면 `null`. */
  managerEnteredCount: number | null;
};

/** deterministic_basis → 사실 서술 + 확인 요청 (확정·과실 표현 금지, PLAN_40C §4.4). */
function factLine(
  type: string,
  basis: Record<string, unknown>,
  candidateBasis: string | null = null,
): string {
  const late = integer(basis.late_minutes) ?? 0;
  const early = integer(basis.early_minutes) ?? 0;
  if (type === 'late' && late > 0) return `예정보다 ${late}분 늦게 기록됐어요 · 확인이 필요해요`;
  if (type === 'early' && early > 0) return `예정보다 ${early}분 일찍 종료로 기록됐어요 · 확인이 필요해요`;
  if (type === 'missing_in_or_record' && candidateBasis === 'committed_shift_without_record') {
    // 결근이라고 쓰지 않는다. 근무 일정만 있고 기록이 없다는 사실과 확인 요청이다.
    return '확정 근무가 있었는데 출퇴근 기록이 없어요 · 사실 확인이 필요해요';
  }
  if (type === 'clock_out_missing') {
    // 무단 이탈로 쓰지 않는다. 출근만 있고 퇴근이 없다는 사실과 입력 요청이다.
    return '출근만 기록되고 퇴근이 없어요 · 퇴근 시각을 입력해 닫아 주세요';
  }
  if (type === 'missing_in_or_record') return '출퇴근 기록이 없어요 · 사실 확인이 필요해요';
  if (type === 'confirmed_absence') return '사람 확인을 거친 결근 기록이에요';
  if (type === 'sick_leave') return '병가로 기록돼 있어요';
  return '예정과 기록이 달라요 · 확인이 필요해요';
}

export function parseAttendanceExceptions(value: unknown): AttendanceExceptionsView | null {
  if (!record(value) || !record(value.data)) return null;
  const data = value.data;
  // 정직성 가드: 정상 접힘·과실 미추정이 아니면 이 표면을 렌더하지 않는다.
  if (data.normal_records_folded !== true || data.employee_fault_inference !== false) return null;
  const rows = array(data.exceptions);
  const hidden = integer(data.normal_hidden_count);
  if (!rows || hidden === null) return null;
  const exceptions: AttendanceExceptionItem[] = [];
  for (const row of rows) {
    const recordRef = string(row.record_ref);
    const workDate = string(row.work_date);
    const staffId = string(row.staff_id);
    const type = string(row.type);
    if (!recordRef || !workDate || !staffId || !type || row.employee_fault_confirmed !== false) {
      return null;
    }
    let correction: AttendanceExceptionItem['correction'] = null;
    if (row.correction !== null) {
      if (!record(row.correction)) return null;
      const id = string(row.correction.id);
      const state = string(row.correction.state);
      const version = integer(row.correction.version);
      if (!id || !state || version === null || row.correction.approval_contract !== 'A2') return null;
      correction = { id, state, version, approvalContract: 'A2' };
    }
    const candidateBasis = string(row.candidate_basis);
    const shiftRef = string(row.shift_ref);
    const sessionRef = string(row.session_ref);
    const sessionId =
      candidateBasis === 'clock_session_without_clock_out' && sessionRef?.startsWith('state:work_sessions:')
        ? sessionRef.slice('state:work_sessions:'.length)
        : null;
    let provenance: AttendanceExceptionItem['provenance'] = null;
    if (row.entry_provenance !== null && row.entry_provenance !== undefined) {
      if (!record(row.entry_provenance)) return null;
      const kind = string(row.entry_provenance.kind);
      const enteredBy = string(row.entry_provenance.entered_by);
      if ((kind !== 'direct_input' && kind !== 'forgotten_clock_out') || !enteredBy) return null;
      provenance = { kind, enteredBy, reason: string(row.entry_provenance.reason) };
    }
    const shiftId =
      candidateBasis !== null && shiftRef?.startsWith('state:shifts:')
        ? shiftRef.slice('state:shifts:'.length)
        : null;
    exceptions.push({
      recordRef,
      workDate,
      staffId,
      type,
      factLine: factLine(
        type,
        record(row.deterministic_basis) ? row.deterministic_basis : {},
        candidateBasis,
      ),
      payrollImpact: row.payroll_impact === true,
      correction,
      candidateBasis,
      shiftId,
      sessionId,
      actualIn: string(row.actual_in),
      provenance,
    });
  }
  return { exceptions, normalHiddenCount: hidden, managerEnteredCount: integer(data.manager_entered_count) };
}

export type CorrectionEventItem = {
  sequence: number;
  eventType: string;
  resultingState: string;
  reason: string;
};

export type CorrectionView = {
  id: string;
  staffId: string;
  state: string;
  version: number;
  previewHash: string;
  reason: string;
  proposedChange: Record<string, unknown>;
  originalRecord: Record<string, unknown>;
  completionLanguage: string;
  actions: string[];
  events: CorrectionEventItem[];
};

export function parseCorrection(value: unknown): CorrectionView | null {
  if (!record(value) || !record(value.data)) return null;
  const data = value.data;
  // 정직성 가드: 원본 불변·외부 효과 0이 계약이다 — 아니면 렌더 거부.
  if (data.original_record_mutated !== false || data.external_effect !== false) return null;
  if (!record(data.correction) || !record(data.original_record)) return null;
  const correction = data.correction;
  const id = string(correction.id);
  const staffId = string(correction.staff_id);
  const state = string(correction.state);
  const version = integer(correction.version);
  const previewHash = string(correction.preview_hash);
  const reason = string(correction.reason);
  const events = array(correction.events);
  const completionLanguage = string(data.completion_language);
  if (
    !id || !staffId || !state || version === null || !previewHash || !reason || !events
    || !completionLanguage || correction.approval_contract !== 'A2'
    || !record(correction.proposed_change)
  ) return null;
  const projected: CorrectionEventItem[] = [];
  for (const row of events) {
    const sequence = integer(row.sequence);
    const eventType = string(row.event_type);
    const resultingState = string(row.resulting_state);
    const eventReason = string(row.reason);
    if (sequence === null || !eventType || !resultingState || eventReason === null) return null;
    projected.push({ sequence, eventType, resultingState, reason: eventReason });
  }
  const actions = Array.isArray(value.available_actions)
    ? value.available_actions.filter((item): item is string => typeof item === 'string')
    : [];
  return {
    id,
    staffId,
    state,
    version,
    previewHash,
    reason,
    proposedChange: correction.proposed_change,
    originalRecord: data.original_record,
    completionLanguage,
    actions,
    events: projected,
  };
}

export type DecisionResult = { id: string; state: string; version: number; eventCount: number };

export function parseDecisionResult(value: unknown): DecisionResult | null {
  if (!record(value)) return null;
  const id = string(value.id);
  const state = string(value.state);
  const version = integer(value.version);
  const events = array(value.events);
  if (!id || !state || version === null || !events) return null;
  return { id, state, version, eventCount: events.length };
}
