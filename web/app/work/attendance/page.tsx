import type { Metadata } from 'next';
import { redirect } from 'next/navigation';

import { StaffAttendance } from '@/components/StaffAttendance';
import { StaffShell } from '@/components/StaffShell';
import { getVerifiedIdentity } from '@/lib/auth';
import { loadShellIdentity } from '@/lib/shell-identity';

/**
 * 근태 이력 · 정정 신청 `F3b` (`SPEC_화면_배선` §7.1 · 스토리보드 `A-SATT`).
 *
 * 🔒 **`staffId` 를 서버에서 내려 준다.** 백엔드는 직원이면 `actor_id != staff_id` 를 403 으로
 *    막으므로 브라우저가 정한 값을 쓰면 안 된다. 여기서 검증된 세션의 `actorId` 를 그대로
 *    넘긴다 — 백엔드는 `str(UUID(sub))` 로 정규화하므로 소문자로 맞춘다.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '근태 이력' };

export default async function StaffAttendancePage() {
  const [identity, shellIdentity] = await Promise.all([
    getVerifiedIdentity(),
    loadShellIdentity(),
  ]);
  if (!identity) redirect('/login');

  return (
    <StaffShell
      title="근태"
      subtitle="내 근무 기록과 정정 요청"
      identity={shellIdentity}
      active="attendance"
    >
      <StaffAttendance staffId={identity.actorId.toLowerCase()} />
    </StaffShell>
  );
}
