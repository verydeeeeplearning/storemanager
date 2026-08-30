import type { Metadata } from 'next';
import { CaseDetailShell } from '@/components/CaseDetailShell';
import { IncidentCloseForm } from '@/components/IncidentCloseForm';
import { parseIncidentDetail } from '@/lib/case-detail';

/**
 * 사고 상세 (F09) — PLAN_54 C7 Phase 2.
 *
 * 🔒 **여는 조치는 상태기계가 허락하는 하나뿐이다** (C7 Phase 3): `reported` → 확인,
 *    확인된 사고 → 종결, 종결된 사고 → 다시 열기. 대응 절차 단계 기록은 **검토된 런북이
 *    있어야** 열리는데 이 배포에는 없어서(`runbookBlocker`) 버튼을 만들지 않는다 —
 *    만들면 100% 409 다.
 *
 * 🔒 **외부 연락은 여전히 없다.** 119·업체 연락은 사람이 직접 한다.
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
      footer={({ storeId, detail }) => (
        <IncidentCloseForm
          incidentId={detail.id}
          storeId={storeId}
          version={detail.version}
          stateCode={detail.stateCode}
        />
      )}
    />
  );
}
