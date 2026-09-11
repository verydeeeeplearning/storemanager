import type { Metadata } from 'next';
import Link from 'next/link';
import { redirect } from 'next/navigation';
import { AppShell } from '@/components/AppShell';
import { BackLink } from '@/components/BackLink';
import { OperationDistributionInbox } from '@/components/OperationDistributionInbox';
import { getVerifiedIdentity } from '@/lib/auth';
import { distributionLocation } from '@/lib/operation-distributions';
import { loadShellIdentity } from '@/lib/shell-identity';
import { loadStoreContext } from '@/lib/store-context-server';

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '본사 배포 목록' };
export default async function HeadquartersDistributionsPage({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const [identity, shell, context, query] = await Promise.all([getVerifiedIdentity(), loadShellIdentity(), loadStoreContext(), searchParams]);
  if (!identity) redirect('/login');
  if (identity.role === 'staff' || identity.role === 'store_manager') {
    const params = new URLSearchParams();
    for (const [key, value] of Object.entries(query)) {
      if (value !== undefined) for (const entry of Array.isArray(value) ? value : [value]) params.append(key, entry);
    }
    const path = identity.role === 'staff' ? '/work/standards' : '/notifications/standards';
    redirect(`${path}${params.size ? `?${params}` : ''}`);
  }
  const location = distributionLocation(query);
  return <AppShell active="ops" title="본사 배포 목록" subtitle="통지 대상과 수신 확인 현황" identity={shell}>
    <BackLink href="/notifications" label="알림함" />
    {location && location.storeId === undefined ? <OperationDistributionInbox key={`${identity.tenantId}:${identity.actorId}:${identity.role}`} mode="overview" actorId={identity.actorId} role={identity.role}
      basePath="/ops/distributions" distributionId={location.distributionId} storeNames={context.stores.map((store) => ({ id: store.id, name: store.name }))} />
      : <p role="alert">배포 주소를 확인해 주세요. <Link href="/ops/distributions">배포 목록 열기</Link></p>}
  </AppShell>;
}
