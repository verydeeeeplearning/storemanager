import { describe, expect, it } from 'vitest';

import {
  clockFromMinutes,
  demandBody,
  demandProblem,
  minutesFromClock,
  parseStaffingDemand,
} from '@/lib/staffing-demand';

const slot = { weekday: 1, startMinute: 600, endMinute: 840, required: 2 };

describe('staffing demand', () => {
  it('parses the server answer and refuses a malformed one', () => {
    expect(
      parseStaffingDemand({
        version: 2,
        slots: [{ weekday: 1, start_minute: 600, end_minute: 840, required: 2 }],
      }),
    ).toEqual({ version: 2, slots: [slot] });
    expect(parseStaffingDemand({ version: 0, slots: [] })).toEqual({ version: 0, slots: [] });
    expect(parseStaffingDemand({ version: 1, slots: [{ weekday: 1 }] })).toBeNull();
    expect(parseStaffingDemand({ version: '1', slots: [] })).toBeNull();
    expect(parseStaffingDemand(null)).toBeNull();
  });

  it('converts clock text to minutes and back', () => {
    expect(minutesFromClock('10:00')).toBe(600);
    expect(minutesFromClock('24:00')).toBe(1440);
    expect(minutesFromClock('24:01')).toBeNull();
    expect(minutesFromClock('10:60')).toBeNull();
    expect(minutesFromClock('9:00')).toBeNull();
    expect(clockFromMinutes(840)).toBe('14:00');
    expect(clockFromMinutes(0)).toBe('00:00');
  });

  it('reports the same problems the server refuses', () => {
    expect(demandProblem([slot])).toBeNull();
    expect(demandProblem([])).not.toBeNull();
    expect(demandProblem([{ ...slot, endMinute: 600 }])).not.toBeNull();
    expect(demandProblem([{ ...slot, required: 0 }])).not.toBeNull();
    expect(demandProblem([{ ...slot, required: 101 }])).not.toBeNull();
    expect(demandProblem([slot, { ...slot, startMinute: 700, endMinute: 900 }])).not.toBeNull();
    expect(demandProblem([slot, { ...slot, startMinute: 840, endMinute: 900 }])).toBeNull();
    expect(demandProblem([slot, { ...slot, weekday: 2 }])).toBeNull();
  });

  it('builds a body without any authority field', () => {
    const body = demandBody({
      storeId: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
      expectedVersion: 1,
      slots: [slot],
      idempotencyKey: 'k',
    });
    expect(Object.keys(body).sort()).toEqual(['expected_version', 'idempotency_key', 'slots', 'store_id']);
    expect(body.slots).toEqual([{ weekday: 1, start_minute: 600, end_minute: 840, required: 2 }]);
  });
});
