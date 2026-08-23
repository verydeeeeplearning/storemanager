import type { Metadata } from 'next';
import { CaseDetailShell } from '@/components/CaseDetailShell';
import { parseCustomerCaseDetail } from '@/lib/case-detail';

/**
 * 문의 상세 (F08) — PLAN_54 C7 Phase 2.
 *
 * 🔒 **답변을 쓰거나 게시하지 않는다.** 초안 승인은 C7 Phase 4 가 소유한다.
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
    />
  );
}
