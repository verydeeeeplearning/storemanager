import { NextResponse } from 'next/server';

import { e2eBranch } from '@/lib/e2e-branch';
import { shouldServeFixture } from '@/lib/e2e-mock';
import { clockTodayQuery, managerError, proxyManagerGet } from '@/lib/manager-bff';
import { managerProxyContext } from '@/lib/manager-route';

/** 세 가지 근무 상태를 각각 볼 수 있게 하는 E2E 갈래. */
const CLOCK_FIXTURES: Record<string, unknown> = {
  'staff-clock-idle': { state: 'not_clocked_in', work_date: '2026-08-17' },
  'staff-clock-working': {
    state: 'clocked_in', work_date: '2026-08-17',
    actual_in: '2026-08-16T23:58:00Z', actual_out: null, break_minutes: 0,
  },
  'staff-clock-done': {
    state: 'clocked_out', work_date: '2026-08-17',
    actual_in: '2026-08-16T23:58:00Z', actual_out: '2026-08-17T09:02:00Z', break_minutes: 30,
  },
};

/**
 * 직원 본인의 오늘 근무 상태 (PLAN_49 직원 웹 표면).
 *
 * 🔒 백엔드가 `identity.actor_id` 로 **본인 것만** 돌려준다. 조회 대상 직원을 받지 않으므로
 *    여기서도 전달할 것이 없다 — 매장만 있으면 된다.
 */
export async function GET(request: Request) {
  const branch = await e2eBranch();
  if (shouldServeFixture(branch) && branch && Object.hasOwn(CLOCK_FIXTURES, branch)) {
    return NextResponse.json({ status: 'ok', session: CLOCK_FIXTURES[branch] });
  }
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  const query = clockTodayQuery(new URL(request.url).searchParams);
  if (!query) {
    return managerError(400, 'invalid_clock_today_query', '근무 상태 조회 조건이 올바르지 않습니다.', false, '매장을 다시 선택해 주세요.');
  }
  return proxyManagerGet({ ...context, path: '/v1/attendance/today', requestSignal: request.signal, query });
}
