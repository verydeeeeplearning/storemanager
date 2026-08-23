import type { Metadata } from 'next';
import { FeatureScreenShell } from '@/components/FeatureScreenShell';
import { DemandForecastSection } from '@/components/DemandForecastSection';
import { InventoryEntryForm } from '@/components/InventoryEntryForm';
import { OrderProposalSection } from '@/components/OrderProposalSection';
import { parseInventoryView } from '@/lib/feature-views';

/**
 * 재고 · 발주 (F07) — 데모 `W-INV` (PLAN_49 M4 · `_설계브리프` §4.1 E4b).
 *
 * 🔒 **제안 전용이라는 사실을 화면에 남긴다**(`effect_capability`). 발주가 자동으로
 *    공급사에 전송된다고 오해하면, 점주는 확인하지 않고 넘어간다.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '재고 · 발주' };

export default function InventoryPage() {
  return (
    <FeatureScreenShell
      feature="F07"
      title="재고 · 발주"
      subtitle="발주 후보 · 제안 전용"
      parse={parseInventoryView}
      /*
       * 🔒 **저하 상태에서도 그린다** (PLAN_54 C8 Phase 4). 재고가 하나도 없을 때가
       *    입력이 가장 필요한 순간인데, 성공 분기에만 두면 정확히 그때 사라진다.
       */
      footer={({ storeId, businessDate, view }) => (
        <>
          {/* 🔒 예측은 **재고 바로 아래**에 둔다 (C8 Phase 7). 이 제품은 발주 수량을 두
              번 계산하는데(품목별 제안 · 매장 전체 예측) 나란히 본 적이 없었다. */}
          <DemandForecastSection storeId={storeId} />
          <InventoryEntryForm storeId={storeId} inventory={view?.inventory} />
          {/* 🔒 발주안 목록은 **재고 아래**에 둔다 (C8 Phase 5). 별도 화면으로 떼면
              재고를 보고 발주를 판단하는 한 걸음이 두 화면으로 갈라진다. */}
          <OrderProposalSection
            storeId={storeId}
            businessDate={businessDate}
            inventory={view?.inventory}
          />
        </>
      )}
    />
  );
}
