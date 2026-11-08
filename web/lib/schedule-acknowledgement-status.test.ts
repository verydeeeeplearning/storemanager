import { describe, expect, it } from 'vitest';

import { parseAcknowledgementStatus } from './schedule-acknowledgement-status';

const BASE = {
  confirmation_id: 'c1',
  cycle_id: 'y1',
  store_id: 's1',
  week_start: '2026-07-13',
  draft_version: 2,
  acknowledged_count: 1,
  pending_count: 1,
  recipients: [
    { staff_id: 'a', acknowledged: true, acknowledged_at: '2026-07-10T01:00:00Z' },
    { staff_id: 'b', acknowledged: false, acknowledged_at: null },
  ],
};

describe('직원 확인 현황 파서', () => {
  it('서버 응답을 그대로 읽는다', () => {
    const parsed = parseAcknowledgementStatus(BASE);
    expect(parsed?.acknowledgedCount).toBe(1);
    expect(parsed?.recipients.map((row) => row.staffId)).toEqual(['a', 'b']);
  });

  it('🔒 센 값이 목록과 다르면 그리지 않는다 — 누락을 숫자가 가리지 않게 한다', () => {
    expect(parseAcknowledgementStatus({ ...BASE, acknowledged_count: 2, pending_count: 0 })).toBeNull();
    expect(parseAcknowledgementStatus({ ...BASE, pending_count: 0 })).toBeNull();
  });

  it('모르는 모양은 null', () => {
    expect(parseAcknowledgementStatus(null)).toBeNull();
    expect(parseAcknowledgementStatus({ ...BASE, recipients: 'x' })).toBeNull();
    expect(parseAcknowledgementStatus({ ...BASE, recipients: [{ staff_id: 1 }] })).toBeNull();
  });
});
