import { CompositionBar, DeltaBar } from '@/components/ui/charts';
import { breakEvenProgress, gapAmount, isMeaningfulGap } from '@/lib/margin-analysis';
import type { MarginAnalysisContext, MarginContribution } from '@/lib/margin-analysis';

/**
 * 오늘 매출이 **어디로 갔나**, 그리고 표준과 **얼마나 벌어졌나** (PLAN_56 Phase 2).
 *
 * ## 🔴 왜 이것이 필요한가
 *
 * 화면은 *"1,030,633원 (63.1%)"* 과 *"표준 67.3% · 표준 대비 4.2%p 낮습니다"* 를
 * 나란히 적고 있었다. 둘 다 참인데 **결정을 만들지 못한다** — 4.2%p 가 하루 얼마인지
 * 말하지 않기 때문이다. 백엔드는 `delta_pp` 와 `total_sales_krw` 를 둘 다 보내므로
 * **곱셈 한 번**이면 금액이 된다(PLAN_56 §0.4 원칙 ①: 절대값 → 비교값).
 *
 * 🔒 **조각은 입력이 정하는 것이지 우리가 정하는 것이 아니다.** 변동비를 안 넣은
 *    매장은 두 조각(재료비·마진)이고, 넣으면 **다섯 조각**이 된다(PLAN_56 Phase 3).
 *    없는 조각을 0원으로 그리지 않으므로, 화면이 *"변동비가 없다"* 고 말하는 일이 없다.
 *
 * 🔒 **또래가 없으면 격차 줄을 그리지 않는다.** 0%p 를 그리면 "표준과 같다" 는 거짓
 *    신호가 된다 — 매장이 하나뿐인 점주가 정확히 그 경우다.
 */
export function MarginBreakdown({ margin }: { margin: MarginAnalysisContext }) {
  const { totals, peer } = margin;
  const gap = gapAmount({ deltaPp: peer?.deltaPp ?? null, sales: totals.sales });

  return (
    <section className="margin-breakdown" aria-labelledby="margin-breakdown-title">
      <h2 id="margin-breakdown-title" className="pending-wiring-what">
        오늘 매출이 어디로 갔나
      </h2>

      {totals.sales !== null && totals.ingredientCost !== null && totals.margin !== null ? (
        <CompositionBar
          label="매출 구성"
          total={totals.sales}
          parts={compositionParts({
            sales: totals.sales,
            ingredientCost: totals.ingredientCost,
            margin: totals.margin,
            contribution: margin.contribution,
          })}
          caption={
            margin.contribution
              ? '인건비·임대료·수수료는 아직 빠진 값입니다.'
              : '인건비·임대료·수수료는 빠진 값입니다. 남는 돈이 아니라 재료비를 뺀 값입니다.'
          }
        />
      ) : (
        <p className="reg-hint">합계를 아직 읽지 못했습니다.</p>
      )}

      {margin.contribution ? (
        <BreakEvenLine contribution={margin.contribution} sales={totals.sales} />
      ) : null}

      {peer ? (
        <div className="margin-breakdown-gap">
          <DeltaBar
            label="다른 매장 중앙값 대비"
            value={peer.deltaPp}
            max={10}
            unit="%p"
            positiveIsGood
          />
          {/*
            🔴 **격차가 0.0%p 로 반올림되면 금액 줄을 그리지 않는다** (실측 2026-08-25).
               광안점은 표준 원가 그대로라 격차가 사실상 0인데, 화면은
               *"표준만큼 남겼다면 오늘 **154원**이 더 남았습니다"* 라고 말하고 있었다 —
               참이지만 **결정을 만들지 못하는 숫자**이고, 그런 숫자가 옆에 있으면 그
               화면의 다른 금액도 같은 무게로 읽힌다(PLAN_56 §0.4 원칙).
            ⚠️ 침묵하지 않는다 — 대신 *"표준과 사실상 같다"* 를 말한다.
          */}
          {gap === null || !isMeaningfulGap(peer.deltaPp) ? (
            <p className="reg-hint">
              오늘 마진은 다른 매장 {peer.storeCount}곳의 표준과 사실상 같습니다.
            </p>
          ) : (
            <p className="margin-breakdown-money">
              {gap < 0 ? (
                <>
                  표준만큼 남겼다면 오늘 <strong>{Math.abs(gap).toLocaleString('ko-KR')}원</strong>이
                  더 남았습니다.
                </>
              ) : (
                <>
                  표준보다 오늘 <strong>{gap.toLocaleString('ko-KR')}원</strong>을 더 남겼습니다.
                </>
              )}
              <span className="reg-hint"> · 다른 매장 {peer.storeCount}곳 기준</span>
            </p>
          )}
        </div>
      ) : (
        /* 🔒 비교 대상이 없다는 것을 말한다 — 침묵하면 "표준과 같다" 로 읽힌다. */
        <p className="reg-hint">
          오늘 마진이 계산된 다른 매장이 없어 표준과 비교하지 않았습니다.
        </p>
      )}
    </section>
  );
}

/**
 * 매출을 무엇으로 쪼갤 것인가.
 *
 * 🔴 **변동비가 없으면 두 조각이다.** 없는 조각을 0원으로 채우면 범례에 *"포장비 0원"*
 *    이 뜨고, 그것은 *"포장비가 안 든다"* 는 거짓이 된다.
 *
 * 🔒 **조각 합은 매출과 정확히 같아야 한다** — `CompositionBar` 가 어긋난 구성을
 *    정규화하지 않고 **거부**하기 때문이다. 그래서 마지막 조각(공헌이익)은 빼기로 구한다.
 */
function compositionParts({
  sales,
  ingredientCost,
  margin,
  contribution,
}: {
  sales: number;
  ingredientCost: number;
  margin: number;
  contribution: MarginContribution | null;
}) {
  const ingredient = { key: 'ingredient', label: '직접 재료비', value: ingredientCost, tone: 'wait' as const };
  if (!contribution || contribution.variableCost <= 0) {
    return [
      ingredient,
      { key: 'margin', label: '직접원가 기준 마진', value: margin, tone: 'done' as const },
    ];
  }
  return [
    ingredient,
    { key: 'variable', label: '부자재·포장', value: contribution.variableCost, tone: 'user' as const },
    {
      key: 'contribution',
      label: '공헌이익',
      // 🔒 `contribution.total` 을 쓰지 않는다 — 그것은 **입력된 메뉴들만**의 합이라
      //    매출 전체와 어긋나고, 그때 막대가 통째로 사라진다(합이 안 맞으면 거부).
      value: sales - ingredientCost - contribution.variableCost,
      tone: 'done' as const,
    },
  ];
}

/**
 * *"얼마를 팔아야 남나"* (PLAN_56 Phase 3).
 *
 * 🔴 **영업이익이라 부르지 않는다.** 우리는 고정비를 **뺀 적이 없다** — 점주가 적은
 *    고정비를 공헌이익률로 나눈 **추정**이고, 백엔드의 `forbidden_claims` 가 지금도
 *    `operating_profit` 을 금지한다. 허용된 것은 *신고 고정비 기준 손익분기 추정* 뿐이다.
 *
 * 🔒 **고정비를 안 적었으면 이 줄이 아예 없다.** 0원으로 그리면 손익분기가 0원이 되어
 *    *"이미 넘었습니다"* 라는 거짓이 된다.
 */
function BreakEvenLine({
  contribution,
  sales,
}: {
  contribution: MarginContribution;
  sales: number | null;
}) {
  const estimate = contribution.breakEven;
  const covered =
    contribution.coveredMenuCount < contribution.totalMenuCount ? (
      <span className="reg-hint">
        {' '}· 변동비를 적은 메뉴 {contribution.coveredMenuCount}/{contribution.totalMenuCount}개 기준
      </span>
    ) : null;

  if (!estimate) {
    return (
      <p className="reg-hint margin-breakeven">
        월 고정비(임대료·인건비·공과금 합계)를 적으면 하루 얼마를 팔아야 남는지 계산합니다.
      </p>
    );
  }

  const progress = breakEvenProgress({ target: estimate.dailySales, sales });
  return (
    <p className="margin-breakeven">
      {/*
        ⚠️ **두 문장을 갈랐다.** 한 문장에 `{조건 ? ' (월 기준)' : ''}` 을 끼우면 빈
           문자열일 때도 JSX 가 앞뒤 공백을 남겨 화면에 *"1,130,701원 을 팔면"* 이 뜬다
           (실측 2026-08-25 — 조사 앞의 빈칸은 한글에서 오식이다).
      */}
      {estimate.dailySales === null ? (
        <>한 달 <strong>{krw(estimate.monthlySales)}</strong>을 팔면 고정비까지 채웁니다.</>
      ) : (
        <>하루 <strong>{krw(estimate.dailySales)}</strong>을 팔면 고정비까지 채웁니다.</>
      )}
      {progress === null ? null : progress.reached ? (
        <> 오늘은 <strong>넘었습니다.</strong></>
      ) : (
        <> 오늘 <strong>{krw(progress.remaining)}</strong> 남았습니다.</>
      )}
      <span className="reg-hint"> · 입력한 월 고정비 {krw(estimate.monthlyFixedCost)} 기준 추정</span>
      {covered}
    </p>
  );
}

function krw(value: number): string {
  return `${value.toLocaleString('ko-KR')}원`;
}
