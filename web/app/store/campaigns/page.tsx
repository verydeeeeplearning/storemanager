import type { Metadata } from 'next';
import { CampaignPlanSection } from '@/components/CampaignPlanSection';
import { FeatureScreenShell } from '@/components/FeatureScreenShell';
import { parseCampaignView } from '@/lib/feature-views';

/**
 * 캠페인 (F10) — 데모 `W-CAMP` (PLAN_49 M4 · `_설계브리프` §4.1 E4e).
 *
 * 🔒 **인과 주장을 흘리지 않는다.** 백엔드가 `causal_claim_allowed:false` 를 줄 때
 *    "이걸 하면 매출이 오른다"로 읽히면, 점주는 상관을 인과로 믿고 돈을 쓴다.
 *    한계를 화면에 명시한다.
 *
 * 🔒 **발송안까지 만들 수 있다** (PLAN_54 C7 Phase 7) — 다만 `status: 'preview'` 이고
 *    이 화면은 아무에게도 보내지 않는다. 실제 발송은 캠페인별 사전 승인 뒤 outbox 로만
 *    가능하다(PLAN_14).
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '캠페인' };

export default function CampaignsPage() {
  return (
    <FeatureScreenShell
      feature="F10"
      title="캠페인"
      subtitle="기회 관찰 · 미리보기만"
      parse={parseCampaignView}
      footer={({ storeId, businessDate, view }) => (
        <CampaignPlanSection storeId={storeId} businessDate={businessDate} plan={view?.plan} />
      )}
    />
  );
}
