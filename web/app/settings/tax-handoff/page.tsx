// W-TAX-HANDOFF — P71-F027 세무 담당자 전달 파일(연동 없이 기간 자료를 CSV로).
import type { Metadata } from 'next';
import { redirect } from 'next/navigation';
import { AppShell } from '@/components/AppShell';
import { BackLink } from '@/components/BackLink';
import { TaxHandoffWorkspace } from '@/components/TaxHandoffWorkspace';
import { StoreScopedForm } from '@/components/StoreScopedForm';
import { selectedStoreFirst } from '@/lib/store-context';
import { getVerifiedIdentity } from '@/lib/auth';
import { seoulToday } from '@/lib/business-date';
import { loadShellIdentity } from '@/lib/shell-identity';
import { loadStoreContext } from '@/lib/store-context-server';

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '세무 전달 파일' };

/** 백엔드(`finance` 읽기 API)와 같은 역할 집합이다. 최종 판정은 백엔드가 한다. */
const READ_ROLES = ['owner', 'hq_admin', 'store_manager', 'auditor'];

export default async function TaxHandoffPage() {
  const [identity, shellIdentity, context] = await Promise.all([
    getVerifiedIdentity(),
    loadShellIdentity(),
    loadStoreContext(),
  ]);
  if (!identity) redirect('/login');
  return (
    <AppShell
      active="settings"
      title="세무 전달 파일"
      subtitle={['owner', 'hq_admin'].includes(identity.role) ? '기간 자료 · 증빙 묶음 · 전달 기록' : '기간 선택 · 미리보기 · 점검 · CSV 내려받기'}
      identity={shellIdentity}
    >
      <BackLink href="/settings" label="설정" />
      {READ_ROLES.includes(identity.role) ? (
        <StoreScopedForm key={`${identity.tenantId}:${identity.actorId}:${identity.role}:${context.selected?.id ?? 'none'}`}>
        <TaxHandoffWorkspace
          today={seoulToday()}
          stores={selectedStoreFirst(context.stores, context.selected?.id ?? null).map((store) => ({ id: store.id, name: store.name }))}
          canPrepare={['owner', 'hq_admin'].includes(identity.role)}
        />
        </StoreScopedForm>
      ) : (
        <p>점주, 본사 관리자, 매장 관리자, 감사 역할만 세무 전달 파일 화면을 볼 수 있습니다.</p>
      )}
    </AppShell>
  );
}
