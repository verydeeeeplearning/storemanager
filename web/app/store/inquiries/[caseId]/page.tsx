import type { Metadata } from 'next';
import { CaseDetailShell } from '@/components/CaseDetailShell';
import { CustomerFactCheck } from '@/components/CustomerFactCheck';
import { CustomerReplyForm } from '@/components/CustomerReplyForm';
import { parseCustomerCaseDetail } from '@/lib/case-detail';

/**
 * 문의 상세 (F08) — PLAN_54 C7 Phase 2.
 *
 * 🔒 **게시하지 않는다** (C7 Phase 4). 답변 초안을 저장하고, *사람이 직접 게시했다*는
 *    사실을 기록하고, 종결까지만 한다. 이 제품에는 리뷰 채널 커넥터가 없어서,
 *    화면이 "보냈습니다" 라고 말하면 그것이 가장 비싼 거짓말이 된다.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '문의 상세' };

export default async function InquiryDetailPage({
  params,
}: {
  params: Promise<{ caseId: string }>;
}) {
  const { caseId } = await params;
  return (
    <CaseDetailShell
      caseId={caseId}
      upstream="/v1/customer-cases"
      title="문의 상세"
      subtitle="접수 내용과 처리 상태"
      back="/store/inquiries"
      parse={parseCustomerCaseDetail}
      footer={({ storeId, detail }) => (
        <>
          {/* 🔒 사실 확인이 **답변보다 앞**이다 — 근거 없이 쓴 답변을 고치는 것보다
              묻고 쓰는 편이 싸다. 화면 순서가 그 순서를 권한다. */}
          <CustomerFactCheck storeId={storeId} context={detail.reply ?? null} />
          <CustomerReplyForm storeId={storeId} context={detail.reply ?? null} />
        </>
      )}
    />
  );
}
