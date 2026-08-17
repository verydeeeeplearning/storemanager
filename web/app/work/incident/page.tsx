import type { Metadata } from 'next';
import { redirect } from 'next/navigation';

import { StaffIncidentIntake } from '@/components/StaffIncidentIntake';
import { StaffShell } from '@/components/StaffShell';
import { getVerifiedIdentity } from '@/lib/auth';
import { loadShellIdentity } from '@/lib/shell-identity';

/**
 * `F4` 직원 사고 접수 (`PLAN_50` Phase 3 · `SPEC_화면_배선` §7.4 · 스토리보드 `A-INCIDENT`).
 *
 * 🔒 **직원이 부를 수 있다** — 백엔드 `_REPORT_ROLES` 에 `staff` 가 있다. 그것이 이 화면의
 *    존재 이유다: 사고를 가장 먼저 보는 사람이 직원이다.
 *
 * 🔴 **오래 막혀 있던 이유는 저장소였다.** `redactedSummaryRef` 는 *"정제한 요약을 어딘가
 *    두고 그 주소를 달라"* 는 뜻인데 **그 저장소가 레포에 0건**이었다. 에이전트 경로마저
 *    가리킬 대상 없는 문자열을 만들어, F09 는 *"사고가 무엇인지 아무도 모르는"* 상태였다.
 *    `PLAN_50` Phase 1(쓰기)·2(읽기)가 그것을 만들었고 이 화면이 Phase 3 이다.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '사고 접수' };

export default async function StaffIncidentPage() {
  const [identity, shellIdentity] = await Promise.all([
    getVerifiedIdentity(),
    loadShellIdentity(),
  ]);
  if (!identity) redirect('/login');

  return (
    <StaffShell
      title="사고 접수"
      subtitle="위험하거나 고장난 일을 알립니다"
      identity={shellIdentity}
      active="more"
    >
      <StaffIncidentIntake />
    </StaffShell>
  );
}
