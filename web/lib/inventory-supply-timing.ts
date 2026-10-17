import { displayDate } from './display-date';

/** A saved order's period and delivery assumptions stay with that revision. */
export function inventorySupplyTimingLines(value: unknown, unit: string): { label: string; value: string }[] {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return [];
  const timing = value as Record<string, unknown>;
  const start = typeof timing.period_start === 'string' ? displayDate(timing.period_start) : null;
  const end = typeof timing.period_end_exclusive === 'string' ? displayDate(timing.period_end_exclusive) : null;
  const lines: { label: string; value: string }[] = [];
  if (start && end) lines.push({
    label: '발주 계산 기간', value: `${start}부터 ${end} 전까지 (한국 시각)`,
  });
  for (const [key, label] of [
    ['confirmed_in_period_quantity', '이번 기간의 수락 미입고'],
    ['scheduled_before_period_quantity', '이번 기간 전에 올 예정인 물량'],
    ['scheduled_after_period_quantity', '이번 기간 뒤에 올 예정인 물량'],
    ['arrival_unknown_quantity', '입고 예정일을 모르는 물량'],
    ['overdue_quantity', '예정일이 지났지만 받지 못한 물량'],
    ['uncovered_within_period_quantity', '이번 기간에 아직 확보하지 못한 양'],
  ]) {
    const quantity = timing[key];
    if (typeof quantity === 'string' && /^\d+(?:\.\d{1,21})?$/.test(quantity)) {
      lines.push({ label, value: `${quantity}${unit ? ` ${unit}` : ''}` });
    }
  }
  if (lines.length) lines.push({
    label: '납기 근거', value: '직접 기록한 입고 예정일 기준이며 실제 도착 보장은 아닙니다',
  });
  return lines;
}
