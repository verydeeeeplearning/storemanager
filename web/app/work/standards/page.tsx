import type { Metadata } from 'next';
import Link from 'next/link';
import { redirect } from 'next/navigation';
import { StaffShell } from '@/components/StaffShell';
import { OperationDistributionInbox } from '@/components/OperationDistributionInbox';
import { getVerifiedIdentity } from '@/lib/auth';
import { distributionLocation } from '@/lib/operation-distributions';
import { loadShellIdentity } from '@/lib/shell-identity';

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '본사 기준 수신함' };
export default async function StaffStandardsPage({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const [identity, shell, query] = await Promise.all([getVerifiedIdentity(), loadShellIdentity(), searchParams]);
  if (!identity) redirect('/login');
  const location = distributionLocation(query);
  return <StaffShell title="본사 기준 수신함" subtitle="배포된 기준 읽기 · 내 수신 확인" identity={shell} active="more">
    <Link href="/work/more">더보기로 돌아가기</Link>
    {location ? <OperationDistributionInbox key={`${identity.tenantId}:${identity.actorId}:${identity.role}`} mode="store" actorId={identity.actorId} role={identity.role} basePath="/work/standards"
      initialStoreId={location.storeId} distributionId={location.distributionId} />
      : <p role="alert">수신함 주소를 확인해 주세요. <Link href="/work/standards">수신함 목록 열기</Link></p>}
  </StaffShell>;
}
