/**
 * 점주가 요일별 시간대에 정하는 필요 인원 (P71-F018).
 *
 * 🔒 부족 구간은 서버가 이 값으로 계산한다. 이 화면은 값을 보내고 서버가 돌려준 값만 그린다.
 *    읽기에 실패하면 '필요 인원 없음'으로 그리지 않는다.
 */

export type DemandSlotView = {
  readonly weekday: number;
  readonly startMinute: number;
  readonly endMinute: number;
  readonly required: number;
};

export type StaffingDemandView = {
  readonly version: number;
  readonly slots: readonly DemandSlotView[];
};

export const WEEKDAY_NAME: Readonly<Record<number, string>> = {
  1: '월', 2: '화', 3: '수', 4: '목', 5: '금', 6: '토', 7: '일',
};

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

export function parseStaffingDemand(payload: unknown): StaffingDemandView | null {
  const body = record(payload);
  if (!body || !Number.isInteger(body.version) || !Array.isArray(body.slots)) return null;
  const slots: DemandSlotView[] = [];
  for (const raw of body.slots) {
    const row = record(raw);
    if (
      !row ||
      !Number.isInteger(row.weekday) ||
      !Number.isInteger(row.start_minute) ||
      !Number.isInteger(row.end_minute) ||
      !Number.isInteger(row.required)
    ) {
      return null;
    }
    slots.push({
      weekday: row.weekday as number,
      startMinute: row.start_minute as number,
      endMinute: row.end_minute as number,
      required: row.required as number,
    });
  }
  return { version: body.version as number, slots };
}

/** 'HH:MM' 문자열을 0시부터의 분으로 바꾼다. 24:00은 하루의 끝으로 받는다. */
export function minutesFromClock(value: string): number | null {
  const match = /^(\d{2}):(\d{2})$/.exec(value);
  if (!match) return null;
  const minutes = Number(match[1]) * 60 + Number(match[2]);
  return Number(match[2]) < 60 && minutes <= 1440 ? minutes : null;
}

export function clockFromMinutes(minutes: number): string {
  const hour = String(Math.floor(minutes / 60)).padStart(2, '0');
  const minute = String(minutes % 60).padStart(2, '0');
  return `${hour}:${minute}`;
}

/** 서버 검증과 같은 규칙으로 저장 전에 사용자가 고칠 수 있는 문제를 알려준다. 없으면 null. */
export function demandProblem(slots: readonly DemandSlotView[]): string | null {
  if (slots.length === 0) return '시간대를 하나 이상 입력해 주세요.';
  for (const slot of slots) {
    if (!(slot.startMinute >= 0 && slot.startMinute < slot.endMinute && slot.endMinute <= 1440)) {
      return '시작 시각이 종료 시각보다 앞이어야 합니다.';
    }
    if (!(Number.isInteger(slot.required) && slot.required >= 1 && slot.required <= 100)) {
      return '필요 인원은 1명 이상 100명 이하로 입력해 주세요.';
    }
  }
  const ordered = [...slots].sort((a, b) => a.weekday - b.weekday || a.startMinute - b.startMinute);
  for (let index = 1; index < ordered.length; index += 1) {
    const previous = ordered[index - 1];
    const current = ordered[index];
    if (previous.weekday === current.weekday && current.startMinute < previous.endMinute) {
      return '같은 요일의 시간대끼리 겹칠 수 없습니다.';
    }
  }
  return null;
}

export function demandBody(input: {
  storeId: string;
  expectedVersion: number;
  slots: readonly DemandSlotView[];
  idempotencyKey: string;
}) {
  return {
    store_id: input.storeId,
    expected_version: input.expectedVersion,
    idempotency_key: input.idempotencyKey,
    slots: input.slots.map((slot) => ({
      weekday: slot.weekday,
      start_minute: slot.startMinute,
      end_minute: slot.endMinute,
      required: slot.required,
    })),
  };
}
