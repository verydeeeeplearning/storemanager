import type { Metadata } from 'next';
import { AppShell } from '@/components/AppShell';
import { GraceBanner } from '@/components/GraceBanner';
import { StaffTaskBoard } from '@/components/StaffTaskBoard';
import { loadShellIdentity } from '@/lib/shell-identity';
import { loadStoreContext } from '@/lib/store-context-server';

/**
 * 업무 지시 — F02 (PLAN_54 C5 Phase 6).
 *
 * 🔴 상류 3라우트가 다 있었는데 웹 소비자가 0건이었다. 알림 설정의 "업무 지시" 채널은
 *    **켤 수는 있는데 배정할 자리가 없었다.**
 *
 * 🔒 **선택된 매장**이다. `stores[0]` 를 쓰면 다점포 점주가 2호점에 영원히 지시할 수 없다.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '업무 지시' };

export default async function StaffTasksPage() {
  const [identity, { status, selected: store }] = await Promise.all([
    loadShellIdentity(),
    loadStoreContext(),
  ]);

  return (
    <AppShell
      active="ops"
      title="업무 지시"
      subtitle={store ? store.name : '직원에게 할 일 배정'}
      identity={identity}
      banner={<GraceBanner status={status} />}
    >
      {store ? (
        <StaffTaskBoard storeId={store.id} />
      ) : (
        <section className="pending-wiring">
          <p className="pending-wiring-what">아직 등록한 매장이 없습니다.</p>
          <p className="pending-wiring-owner">
            매장을 먼저 등록하면 직원에게 업무를 지시할 수 있습니다.
          </p>
        </section>
      )}
    </AppShell>
  );
}
