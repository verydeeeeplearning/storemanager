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
export const metadata: Metadata = { title: '본사 기준 수신함' };
export default async function StoreStandardsPage({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const [identity, shell, context, query] = await Promise.all([getVerifiedIdentity(), loadShellIdentity(), loadStoreContext(), searchParams]);
  if (!identity) redirect('/login');
  const location = distributionLocation(query);
  if (identity.role === 'staff') {
    const params = new URLSearchParams();
    for (const [key, value] of Object.entries(query)) {
      if (value !== undefined) for (const entry of Array.isArray(value) ? value : [value]) params.append(key, entry);
    }
    redirect(`/work/standards${params.size ? `?${params}` : ''}`);
  }
  return <AppShell active="notifications" title="본사 기준 수신함" subtitle="배포된 기준 읽기 · 내 수신 확인" identity={shell}>
    <BackLink href="/notifications" label="알림함" />
    {location ? <OperationDistributionInbox key={`${identity.tenantId}:${identity.actorId}:${identity.role}`} mode="store" actorId={identity.actorId} role={identity.role} basePath="/notifications/standards"
      initialStoreId={location.storeId ?? context.selected?.id ?? null} distributionId={location.distributionId} />
      : <p role="alert">수신함 주소를 확인해 주세요. <Link href="/notifications/standards">수신함 목록 열기</Link></p>}
  </AppShell>;
}
