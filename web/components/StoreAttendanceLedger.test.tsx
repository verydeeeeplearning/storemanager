/**
 * 점주가 보는 매장 근태의 **렌더** (PLAN_54 C6 Phase 2 · x4 하네스).
 *
 * 🔴 이 화면이 만들어지기 전까지 `GET /v1/attendance` 의 점주 경로는 **소비자가 0건**
 *    이었다. 첫 소비자가 결함을 다 떠안는 자리이므로, 갈래를 여기서 못박는다.
 */
import { render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { StoreAttendanceLedger } from './StoreAttendanceLedger';

const STORE = '00000000-0000-4000-8000-000000000001';

function attendanceRow(overrides: Record<string, unknown> = {}) {
  return {
    id: '11111111-1111-4111-8111-111111111111',
    staff_id: 'staff-1',
    work_date: '2026-08-14',
    status: 'on_time',
    late_minutes: 0,
    early_minutes: 0,
    worked_hours: 8,
    planned_hours: 8,
    early_leave_reason: null,
    ...overrides,
  };
}

/** 라우트별로 답을 갈라 준다 — 두 문을 함께 부르는 화면이라 하나로 뭉치면 못 본다. */
function stubRoutes(routes: Record<string, { status: number; body: unknown }>) {
  vi.stubGlobal('fetch', async (input: RequestInfo | URL) => {
    const url = String(input);
    const key = Object.keys(routes).find((path) => url.startsWith(path));
    const hit = key ? routes[key] : { status: 404, body: null };
    return {
      ok: hit.status >= 200 && hit.status < 300,
      status: hit.status,
      json: async () => hit.body,
    };
  });
}

const MEMBERS = {
  status: 200,
  body: {
    status: 'ok',
    items: [
      { assignee_id: 'staff-1', role: 'staff', is_self: false, name: '김근태' },
    ],
  },
};

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('StoreAttendanceLedger', () => {
  it('사람별로 묶고 확인이 필요한 건수를 앞에 말한다', async () => {
    stubRoutes({
      '/api/attendance': {
        status: 200,
        body: {
          status: 'ok',
          items: [
            attendanceRow({ status: 'late', late_minutes: 12 }),
            attendanceRow({
              id: '22222222-2222-4222-8222-222222222222',
              work_date: '2026-08-13',
            }),
            attendanceRow({
              id: '33333333-3333-4333-8333-333333333333',
              staff_id: 'staff-2',
              work_date: '2026-08-13',
              status: 'record_missing',
            }),
          ],
        },
      },
      '/api/assignable-members': MEMBERS,
    });

    render(<StoreAttendanceLedger month="2026-08" storeId={STORE} />);

    expect(await screen.findByText('2명 · 확인이 필요한 기록 2건')).toBeTruthy();
    // 이름을 아는 사람은 이름으로.
    expect(screen.getByText('김근태')).toBeTruthy();
    expect(screen.getByText('확인 필요 1건 · 기록 2건 · 지각 누계 12분')).toBeTruthy();
    // 🔒 이름을 못 받은 사람은 **원문 id** 다 — 임의의 대체 문구를 넣으면 두 사람이
    //    같은 이름으로 보인다.
    expect(screen.getByText('staff-2')).toBeTruthy();
  });

  it('🔒 못 읽은 것을 "기록 없음" 으로 그리지 않는다', async () => {
    stubRoutes({
      '/api/attendance': { status: 500, body: null },
      '/api/assignable-members': MEMBERS,
    });
    render(<StoreAttendanceLedger month="2026-08" storeId={STORE} />);
    expect(await screen.findByText(/확인하지 못한 것입니다/)).toBeTruthy();
    expect(screen.queryByText(/기록된 근태가 없습니다/)).toBeNull();
  });

  it('🔒 권한 없음은 장애가 아니다 — 다시 눌러도 달라지지 않는다', async () => {
    stubRoutes({
      '/api/attendance': { status: 403, body: null },
      '/api/assignable-members': MEMBERS,
    });
    render(<StoreAttendanceLedger month="2026-08" storeId={STORE} />);
    expect(await screen.findByText('이 매장의 근태를 볼 권한이 없습니다.')).toBeTruthy();
  });

  it('🔒 이름을 못 받아도 근태는 보여 준다', async () => {
    // 부수적인 문 하나가 주된 정보를 통째로 가리면 안 된다.
    stubRoutes({
      '/api/attendance': { status: 200, body: { status: 'ok', items: [attendanceRow()] } },
      '/api/assignable-members': { status: 403, body: null },
    });
    render(<StoreAttendanceLedger month="2026-08" storeId={STORE} />);
    expect(await screen.findByText('1명 · 확인이 필요한 기록 0건')).toBeTruthy();
    expect(screen.getByText('staff-1')).toBeTruthy();
  });

  it('기록이 0건이면 그 달을 말한다', async () => {
    stubRoutes({
      '/api/attendance': { status: 200, body: { status: 'ok', items: [] } },
      '/api/assignable-members': MEMBERS,
    });
    render(<StoreAttendanceLedger month="2026-07" storeId={STORE} />);
    expect(await screen.findByText('2026-07 에 기록된 근태가 없습니다.')).toBeTruthy();
  });

  it('🔒 점주가 원본을 고치는 문을 두지 않는다 — 정정은 직원이 신청한다', async () => {
    stubRoutes({
      '/api/attendance': {
        status: 200,
        body: { status: 'ok', items: [attendanceRow({ status: 'late', late_minutes: 12 })] },
      },
      '/api/assignable-members': MEMBERS,
    });
    const { container } = render(<StoreAttendanceLedger month="2026-08" storeId={STORE} />);
    await screen.findByText('김근태');
    (container.querySelector('button') as HTMLButtonElement).click();

    await waitFor(() => {
      expect(screen.getByText('2026-08-14 · 지각 · 12분 늦음')).toBeTruthy();
    });
    expect(screen.getByText(/직원의 정정 요청이 필요합니다/)).toBeTruthy();
    // 원본을 고치는 입력은 하나도 없다.
    expect(container.querySelectorAll('input, textarea, select')).toHaveLength(0);
  });

  it('🔒 요청 두 개가 같은 매장·달을 본다', async () => {
    const calls: string[] = [];
    vi.stubGlobal('fetch', async (input: RequestInfo | URL) => {
      calls.push(String(input));
      return { ok: true, status: 200, json: async () => ({ status: 'ok', items: [] }) };
    });
    render(<StoreAttendanceLedger month="2026-08" storeId={STORE} />);
    await screen.findByText('2026-08 에 기록된 근태가 없습니다.');
    // 🔒 `month` 가 빠지면 상류가 422 인데 화면에는 "불러오지 못함" 으로만 보인다.
    expect(calls).toContain(`/api/attendance?storeId=${STORE}&month=2026-08`);
    expect(calls).toContain(`/api/assignable-members?storeId=${STORE}`);
  });
});
