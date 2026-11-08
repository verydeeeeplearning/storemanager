import type { Metadata } from 'next';
import { AppShell } from '@/components/AppShell';
import { BackLink } from '@/components/BackLink';
import { ConnectionsBoard } from '@/components/ConnectionsBoard';
import { GraceBanner } from '@/components/GraceBanner';
import { getVerifiedIdentity } from '@/lib/auth';
import { canManageConnections } from '@/lib/manager-connections';
import { loadStoreContext } from '@/lib/store-context-server';
import { selectedStoreFirst } from '@/lib/store-context';
import { StoreScopedForm } from '@/components/StoreScopedForm';
import { loadShellIdentity } from '@/lib/shell-identity';

/**
 * 외부 서비스 연결 — `W-CONNECTIONS` (P71-F049).
 *
 * 🔒 **설정 허브 안에 둔다.** 연결은 매장마다 한 번 정해 두고 가끔 확인하는 설정 성격이고, 매일
 *    여는 업무 화면이 아니다. 그래서 점주 매니저 화면용 셸이 아니라 같은 묶음의
 *    `/settings/policy`, `/settings/stores` 와 같은 `AppShell` 을 쓴다. 진입 링크는 설정 허브
 *    레지스트리(`settings-nav`)가 소유한다.
 *
 * 🔒 서버가 증명하는 사실은 저장된 연결 기록과 서명 검증을 통과한 수신 기록뿐이므로, 공급자
 *    계정이 지금 연결되어 있다거나 지원 대상이라는 표시는 하지 않는다.
 *
 * 🔒 추가, 수정, 해제 버튼은 점주(owner)와 본사 관리자(hq_admin)에게만 보인다. 이 판단은 화면
 *    안내이고, 권한 근거는 백엔드가 요청마다 다시 확인하는 역할이다.
 *
 * 🔒 매장 이름은 온보딩 상태에서 가져온다. 연결 응답에는 매장 ID 만 있고, 이름을 못 찾는 매장도
 *    숨기지 않고 '이름을 확인할 수 없는 매장' 으로 그린다.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '외부 서비스 연결' };

export default async function SettingsConnectionsPage() {
  const [identity, { status, stores, selected }, verified] = await Promise.all([
    loadShellIdentity(),
    loadStoreContext(),
    getVerifiedIdentity(),
  ]);

  return (
    <AppShell
      active="settings"
      title="외부 서비스 연결"
      subtitle="매장별 연결 추가, 해제와 마지막 수신 현황"
      identity={identity}
      banner={<GraceBanner status={status} />}
    >
      <BackLink href="/settings" label="설정" />
      <StoreScopedForm key={`${verified?.tenantId}:${verified?.actorId}:${verified?.role}:${selected?.id ?? 'none'}`}>
      <ConnectionsBoard
        canManage={verified !== null && canManageConnections(verified.role)}
        stores={selectedStoreFirst(stores, selected?.id ?? null).map((store) => ({ id: store.id, name: store.name }))}
      />
      </StoreScopedForm>
    </AppShell>
  );
}
