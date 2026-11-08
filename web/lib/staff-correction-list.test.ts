import { describe, expect, it } from 'vitest';

import {
  hasOpenCorrection,
  latestByWorkDate,
  parseStaffCorrections,
  type StaffCorrectionView,
} from '@/lib/staff-correction-list';

const row = (over: Record<string, unknown> = {}) => ({
  id: 'c1',
  work_date: '2026-06-24',
  state: 'pending',
  version: 1,
  reason: '사유',
  created_at: '2026-06-25T00:00:00Z',
  ...over,
});

describe('직원 정정 요청 목록', () => {
  it('서버 응답을 읽고 모르는 상태나 빠진 필드는 목록 전체를 거부한다', () => {
    expect(parseStaffCorrections({ items: [row()] })?.[0]).toMatchObject({ id: 'c1', state: 'pending' });
    expect(parseStaffCorrections({ items: [] })).toEqual([]);
    expect(parseStaffCorrections({ items: [row({ state: 'done' })] })).toBeNull();
    expect(parseStaffCorrections({ items: [row({ version: '1' })] })).toBeNull();
    expect(parseStaffCorrections({ items: [row({ id: undefined })] })).toBeNull();
    expect(parseStaffCorrections(null)).toBeNull();
  });

  it('같은 근무일은 먼저 나온 최신 요청을 쓴다', () => {
    const items = parseStaffCorrections({
      items: [row({ id: 'new', state: 'rejected' }), row({ id: 'old', state: 'pending' })],
    }) as readonly StaffCorrectionView[];
    expect(latestByWorkDate(items).get('2026-06-24')?.id).toBe('new');
  });

  it('확인 대기와 이의 제기만 열린 요청이다', () => {
    const state = (value: string) =>
      (parseStaffCorrections({ items: [row({ state: value })] }) as readonly StaffCorrectionView[])[0];
    expect(hasOpenCorrection(state('pending'))).toBe(true);
    expect(hasOpenCorrection(state('disputed'))).toBe(true);
    for (const closed of ['approved', 'rejected', 'withdrawn']) {
      expect(hasOpenCorrection(state(closed))).toBe(false);
    }
    expect(hasOpenCorrection(undefined)).toBe(false);
  });
});
