import { seoulDate } from '@/lib/business-date';

/** Calendar arithmetic uses UTC civil dates; shift instants always use the store's KST date. */
export function scheduleMonth(month: string) {
  const [year, index] = month.split('-').map(Number);
  const first = new Date(Date.UTC(year, index - 1, 1));
  const last = new Date(Date.UTC(year, index, 0));
  const prefix = (first.getUTCDay() + 6) % 7;
  const length = last.getUTCDate();
  const cells = Array.from({ length: Math.ceil((prefix + length) / 7) * 7 }, (_, offset) => {
    const day = offset - prefix + 1;
    return day > 0 && day <= length ? `${month}-${String(day).padStart(2, '0')}` : null;
  });
  return { from: `${month}-01`, to: `${month}-${length}`, cells, label: `${year}년 ${index}월` };
}

export function moveScheduleMonth(month: string, delta: number): string {
  const [year, index] = month.split('-').map(Number);
  const moved = new Date(Date.UTC(year, index - 1 + delta, 1));
  return moved.toISOString().slice(0, 7);
}

export function scheduleDay(instant: string): string | null {
  const date = new Date(instant);
  return Number.isNaN(date.valueOf()) ? null : seoulDate(date);
}
