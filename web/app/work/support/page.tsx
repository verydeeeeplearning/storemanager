import type { Metadata } from 'next';
import { redirect } from 'next/navigation';

import { StaffShell } from '@/components/StaffShell';
import { SupportInquiry } from '@/components/SupportInquiry';
import { getVerifiedIdentity } from '@/lib/auth';
import { loadShellIdentity } from '@/lib/shell-identity';

/**
 * `G3` 고객지원·문의 — 직원 (`SPEC_화면_배선` §3 G그룹).
 *
 * 🔒 **직원도 문의를 낼 수 있다** — 백엔드 `_INQUIRY_CREATE_ROLES` 가 `staff` 를 포함하고,
 *    `inquiry_target_for` 가 직원 문의를 **매장 관리자**에게 보낸다(점주가 아니라). 그 라우팅이
 *    `PLAN_37` §2 의 설계 그대로다.
 *
 * 🔒 **점주 셸로 가는 링크를 두지 않는다.** 본문은 `/support` 와 같은 컴포넌트지만 셸은
 *    다르다 — 셸을 나눈 이유가 경계를 조건문이 아니라 구조로 지키는 것이다(`_설계브리프` §6-1).
 *
 * 🔒 **매장을 서버에서 넘기지 않는다.** 직원 셸에는 `E0` 스위처가 없고, 직원은 소속 매장이
 *    보통 하나다. 컴포넌트가 `/api/stores` + `pickDefaultStore` 로 고른다 — `F3b` 와 같은 길.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '문의하기' };

export default async function StaffSupportPage() {
  const [identity, shellIdentity] = await Promise.all([
    getVerifiedIdentity(),
    loadShellIdentity(),
  ]);
  if (!identity) redirect('/login');

  return (
    <StaffShell
      title="문의하기"
      subtitle="궁금한 점과 문제 신고"
      identity={shellIdentity}
      active="more"
    >
      <SupportInquiry role={identity.role} actorId={identity.actorId.toLowerCase()} />
    </StaffShell>
  );
}
