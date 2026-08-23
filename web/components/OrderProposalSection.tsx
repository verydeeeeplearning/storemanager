import { DeepSurfaceState } from '@/components/DeepSurfaceState';
import { OrderProposalStart } from '@/components/OrderProposalStart';
import { FeatureViewPanel } from '@/components/FeatureViewPanel';
import { loadStoreScopedRead } from '@/lib/feature-server';
import type { InventoryEntryContext } from '@/lib/feature-views';
import { parseOrderProposalsView } from '@/lib/order-proposal';

/**
 * 만들어 둔 **발주안 목록** (PLAN_54 C8 Phase 5 · PLAN_18 Ph1).
 *
 * 🔴 목록도 상세도 백엔드·BFF 가 **둘 다 있었는데 부르는 화면이 0장**이었다. 재고
 *    화면이 계산해 준 수량을 눌러 확정하거나 지난 발주안을 다시 볼 방법이 없었다.
 *
 * 🔴 **만드는 문은 C8 Phase 6 에서 열었다.** 그전까지 이 목록은 영원히 비어 있었고,
 *    빈 목록은 *"발주할 것이 없다"* 로 읽혔다 — 실제로는 **만들 문이 없었다.**
 *    센서: `test/harness/test_inventory_write_callers.py`.
 */
export async function OrderProposalSection({
  storeId,
  businessDate,
  inventory,
}: {
  storeId: string;
  businessDate: string;
  inventory: InventoryEntryContext | undefined;
}) {
  const load = await loadStoreScopedRead(
    '/v1/ops/order-recommendations',
    storeId,
    parseOrderProposalsView,
  );

  return (
    <>
      <h2 className="pending-wiring-what">발주안</h2>
      {load.kind === 'ok' ? <FeatureViewPanel view={load.data} /> : <DeepSurfaceState load={load} />}
      <OrderProposalStart storeId={storeId} businessDate={businessDate} inventory={inventory} />
    </>
  );
}
