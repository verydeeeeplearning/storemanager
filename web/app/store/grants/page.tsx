import type { Metadata } from 'next';
import { FeatureScreenShell } from '@/components/FeatureScreenShell';
import { parseGrantView } from '@/lib/feature-views';

/**
 * 지원사업 (F06) — 데모 `W-GRANT` (PLAN_49 M4 · `_설계브리프` §4.1 E4c).
 *
 * ⚠️ `/v1/grants/matches` 는 **PLAN_40 게이트 대상이 아니다**(`required_plan40_flag` = null).
 *    준비실(dossier)만 `F06_DOSSIER_ROOM` 이 막는다 — 둘을 한 게이트로 접지 않는다.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '지원사업' };

export default function GrantsPage() {
  return (
    <FeatureScreenShell
      feature="F06"
      title="지원사업"
      subtitle="적합 공고 매칭"
      parse={parseGrantView}
    />
  );
}
