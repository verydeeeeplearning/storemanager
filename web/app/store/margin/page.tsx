import type { Metadata } from 'next';
import { FeatureScreenShell } from '@/components/FeatureScreenShell';
import { FeatureViewNotes, FeatureViewPanel } from '@/components/FeatureViewPanel';
import { MarginBreakdown } from '@/components/MarginBreakdown';
import { MarginMenuBoard } from '@/components/MarginMenuBoard';
import { MarginEntryForm } from '@/components/MarginEntryForm';
import { MarginObserveAction } from '@/components/MarginObserveAction';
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
       * 🔴 **화면이 백엔드보다 얇았다** (PLAN_56 Phase 2). 줄마다 오는 13필드 중
       *    넷만 그려서, *"원가도 쪼갤 수 있잖아"* 에 답할 재료가 **이미 있는데** 없어
       *    보였다. 이제 표가 열 열이고, 한 줄을 펼치면 그 메뉴 한 잔의 원가 구성이
       *    나온다(PLAN_56 §0.4.1 — 도넛이 옳은 유일한 자리).
       *
       * 🔒 해석 맥락이 없으면(계산이 막혔거나 줄이 전부 불완전) **generic 목록으로
       *    떨어진다.** 그림을 먼저 그리면 근거 없는 그림이 된다.
       */
      body={(view) =>
        view.margin && view.margin.lines.length > 0 ? (
          <>
            {/* 🔒 **주석을 먼저 그린다.** 제외된 비용·합계 범위·자료 충실도는
                숫자가 무엇인지 말하는 층이라, 그림보다 앞에 있어야 한다 —
                뒤에 두면 사람이 그림을 먼저 읽고 그 다음에 단서를 읽는다. */}
            {/* ⚠️ 제목을 갈아 끼운다 — 백엔드 헤드라인이 `메뉴별 마진` 이라 아래 표
                제목과 **같은 말**이 된다. 이 카드가 말하는 것은 오늘 합계와 그 단서다. */}
            <FeatureViewNotes view={view} headline="오늘 마진" />
            <MarginBreakdown margin={view.margin} />
            <MarginMenuBoard margin={view.margin} />
          </>
        ) : (
          <FeatureViewPanel view={view} />
        )
      }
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
          {/*
           * 🔴 **화면이 문제를 보여 주고 거기서 끝났다** (PLAN_54 C2 Phase 6). 근거를
           *    남기는 엔드포인트도 알림함 카드 투영도 완성돼 있었는데 부르는
           *    production 코드가 0곳이었다.
           * 🔒 **맨 뒤다.** 보고 → (모자라면) 채우고 → 남긴다. 기록은 되돌릴 수 없으므로
           *    입력을 고칠 자리보다 앞에 두지 않는다.
           */}
          <MarginObserveAction storeId={storeId} businessDate={businessDate} />
        </>
      )}
    />
  );
}
