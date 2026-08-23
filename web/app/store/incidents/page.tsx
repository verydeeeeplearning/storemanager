import type { Metadata } from 'next';
import { FeatureScreenShell } from '@/components/FeatureScreenShell';
import { parseListView } from '@/lib/feature-views';

/**
 * 사고 현황 (F09) — 데모 ID `W-INCIDENT` *(임시)* (PLAN_49 M4).
 *
 * ⚠️ **웹 설계 정본에 F09 화면이 없다.** 데모 웹 26장에 대응 ID 가 없고 앱 `A-INCIDENT`
 *    뿐이다(접수는 직원이 하고 점주는 현황을 본다). 그런데 entitlements 는 F09 를 돌려주므로
 *    화면이 없으면 `/store` 에 **누를 수 없는 항목**이 남는다. 웹 정본이 생기면 ID 를
 *    그것으로 교체한다 — 지금 이름은 레지스트리와 이 파일 두 곳에만 있다.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '사고 현황' };

export default function IncidentsPage() {
  return (
    <FeatureScreenShell
      feature="F09"
      title="사고 현황"
      subtitle="접수된 사고와 처리 상태"
      parse={(payload) =>
        parseListView(payload, { empty: '접수된 사고가 없습니다.', ready: '사고', detailPath: '/store/incidents' })
      }
    />
  );
}
