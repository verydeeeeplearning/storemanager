import type { Metadata } from 'next';
import { redirect } from 'next/navigation';
import { AppShell } from '@/components/AppShell';
import { BackLink } from '@/components/BackLink';
import { SettlementWorkspace } from '@/components/SettlementWorkspace';
import { StoreScopedForm } from '@/components/StoreScopedForm';
import { getVerifiedIdentity } from '@/lib/auth';
import { seoulToday } from '@/lib/business-date';
import { loadShellIdentity } from '@/lib/shell-identity';
import { loadStoreContext } from '@/lib/store-context-server';

export const dynamic = 'force-dynamic';
// P71-F024: 점주 입력 정산서·입금과 매장 마감 설정.
export const metadata: Metadata = { title: '정산·입금 확인' };
export default async function SettlementPage() {
  const [identity, shell, context] = await Promise.all([getVerifiedIdentity(), loadShellIdentity(), loadStoreContext()]);
  if (!identity) redirect('/login');
  const canWrite = ['owner', 'hq_admin', 'store_manager'].includes(identity.role);
  return <AppShell active="settings" title="정산·입금 확인" subtitle="정산서 · 입금 차이 · 영업일 마감 설정" identity={shell}>
    <BackLink href="/settings" label="설정" />
    {canWrite || identity.role === 'auditor' ? <StoreScopedForm key={`${identity.tenantId}:${identity.actorId}:${identity.role}:${context.selected?.id ?? 'none'}`}>
      <SettlementWorkspace canWrite={canWrite} today={seoulToday()} selectedStoreId={context.selected?.id ?? null} stores={context.stores.map((s) => ({ id: s.id, name: s.name }))} />
    </StoreScopedForm> : <p>관리자와 감사 역할만 정산 내역을 볼 수 있습니다.</p>}
  </AppShell>;
}
