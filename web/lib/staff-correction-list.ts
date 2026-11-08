/**
 * 직원 본인의 정정 요청 목록 (P71-F020).
 *
 * 🔒 이 목록은 서버가 본인 것만 돌려준다. 읽지 못했을 때는 '요청 없음'으로 그리지 않는다. 이미
 *    접수된 요청이 있는데 없다고 보이면 같은 정정을 다시 요청하게 된다.
 */

export type StaffCorrectionState = 'pending' | 'approved' | 'rejected' | 'withdrawn' | 'disputed';

export type StaffCorrectionView = {
  readonly id: string;
  readonly workDate: string;
  readonly state: StaffCorrectionState;
  readonly version: number;
  readonly reason: string;
  readonly createdAt: string;
};

export const STAFF_CORRECTION_STATE_LABEL: Record<StaffCorrectionState, string> = {
  pending: '점주 확인을 기다리고 있어요',
  approved: '점주가 승인해 기록에 반영됐어요',
  rejected: '점주가 반려했어요',
  withdrawn: '요청을 철회했어요',
  disputed: '이의를 제기해 다시 검토 중이에요',
};

const STATES: readonly string[] = ['pending', 'approved', 'rejected', 'withdrawn', 'disputed'];

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

export function parseStaffCorrections(payload: unknown): readonly StaffCorrectionView[] | null {
  const body = record(payload);
  if (!body || !Array.isArray(body.items)) return null;
  const items: StaffCorrectionView[] = [];
  for (const raw of body.items) {
    const row = record(raw);
    if (
      !row ||
      typeof row.id !== 'string' ||
      typeof row.work_date !== 'string' ||
      typeof row.state !== 'string' ||
      !STATES.includes(row.state) ||
      !Number.isInteger(row.version) ||
      typeof row.reason !== 'string' ||
      typeof row.created_at !== 'string'
    ) {
      return null;
    }
    items.push({
      id: row.id,
      workDate: row.work_date,
      state: row.state as StaffCorrectionState,
      version: row.version as number,
      reason: row.reason,
      createdAt: row.created_at,
    });
  }
  return items;
}

/** 같은 근무일의 요청 중 가장 최근 것. 서버가 최신순으로 주므로 먼저 나온 것이다. */
export function latestByWorkDate(
  items: readonly StaffCorrectionView[],
): ReadonlyMap<string, StaffCorrectionView> {
  const latest = new Map<string, StaffCorrectionView>();
  for (const item of items) if (!latest.has(item.workDate)) latest.set(item.workDate, item);
  return latest;
}

/** 열린 요청(확인 대기, 이의 제기)이 있으면 같은 근무일에 새 요청을 받지 않는다. */
export function hasOpenCorrection(item: StaffCorrectionView | undefined): boolean {
  return item !== undefined && (item.state === 'pending' || item.state === 'disputed');
}
