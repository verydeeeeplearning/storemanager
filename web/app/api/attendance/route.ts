import { NextResponse } from 'next/server';

import { e2eBranch } from '@/lib/e2e-branch';
import { shouldServeFixture } from '@/lib/e2e-mock';
import { attendanceMonthQuery, managerError, proxyManagerGet } from '@/lib/manager-bff';
import { managerProxyContext } from '@/lib/manager-route';

/**
 * 직원 근태 이력 `F3b` (`SPEC_화면_배선` §7.1).
 *
 * 🔒 **`staffId` 를 전달하지 않는다.** 백엔드(`list_attendance`)가 직원 호출이면
 *    `staff_id` 를 본인으로 덮어쓰고, 남의 id 를 명시하면 403 이다. 통로를 두지 않으면
 *    나중에 이 라우트를 점주 화면이 재사용해도 남의 근태로 새지 않는다.
 *
 * 🔒 **`month` 는 필수다** — 빠지면 상류가 422 를 주고 화면에는 "불러오지 못함" 으로만
 *    보인다. 여기서 400 으로 먼저 끊어 원인을 남긴다.
 */

/**
 * ⚠️ `staff_id` 는 **빠질 수 없다** (PLAN_54 C6 Phase 2). 파서가 주인 없는 행을 버리므로
 *    없으면 이 픽스처는 빈 목록이 되고, E2E 는 "정정 요청 버튼 없음" 으로 타임아웃한다 —
 *    원인과 전혀 닮지 않은 증상이다.
 */
const MONTH_ROWS = [
  {
    id: '11111111-1111-4111-8111-111111111111',
    staff_id: 'e2e-staff',
    work_date: '2026-08-14', status: 'record_missing',
    late_minutes: 0, early_minutes: 0, worked_hours: 0, planned_hours: 8,
    early_leave_reason: null,
  },
  {
    id: '22222222-2222-4222-8222-222222222222',
    staff_id: 'e2e-staff',
    work_date: '2026-08-13', status: 'late',
    late_minutes: 12, early_minutes: 0, worked_hours: 7.8, planned_hours: 8,
    early_leave_reason: null,
  },
  {
    id: '33333333-3333-4333-8333-333333333333',
    staff_id: 'e2e-staff',
    work_date: '2026-08-12', status: 'on_time',
    late_minutes: 0, early_minutes: 0, worked_hours: 8, planned_hours: 8,
    early_leave_reason: null,
  },
];

/**
 * 갈래 셋: 기록 있음 · 빈 달 · **이미 정정이 접수된 상태**.
 *
 * ⚠️ `staff-attendance-conflict` 도 **행을 줘야 한다.** 정정 신청은 근태 행의 버튼에서만
 *    시작되므로, 목록이 비면 누를 것이 없어 409 갈래에 도달조차 못 한다 — 첫 판에 그래서
 *    E2E 가 "정정 요청 버튼 없음" 으로 타임아웃했다.
 */
const HISTORY_FIXTURES: Record<string, unknown[]> = {
  'staff-attendance-month': MONTH_ROWS,
  'staff-attendance-conflict': MONTH_ROWS,
  'staff-attendance-empty': [],
};

export async function GET(request: Request) {
  const branch = await e2eBranch();
  if (shouldServeFixture(branch) && branch && Object.hasOwn(HISTORY_FIXTURES, branch)) {
    return NextResponse.json({ status: 'ok', items: HISTORY_FIXTURES[branch] });
  }
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  const query = attendanceMonthQuery(new URL(request.url).searchParams);
  if (!query) {
    return managerError(400, 'invalid_attendance_query', '근태 조회 조건이 올바르지 않습니다.', false, '매장과 조회할 달을 다시 선택해 주세요.');
  }
  return proxyManagerGet({ ...context, path: '/v1/attendance', requestSignal: request.signal, query });
}
