import type { Metadata } from 'next';
import { CaseDetailShell } from '@/components/CaseDetailShell';
import { parseIncidentDetail } from '@/lib/case-detail';

/**
 * 사고 상세 (F09) — PLAN_54 C7 Phase 2.
 *
 * 🔒 **행동이 없다.** 종결·연락은 승인 경계를 지나는 별도 걸음이라(C7 Phase 3) 그 배선
 *    없이 버튼만 두면 점주에게 100% 실패하는 자리를 만든다.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '사고 상세' };

export default async function IncidentDetailPage({
  params,
}: {
  params: Promise<{ incidentId: string }>;
}) {
  const { incidentId } = await params;
  return (
    <CaseDetailShell
      caseId={incidentId}
      upstream="/v1/incidents"
      title="사고 상세"
      subtitle="접수된 사실과 처리 상태"
      back="/store/incidents"
      parse={parseIncidentDetail}
    />
  );
}
