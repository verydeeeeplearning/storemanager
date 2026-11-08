// W-SALES-IMPORT — P71-F050·F051 매출 파일 가져오기와 판매 원천 대사.
import type { Metadata } from 'next';
import { redirect } from 'next/navigation';
import { AppShell } from '@/components/AppShell';
import { BackLink } from '@/components/BackLink';
import { SalesImportWorkspace } from '@/components/SalesImportWorkspace';
import { StoreScopedForm } from '@/components/StoreScopedForm';
import { selectedStoreFirst } from '@/lib/store-context';
import { getVerifiedIdentity } from '@/lib/auth';
import { loadShellIdentity } from '@/lib/shell-identity';
import { loadStoreContext } from '@/lib/store-context-server';

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '매출 파일 가져오기' };

/** 백엔드(`finance` 가져오기 API)와 같은 역할 집합이다. 최종 판정은 백엔드가 한다. */
const IMPORT_ROLES = ['owner', 'hq_admin', 'store_manager'];
const READ_ROLES = [...IMPORT_ROLES, 'auditor'];

export default async function SalesImportPage() {
  const [identity, shellIdentity, context] = await Promise.all([
    getVerifiedIdentity(),
    loadShellIdentity(),
    loadStoreContext(),
  ]);
  if (!identity) redirect('/login');
  return (
    <AppShell
      active="settings"
      title="매출 파일 가져오기"
      subtitle="파일 올리기 · 미리보기 · 확정 · 원천별 대사"
      identity={shellIdentity}
    >
      <BackLink href="/settings" label="설정" />
      {READ_ROLES.includes(identity.role) ? (
        <StoreScopedForm key={`${identity.tenantId}:${identity.actorId}:${identity.role}:${context.selected?.id ?? 'none'}`}>
        <SalesImportWorkspace
          canImport={IMPORT_ROLES.includes(identity.role)}
          stores={selectedStoreFirst(context.stores, context.selected?.id ?? null).map((store) => ({ id: store.id, name: store.name }))}
        />
        </StoreScopedForm>
      ) : (
        <p>점주, 본사 관리자, 매장 관리자, 감사 역할만 매출 파일 가져오기 화면을 볼 수 있습니다.</p>
      )}
    </AppShell>
  );
}
