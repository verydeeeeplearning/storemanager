import type { Metadata } from 'next';
import { AppShell } from '@/components/AppShell';
import { ChecklistJudgmentBoard } from '@/components/ChecklistJudgmentBoard';
import { InspectionSessionList } from '@/components/InspectionSessionList';
import { DeepSurfaceState } from '@/components/DeepSurfaceState';
import { GraceBanner } from '@/components/GraceBanner';
import { loadChecklistBoard, seoulToday } from '@/lib/ops-deep-server';
import { loadShellIdentity } from '@/lib/shell-identity';
import { loadStoreContext } from '@/lib/store-context-server';

/**
 * 체크리스트 예외 · 판정 현황 — F02 (PLAN_49 M4 · 데모 `W-CHK`).
 *
 * 🔒 영업일은 **서울 기준**으로 잡는다. UTC 로 자르면 한국 자정~09시 사이에 어제 날짜를
 *    조회하게 되고, 화면은 "오늘 제출된 체크가 없다"고 말한다 — 조용히 틀린다.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '체크리스트 현황' };

export default async function ChecklistStatusPage() {
  // 🔒 **선택된 매장**이다. `stores[0]` 를 쓰면 다점포 점주가 2호점을 영원히 못 본다(`E0`).
  const [identity, { status, selected: store }] = await Promise.all([
    loadShellIdentity(),
    loadStoreContext(),
  ]);
  const businessDate = seoulToday();
  const board = store ? await loadChecklistBoard(store.id, businessDate) : null;

  return (
    <AppShell
      active="ops"
      title="체크리스트 현황"
      subtitle={store ? `${store.name} · ${businessDate}` : '예외 · 판정 현황'}
      identity={identity}
      banner={<GraceBanner status={status} />}
    >
      {board === null ? (
        <section className="pending-wiring">
          <p className="pending-wiring-what">아직 등록한 매장이 없습니다.</p>
          <p className="pending-wiring-owner">
            매장을 먼저 등록하면 체크리스트 현황을 볼 수 있습니다.
          </p>
        </section>
      ) : board.kind === 'ok' ? (
        <ChecklistJudgmentBoard board={board.data} />
      ) : (
        <DeepSurfaceState load={board} />
      )}

      {/* 🔴 C5 Phase 5 — 여기가 세션 상세로 들어가는 **유일한 문**이다. Phase 3 이 만든
          `/ops/sessions/[sessionId]` 에 링크하는 곳이 **0건**이라 주소를 직접 쳐야만
          도달할 수 있었다. 허브에서 "심화 화면 열기" 를 눌러 들어와도 거기서 끝이었다.

          🔒 위 보드와 **다른 것을 읽는다.** 보드는 `daily-status`(다른 서비스)이고 이쪽은
             점검 세션이다. 둘을 한 덩어리로 그리면 어느 쪽이 비었는지 구별할 수 없다. */}
      {store ? <InspectionSessionList storeId={store.id} /> : null}
    </AppShell>
  );
}
