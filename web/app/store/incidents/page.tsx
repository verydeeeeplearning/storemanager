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
        parseListView(payload, {
          empty: '접수된 사고가 없습니다.',
          ready: '사고',
          detailPath: '/store/incidents',
          /*
            🔴 **빈 화면이 한 문장 19자로 끝났다** (리뷰 B-10 · A-09). 같은 탭의
               `/store/inquiries` 는 108자에 등록 버튼까지 주는데 여기만 얕았고, 무엇보다
               **어디서 사고가 접수되는지** 말하지 않았다 — 허브 카드가 `사고 접수` 라고
               부르던 시절에는 그 침묵이 *"여기서 접수하는 줄 알았는데 못 한다"* 로 읽혔다.
            🔒 없는 기능을 지어내지 않는다. 접수는 직원 앱이 하고 이 화면은 **현황**이다.
          */
          emptyNotes: [
            { label: '사고는 어떻게 올라오나', value: '직원이 직원용 화면에서 접수하면 여기에 쌓입니다.' },
            { label: '급한 사고라면', value: '119·기관 신고는 이 앱이 대신하지 않습니다. 직접 신고해 주세요.' },
          ],
        })
      }
    />
  );
}
