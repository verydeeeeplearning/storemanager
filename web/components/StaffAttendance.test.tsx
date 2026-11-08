/**
 * 직원 근태 화면의 정정 요청 상태 (P71-F020).
 *
 * 직원이 요청을 보낸 뒤 그 요청의 상태를 다시 볼 길이 없었다. 이 시험은 서버가 준 본인 요청 목록을
 * 근무일 행에 붙이고, 확인 대기 중인 근무일에는 새 요청을 막으며, 목록을 읽지 못했을 때는 '요청
 * 없음'으로 그리지 않는지를 확인한다.
 */
import { render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { StaffAttendance } from './StaffAttendance';
import { koreaMonth } from '@/lib/attendance-history';

const STORE = '22222222-2222-4222-8222-222222222222';
const RECORD = '33333333-3333-4333-8333-333333333333';
const MONTH = koreaMonth();
const DAY = `${MONTH}-10`;

function json(payload: unknown, status = 200) {
  return new Response(JSON.stringify(payload), { status, headers: { 'content-type': 'application/json' } });
}

function stub(corrections: () => Response) {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL, _init?: RequestInit) => {
      const url = String(input);
      if (url.startsWith('/api/stores')) return json({ items: [{ id: STORE, name: '성수점' }] });
      if (url.startsWith('/api/attendance/corrections/mine')) return corrections();
      if (url.startsWith('/api/attendance')) {
        return json({
          items: [
            {
              id: RECORD,
              staff_id: 'staff-a',
              work_date: DAY,
              status: 'late',
              late_minutes: 10,
              early_minutes: 0,
              worked_hours: 7,
              planned_hours: 8,
            },
          ],
        });
      }
      return json({}, 404);
    }),
  );
}

afterEach(() => vi.unstubAllGlobals());

const correction = (state: string) => ({
  items: [
    {
      id: 'c1',
      work_date: DAY,
      state,
      version: 1,
      reason: '지문 인식 오류',
      created_at: `${DAY}T05:00:00Z`,
    },
  ],
});

describe('직원 근태 화면의 정정 요청 상태', () => {
  it('확인을 기다리는 요청이 있으면 상태를 보이고 새 요청을 막는다', async () => {
    stub(() => json(correction('pending')));
    render(<StaffAttendance staffId="staff-a" />);

    expect((await screen.findByTestId('correction-status')).textContent).toContain('점주 확인을 기다리고 있어요');
    const button = screen.getByRole('button', { name: '요청 접수됨' }) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
  });

  it('반려된 요청은 상태를 보이되 다시 요청할 수 있다', async () => {
    stub(() => json(correction('rejected')));
    render(<StaffAttendance staffId="staff-a" />);

    expect((await screen.findByTestId('correction-status')).textContent).toContain('점주가 반려했어요');
    const button = screen.getByRole('button', { name: '정정 요청' }) as HTMLButtonElement;
    expect(button.disabled).toBe(false);
  });

  it('목록을 읽지 못하면 요청 없음으로 그리지 않고 요청 버튼을 막지도 않는다', async () => {
    stub(() => json({}, 500));
    render(<StaffAttendance staffId="staff-a" />);

    await waitFor(() => expect(screen.getByText(/정정 요청/)).toBeTruthy());
    expect(screen.queryByTestId('correction-status')).toBeNull();
    expect((screen.getByRole('button', { name: '정정 요청' }) as HTMLButtonElement).disabled).toBe(false);
  });
});
