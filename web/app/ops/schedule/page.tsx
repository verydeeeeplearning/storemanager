import type { Metadata } from 'next';
import { AppShell } from '@/components/AppShell';
import { DeepSurfaceState } from '@/components/DeepSurfaceState';
import { GraceBanner } from '@/components/GraceBanner';
import { ScheduleApprovalBoard } from '@/components/ScheduleApprovalBoard';
import { dayRange, loadScheduleBoard } from '@/lib/ops-deep-server';
import { loadShellIdentity } from '@/lib/shell-identity';
import { loadStoreContext } from '@/lib/store-context-server';

/**
 * 근무표 확정 — F03 승인 경계 (PLAN_49 M4 · 데모 `W-SCHED`).
 *
 * 🔒 매장이 없으면 조회 자체를 하지 않는다. `store_id` 없이 부르면 400 이 나고, 그것이
 *    화면에는 "불러오지 못함"으로 보여 실제 원인(등록된 매장 없음)이 가려진다.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '근무표 확정' };

export default async function SchedulePage() {
  // 🔒 **선택된 매장**이다. `stores[0]` 를 쓰면 다점포 점주가 2호점을 영원히 못 본다(`E0`).
  const [identity, { status, selected: store }] = await Promise.all([
    loadShellIdentity(),
    loadStoreContext(),
  ]);
  const board = store ? await loadScheduleBoard(store.id, dayRange(14)) : null;

  return (
    <AppShell
      active="ops"
      title="근무표 확정"
      subtitle={store ? `${store.name} · 앞으로 14일` : '근무표 승인 경계'}
      identity={identity}
      banner={<GraceBanner status={status} />}
    >
      {board === null ? (
        <section className="pending-wiring">
          <p className="pending-wiring-what">아직 등록한 매장이 없습니다.</p>
          <p className="pending-wiring-owner">매장을 먼저 등록하면 근무표를 볼 수 있습니다.</p>
        </section>
      ) : board.kind === 'ok' ? (
        <ScheduleApprovalBoard board={board.data} />
      ) : (
        <DeepSurfaceState load={board} />
      )}
    </AppShell>
  );
}
