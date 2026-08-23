import { DeepSurfaceState } from '@/components/DeepSurfaceState';
import { FeatureViewPanel } from '@/components/FeatureViewPanel';
import { loadStoreScopedRead } from '@/lib/feature-server';
import { parseOrderProposalsView } from '@/lib/order-proposal';

/**
 * 만들어 둔 **발주안 목록** (PLAN_54 C8 Phase 5 · PLAN_18 Ph1).
 *
 * 🔴 목록도 상세도 백엔드·BFF 가 **둘 다 있었는데 부르는 화면이 0장**이었다. 재고
 *    화면이 계산해 준 수량을 눌러 확정하거나 지난 발주안을 다시 볼 방법이 없었다.
 *
 * ⚠️ **아직 발주안을 만드는 문이 웹에 없다**(`POST /v1/ops/order-recommendations` 에
 *    BFF 가 없다 — C8 Phase 6 이 소유한다). 그래서 이 목록은 지금 비어 있는 것이
 *    정상이고, 그 사실을 화면이 **직접 말한다** — 빈 목록은 *"없다"* 로 읽히지만
 *    실제로는 **"만들 문이 없다"** 이기 때문이다.
 *    센서: `test/harness/test_inventory_write_callers.py`.
 */
export async function OrderProposalSection({ storeId }: { storeId: string }) {
  const load = await loadStoreScopedRead(
    '/v1/ops/order-recommendations',
    storeId,
    parseOrderProposalsView,
  );

  return (
    <>
      <h2 className="pending-wiring-what">발주안</h2>
      {load.kind === 'ok' ? <FeatureViewPanel view={load.data} /> : <DeepSurfaceState load={load} />}
      {load.kind === 'ok' && load.data.items.length === 0 && (
        <p className="reg-hint">
          발주안을 만드는 화면은 아직 준비 중입니다. 위의 발주 후보가 지금 계산된 수량입니다.
        </p>
      )}
    </>
  );
}
