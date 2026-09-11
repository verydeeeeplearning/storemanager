import type { Metadata } from 'next';
import { redirect } from 'next/navigation';
import { AppShell } from '@/components/AppShell';
import { BackLink } from '@/components/BackLink';
import { DocumentRevisionWorkspace } from '@/components/DocumentRevisionWorkspace';
import { getVerifiedIdentity } from '@/lib/auth';
import { loadShellIdentity } from '@/lib/shell-identity';
import { loadStoreContext } from '@/lib/store-context-server';

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '문서 개정 재검토' };
export default async function DocumentRechecksPage() {
  const [identity, shellIdentity, context] = await Promise.all([
    getVerifiedIdentity(), loadShellIdentity(), loadStoreContext(),
  ]);
  if (!identity) redirect('/login');
  return <AppShell active="ops" title="문서 개정 재검토" subtitle="문서 출처 · 변경 영향 · 본사 판단" identity={shellIdentity}>
    <BackLink href="/ops/standards" label="본사 기준 작성" />
    <DocumentRevisionWorkspace canAuthor={['owner', 'hq_admin'].includes(identity.role)}
      stores={context.stores.map((store) => ({ id: store.id, name: store.name }))} />
  </AppShell>;
}
