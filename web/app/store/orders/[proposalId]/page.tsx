import type { Metadata } from 'next';

import { CaseDetailShell } from '@/components/CaseDetailShell';
import { parseOrderProposalDetail } from '@/lib/order-proposal';

/**
 * 발주안 **상세** (PLAN_54 C8 Phase 5 · PLAN_18 Ph1).
 *
 * 🔒 여기서 **행동을 만들지 않는다.** 발주서 내보내기·주문 기록·도착 기록은 C8 Phase 6
 *    이 소유한다. 배선 없이 버튼만 두면 점주가 100% 실패하는 자리를 만든다.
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
    />
  );
}
