import type { Metadata } from 'next';

import { CaseDetailShell } from '@/components/CaseDetailShell';
import { OrderProposalActions } from '@/components/OrderProposalActions';
import { InventoryOrderDemandForm } from '@/components/InventoryOrderDemandForm';
import { parseOrderProposalDetail } from '@/lib/order-proposal';

/**
 * 발주안 **상세** (PLAN_54 C8 Phase 5 · PLAN_18 Ph1).
 *
 * 🔒 조치는 **읽기에 성공했을 때만** 그린다(셸이 그렇게 넘겨준다). 판 번호를 모르면
 *    어떤 쓰기도 422 이고, 그때 버튼이 있는 것은 없는 것보다 나쁘다.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '발주안' };

export default async function OrderProposalPage({
  params,
}: {
  params: Promise<{ proposalId: string }>;
}) {
  const { proposalId } = await params;
  return (
    <CaseDetailShell
      caseId={proposalId}
      upstream="/v1/order-proposals"
      title="발주안"
      subtitle="제안 전용 · 주문하지 않음"
      back="/store/inventory"
      parse={parseOrderProposalDetail}
      footer={({ detail, storeId }) => (
        <>
          <OrderProposalActions proposalId={detail.id} order={detail.order} />
          <InventoryOrderDemandForm key={storeId} storeId={storeId} proposalId={detail.id} order={detail.order} />
        </>
      )}
    />
  );
}
