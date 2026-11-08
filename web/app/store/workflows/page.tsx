import type { Metadata } from 'next';
import { AppShell } from '@/components/AppShell';
import { BackLink } from '@/components/BackLink';
import { NoStoreYet } from '@/components/NoStoreYet';
import { StoreWorkflowStudio } from '@/components/StoreWorkflowStudio';
import { loadShellIdentity } from '@/lib/shell-identity';
import { loadStoreContext } from '@/lib/store-context-server';
import { managerResourceId } from '@/lib/manager-conversation-bff';

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '업무 방식' };

export default async function StoreWorkflowsPage({ searchParams }: { searchParams: Promise<{ workflow_id?: string }> }) {
  const [identity, { selected: store }, query] = await Promise.all([loadShellIdentity(), loadStoreContext(), searchParams]);
  return <AppShell active="store" title="업무 방식" subtitle={store?.name} identity={identity}>
    <BackLink href="/store" label="우리 가게" />
    {store ? <StoreWorkflowStudio key={`${store.id}:${query.workflow_id ?? ''}`} storeId={store.id} storeName={store.name}
      initialWorkflowId={query.workflow_id ? managerResourceId(query.workflow_id) ?? undefined : undefined} />
      : <NoStoreYet>등록 진행에서 매장을 먼저 등록해 주세요.</NoStoreYet>}
  </AppShell>;
}
