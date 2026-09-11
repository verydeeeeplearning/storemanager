import type { Metadata } from 'next';
import { redirect } from 'next/navigation';
import Link from 'next/link';
import { AppShell } from '@/components/AppShell';
import { BackLink } from '@/components/BackLink';
import { OperationStandardsAuthor } from '@/components/OperationStandardsAuthor';
import { getVerifiedIdentity } from '@/lib/auth';
import { isUuid } from '@/lib/bff-input';
import { loadShellIdentity } from '@/lib/shell-identity';
import { loadStoreContext } from '@/lib/store-context-server';

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '본사 점검 기준 작성' };

export default async function OperationStandardsPage({ searchParams }: { searchParams: Promise<{ draft?: string }> }) {
  const [identity, shellIdentity, context, query] = await Promise.all([
    getVerifiedIdentity(), loadShellIdentity(), loadStoreContext(), searchParams,
  ]);
  if (!identity) redirect('/login');
  const invalidDraft = query.draft !== undefined && !isUuid(query.draft);
  return <AppShell active="ops" title="본사 점검 기준 작성" subtitle="초안 저장 · 적용 검토 · 발행" identity={shellIdentity}>
    <BackLink href="/ops" label="운영" />
    {['owner', 'hq_admin'].includes(identity.role) && <p><Link href="/ops/standards/rechecks">문서 출처 연결·개정 재검토</Link></p>}
    {invalidDraft ? <p role="alert">초안 주소를 확인해 주세요. 저장한 초안의 링크에서 다시 열 수 있습니다.</p> : <OperationStandardsAuthor
      key={`${identity.tenantId}:${identity.actorId}:${query.draft ?? 'new'}`}
      canAuthor={['owner', 'hq_admin'].includes(identity.role)}
      stores={context.stores.map((store) => ({ id: store.id, name: store.name }))}
      storesAvailable={context.status !== null}
      initialDraftId={query.draft ?? null}
    />}
  </AppShell>;
}
