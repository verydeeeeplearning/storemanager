import type { Metadata } from 'next';
import Link from 'next/link';

import { StaffAvailabilityReply } from '@/components/StaffAvailabilityReply';
import { StaffShell } from '@/components/StaffShell';
import { getVerifiedIdentity } from '@/lib/auth';
import { loadShellIdentity } from '@/lib/shell-identity';
import { staffRequestAuthPath, staffRequestReturnTarget, vacancyRequestId } from '@/lib/staff-vacancy';

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '내 대체근무 응답' };

export default async function VacancyRequestPage({ params }: { params: Promise<{ vacancyId: string }> }) {
  const [raw, identity, shell] = await Promise.all([params, getVerifiedIdentity(), loadShellIdentity()]);
  const vacancyId = vacancyRequestId(raw.vacancyId);
  return (
    <StaffShell title="내 대체근무 응답" subtitle="내게 관련된 요청과 응답 상태" identity={shell} active="more">
      <Link href="/work/schedule">내 근무표로 돌아가기</Link>
      {!vacancyId ? <p role="alert">요청 주소를 확인해 주세요.</p>
        : !identity ? <p>로그인이 필요합니다. <Link href={staffRequestAuthPath('/login', staffRequestReturnTarget(`/work/vacancies/${vacancyId}`))}>로그인</Link> 후 이 요청으로 돌아옵니다.</p>
          : identity.role !== 'staff' ? <p role="alert">직원 계정과 요청받은 매장을 확인해 주세요. 이 계정에는 요청 내용이 표시되지 않습니다.</p>
            : <StaffAvailabilityReply key={`${identity.tenantId}:${identity.actorId}:${vacancyId}`} vacancyId={vacancyId} />}
    </StaffShell>
  );
}
