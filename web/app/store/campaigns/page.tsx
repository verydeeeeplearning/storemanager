import type { Metadata } from 'next';
import { FeatureScreenShell } from '@/components/FeatureScreenShell';
import { parseCampaignView } from '@/lib/feature-views';

/**
 * 캠페인 (F10) — 데모 `W-CAMP` (PLAN_49 M4 · `_설계브리프` §4.1 E4e).
 *
 * 🔒 **인과 주장을 흘리지 않는다.** 백엔드가 `causal_claim_allowed:false` 를 줄 때
 *    "이걸 하면 매출이 오른다"로 읽히면, 점주는 상관을 인과로 믿고 돈을 쓴다.
 *    한계를 화면에 명시한다.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '캠페인' };

export default function CampaignsPage() {
  return (
    <FeatureScreenShell
      feature="F10"
      title="캠페인"
      subtitle="기회 관찰 · preview only"
      parse={parseCampaignView}
    />
  );
}
