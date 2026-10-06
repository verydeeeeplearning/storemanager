import type { Metadata } from 'next';
import { redirect } from 'next/navigation';

import { StaffSchedule } from '@/components/StaffSchedule';
import { StaffShell } from '@/components/StaffShell';
import { getVerifiedIdentity } from '@/lib/auth';
import { loadShellIdentity } from '@/lib/shell-identity';

/**
 * `F3` 직원 근무표 · 공석 (`SPEC_화면_배선` §0.1 · 결정 D-E · 스토리보드 `A-SSCHED`).
 *
 * 🔴 **오래 막혀 있던 이유는 권한이 아니라 엔드포인트였다.** 스케줄 읽기 5종이 전부
 *    `_DASHBOARD_ROLES` 를 지나고 거기에 `staff` 가 없었다. 그 게이트를 넓히면 직원이
 *    **매장 전원의 초안·후보 순위·공정성 심사**를 보게 되므로, 넓히는 대신
 *    `GET /v1/schedules/me` 라는 **좁은 창**을 새로 냈다.
 *
 * 🔒 **초안은 보여주지 않는다.** 대신 "근무표를 만드는 중입니다" 를 말하고, 확정되면
 *    알림을 보낸다(알림 저장소는 `E5e` 가 소유 — 아직 없다).
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '근무표' };

export default async function StaffSchedulePage() {
  const [identity, shellIdentity] = await Promise.all([
    getVerifiedIdentity(),
    loadShellIdentity(),
  ]);
  if (!identity) redirect('/login');

  return (
    <StaffShell
      title="근무표"
      subtitle="달력으로 보는 내 근무와 관련 공석"
      identity={shellIdentity}
      active="more"
    >
      <StaffSchedule />
    </StaffShell>
  );
}
