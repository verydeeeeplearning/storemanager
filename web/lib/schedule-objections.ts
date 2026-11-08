/**
 * 공개된 근무표에 대한 직원 이견과 점주 답변 (P71-F022).
 *
 * 🔒 이견은 근무표를 바꾸지 않는다. 점주 답변도 변경 확정이 아니다. 실제 변경은 변경 초안과
 *    승인 절차를 따른다. 이 화면은 그 사실을 문구로 말하고, 서버가 준 상태만 그린다.
 */

export type ObjectionResponse = {
  readonly responseId: string;
  readonly outcome: 'noted_no_change' | 'revision_planned';
  readonly note: string;
  readonly createdAt: string;
};

export type ScheduleObjectionView = {
  readonly objectionId: string;
  readonly confirmationId: string;
  readonly cycleId: string;
  readonly staffId: string;
  readonly assignmentId: string | null;
  readonly reason: string;
  readonly draftVersion: number;
  readonly createdAt: string;
  readonly current: boolean;
  readonly state: 'open' | 'answered';
  readonly response: ObjectionResponse | null;
};

export const OBJECTION_OUTCOME_LABEL: Record<ObjectionResponse['outcome'], string> = {
  noted_no_change: '확인했고 근무표는 그대로 둡니다',
  revision_planned: '확인했고 변경 초안을 만들 예정입니다',
};

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function parseResponse(value: unknown): ObjectionResponse | null | undefined {
  if (value === null || value === undefined) return null;
  const row = record(value);
  if (
    !row ||
    typeof row.response_id !== 'string' ||
    (row.outcome !== 'noted_no_change' && row.outcome !== 'revision_planned') ||
    typeof row.note !== 'string' ||
    typeof row.created_at !== 'string'
  ) {
    return undefined;
  }
  return {
    responseId: row.response_id,
    outcome: row.outcome,
    note: row.note,
    createdAt: row.created_at,
  };
}

export function parseObjection(value: unknown): ScheduleObjectionView | null {
  const row = record(value);
  if (
    !row ||
    typeof row.objection_id !== 'string' ||
    typeof row.confirmation_id !== 'string' ||
    typeof row.cycle_id !== 'string' ||
    typeof row.staff_id !== 'string' ||
    typeof row.reason !== 'string' ||
    !Number.isInteger(row.draft_version) ||
    typeof row.created_at !== 'string' ||
    typeof row.current !== 'boolean' ||
    (row.state !== 'open' && row.state !== 'answered')
  ) {
    return null;
  }
  const response = parseResponse(row.response);
  if (response === undefined) return null;
  // 상태와 답변이 어긋나면 그리지 않는다. 답한 것처럼 보이는 미답변을 만들지 않기 위해서다.
  if ((row.state === 'answered') !== (response !== null)) return null;
  return {
    objectionId: row.objection_id,
    confirmationId: row.confirmation_id,
    cycleId: row.cycle_id,
    staffId: row.staff_id,
    assignmentId: typeof row.assignment_id === 'string' ? row.assignment_id : null,
    reason: row.reason,
    draftVersion: row.draft_version as number,
    createdAt: row.created_at,
    current: row.current,
    state: row.state,
    response,
  };
}

export function parseObjections(payload: unknown): readonly ScheduleObjectionView[] | null {
  const body = record(payload);
  if (!body || !Array.isArray(body.items)) return null;
  const items: ScheduleObjectionView[] = [];
  for (const raw of body.items) {
    const parsed = parseObjection(raw);
    if (!parsed) return null;
    items.push(parsed);
  }
  return items;
}
