import type { Metadata } from 'next';
import { FeatureScreenShell } from '@/components/FeatureScreenShell';
import { MarginEntryForm } from '@/components/MarginEntryForm';
import { MarginTrendPanel } from '@/components/MarginTrendPanel';
import { loadMarginTrend } from '@/lib/feature-server';
import { parseMarginView } from '@/lib/feature-views';

/**
 * 마진 분석 (F05) — 데모 `W-MARGIN` (PLAN_49 M4 · `_설계브리프` §4.1 E4a).
 *
 * 🔴 **M2 Exit *"가입 → 등록 → 마진 열람 완주"* 가 도달하는 화면이다.** 여기가 없어서
 *    그 Exit 이 도달 불가였다(§7.5 D-2).
 *
 * 🔒 백엔드가 `calculation_status:'blocked'` 로 **판단을 거부**하면 숫자를 그리지 않는다.
 *    0원으로 채우면 계산 실패가 아니라 **틀린 계산**이 된다. 무엇이 없는지를 말한다.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '마진 분석' };

export default function MarginPage() {
  return (
    <FeatureScreenShell
      feature="F05"
      title="마진 분석"
      subtitle="직접원가 기준 · 오늘"
      parse={parseMarginView}
      /*
       * 🔴 **빈 상태가 권하던 길을 실제로 낸다** (PLAN_54 C2 Phase 4). 이 화면은 오래
       *    "POS 연동 또는 직접 입력" 이라 말했는데 직접 입력하는 경로가 제품에 없었다.
       */
      footer={async ({ storeId, businessDate }) => (
        <>
          {/*
           * 🔴 **"매출 분석" 이라 부르기 어려웠다** (PLAN_54 C2 Phase 5) — 기간 비교도
           *    추이도 없는 단일 시점 마진표였다.
           * 🔒 추이는 **곁들이**다. 못 읽으면 그 구획만 빠지고 오늘 마진은 그대로 뜬다.
           */}
          <MarginTrendPanel payload={await loadMarginTrend(storeId, businessDate)} />
          <MarginEntryForm storeId={storeId} businessDate={businessDate} />
        </>
      )}
    />
  );
}
