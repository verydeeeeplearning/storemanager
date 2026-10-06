export type ParticipantShift = {
  readonly assignmentId: string;
  readonly startAt: string;
  readonly endAt: string;
  readonly breakMinutes: number;
  readonly role: string | null;
};
export type ScheduleAcknowledgementReceipt = {
  readonly receiptId: string;
  readonly confirmationId: string;
  readonly cycleId: string;
  readonly storeId: string;
  readonly draftVersion: number;
  readonly contentSha256: string;
  readonly acknowledgedAt: string;
};
export type ParticipantPublication = {
  readonly confirmationId: string;
  readonly cycleId: string;
  readonly storeId: string;
  readonly weekStart: string;
  readonly draftVersion: number;
  readonly contentSha256: string;
  readonly ownShifts: readonly ParticipantShift[];
  readonly acknowledgement: ScheduleAcknowledgementReceipt | null;
};
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
const HASH = /^[0-9a-f]{64}$/;
const object = (value: unknown): Record<string, unknown> | null =>
  typeof value === 'object' && value !== null && !Array.isArray(value)
    ? value as Record<string, unknown> : null;
const uuid = (value: unknown): value is string => typeof value === 'string' && UUID.test(value);
const hash = (value: unknown): value is string => typeof value === 'string' && HASH.test(value);
const positive = (value: unknown): value is number => typeof value === 'number' && Number.isSafeInteger(value) && value > 0;
const instant = (value: unknown): value is string => typeof value === 'string'
  && /(Z|[+-]\d{2}:\d{2})$/.test(value) && Number.isFinite(Date.parse(value));

export function parseScheduleAcknowledgement(
  value: unknown, target: Omit<ParticipantPublication, 'ownShifts' | 'weekStart' | 'acknowledgement'>,
): ScheduleAcknowledgementReceipt | null {
  const row = object(value);
  if (!row || !uuid(row.receipt_id) || row.confirmation_id !== target.confirmationId
    || row.cycle_id !== target.cycleId || row.store_id !== target.storeId
    || row.draft_version !== target.draftVersion || row.content_sha256 !== target.contentSha256
    || !instant(row.acknowledged_at)) return null;
  return {
    receiptId: row.receipt_id, confirmationId: target.confirmationId, cycleId: target.cycleId,
    storeId: target.storeId, draftVersion: target.draftVersion,
    contentSha256: target.contentSha256, acknowledgedAt: row.acknowledged_at,
  };
}

export function parseParticipantPublications(value: unknown, storeId: string): readonly ParticipantPublication[] | null {
  const page = object(value);
  if (!page || !Array.isArray(page.items)) return null;
  const result: ParticipantPublication[] = [];
  const seen = new Set<string>();
  for (const raw of page.items) {
    const row = object(raw);
    if (!row || !uuid(row.confirmation_id) || !uuid(row.cycle_id) || row.store_id !== storeId
      || !positive(row.draft_version) || !hash(row.content_sha256)
      || typeof row.week_start !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(row.week_start)
      || !Number.isFinite(Date.parse(`${row.week_start}T00:00:00Z`))
      || !Array.isArray(row.own_shifts) || seen.has(row.confirmation_id)) return null;
    seen.add(row.confirmation_id);
    const shifts: ParticipantShift[] = [];
    const assignments = new Set<string>();
    for (const rawShift of row.own_shifts) {
      const shift = object(rawShift);
      if (!shift || typeof shift.assignment_id !== 'string' || !shift.assignment_id.trim()
        || assignments.has(shift.assignment_id) || !instant(shift.start_at) || !instant(shift.end_at)
        || Date.parse(shift.start_at) >= Date.parse(shift.end_at)
        || typeof shift.break_minutes !== 'number' || !Number.isSafeInteger(shift.break_minutes)
        || shift.break_minutes < 0 || !(shift.role === null || typeof shift.role === 'string')) return null;
      assignments.add(shift.assignment_id);
      shifts.push({ assignmentId: shift.assignment_id, startAt: shift.start_at, endAt: shift.end_at,
        breakMinutes: shift.break_minutes, role: shift.role });
    }
    const target = { confirmationId: row.confirmation_id, cycleId: row.cycle_id, storeId,
      weekStart: row.week_start, draftVersion: row.draft_version, contentSha256: row.content_sha256,
      ownShifts: shifts };
    const acknowledgement = row.acknowledgement === null ? null
      : parseScheduleAcknowledgement(row.acknowledgement, target);
    if (row.acknowledgement !== null && !acknowledgement) return null;
    result.push({ ...target, acknowledgement });
  }
  return result;
}
