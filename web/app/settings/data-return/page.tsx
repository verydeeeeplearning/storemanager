// W-DATA-RETURN — PLAN66 store offboarding and verified structured data returns.
import type { Metadata } from 'next';
import { redirect } from 'next/navigation';
import { AppShell } from '@/components/AppShell';
import { BackLink } from '@/components/BackLink';
import { DataReturnWorkspace } from '@/components/DataReturnWorkspace';
import { StoreScopedForm } from '@/components/StoreScopedForm';
import { selectedStoreFirst } from '@/lib/store-context';
import { getVerifiedIdentity } from '@/lib/auth';
import { loadShellIdentity } from '@/lib/shell-identity';
import { loadStoreContext } from '@/lib/store-context-server';

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '이용 종료·자료 반환' };
export default async function DataReturnPage() {
  const [identity, shellIdentity, context] = await Promise.all([
    getVerifiedIdentity(), loadShellIdentity(), loadStoreContext(),
  ]);
  if (!identity) redirect('/login');
  return <AppShell active="settings" title="이용 종료·자료 반환" subtitle="대상과 범위 검토 · 자료 준비 · 반환 확인" identity={shellIdentity}>
    <BackLink href="/settings" label="설정" />
    <StoreScopedForm key={`${identity.tenantId}:${identity.actorId}:${identity.role}:${context.selected?.id ?? 'none'}`}>
      <DataReturnWorkspace canManage={['owner', 'hq_admin'].includes(identity.role)}
        stores={selectedStoreFirst(context.stores, context.selected?.id ?? null).map((store) => ({ id: store.id, name: store.name }))} />
    </StoreScopedForm>
  </AppShell>;
}
