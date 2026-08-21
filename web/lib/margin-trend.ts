/**
 * 마진·매출 **추이**의 정규화 뷰 (PLAN_54 C2 Phase 5).
 *
 * 🔴 이 화면을 "매출 분석" 이라 부르기 어려웠다 — 매출 금액도(Phase 1 에서 붙였다),
 *    기간 비교도, 추이도 없는 **단일 시점 마진표**였다.
 *
 * 🔒 **자료가 없는 날을 0 으로 그리지 않는다.** 휴무일과 "매출이 0원인 날" 은 다르다.
 *    0 으로 채우면 막대가 바닥을 찍고 점주는 **없었던 폭락**을 본다. 백엔드도 그래서
 *    `null` 을 준다 — 화면이 그것을 0 으로 접으면 그 정직함이 사라진다.
 */

export type TrendPoint = {
  readonly date: string;
  /** 자료가 없으면 `null`. 🔒 0 이 아니다. */
  readonly salesKrw: number | null;
  readonly marginRate: number | null;
};

export type TrendView = {
  readonly points: TrendPoint[];
  /** "얼마나 움직였나" 한 문장. 비교할 것이 없으면 `null`. */
  readonly comparison: string | null;
  /** 자료가 없던 날 수 — 숨기지 않고 말한다. */
  readonly quietDays: number;
};

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function money(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}

export function parseTrendView(payload: unknown): TrendView | null {
  const data = record(record(payload)?.data);
  if (!data || !Array.isArray(data.points)) return null;

  const points: TrendPoint[] = data.points.flatMap((raw) => {
    const row = record(raw);
    if (!row || typeof row.business_date !== 'string') return [];
    return [
      {
        date: row.business_date,
        salesKrw: money(row.total_sales_krw),
        marginRate: money(row.direct_cost_margin_rate),
      },
    ];
  });

  return {
    points,
    comparison: comparisonSentence(record(data.comparison)),
    quietDays: points.filter((point) => point.salesKrw === null).length,
  };
}

/**
 * **"늘었나 줄었나"** 한 문장.
 *
 * 🔒 숫자만 나열하면 그 질문에 답하지 못한다 — 그러라고 만든 기능이다.
 * 🔒 비교 대상이 **바로 어제가 아닐 수 있다**(휴무). 어느 날과 견줬는지 함께 말한다 —
 *    안 말하면 점주는 어제와 비교한 줄로 읽는다.
 */
function comparisonSentence(comparison: Record<string, unknown> | null): string | null {
  if (!comparison) return null;
  const sales = money(comparison.sales_delta_krw);
  const rate = money(comparison.margin_rate_delta_pp);
  const previous =
    typeof comparison.previous_business_date === 'string' ? comparison.previous_business_date : null;
  if (sales === null || rate === null || previous === null) return null;

  const salesWord =
    sales === 0
      ? '매출은 같습니다'
      : `매출 ${Math.abs(sales).toLocaleString('ko-KR')}원 ${sales > 0 ? '늘었습니다' : '줄었습니다'}`;
  const rateWord =
    Math.abs(rate) < 0.05
      ? '마진율은 거의 같습니다'
      : `마진율 ${Math.abs(rate).toFixed(1)}%p ${rate > 0 ? '올랐습니다' : '내렸습니다'}`;
  return `${previous} 대비 ${salesWord} · ${rateWord}`;
}

/**
 * 막대 높이 (0~1). 🔒 자료가 없는 날은 `null` — 높이 0 은 "매출 0원" 이라는 주장이다.
 *
 * ⚠️ 모든 날이 같은 값이면 전부 최대 높이다. 0 으로 눕히면 "변화가 없다" 가
 *    "아무것도 없다" 로 보인다.
 */
export function barHeights(points: readonly TrendPoint[]): (number | null)[] {
  const values = points.map((point) => point.salesKrw).filter((value): value is number => value !== null);
  if (values.length === 0) return points.map(() => null);
  const max = Math.max(...values);
  if (max <= 0) return points.map((point) => (point.salesKrw === null ? null : 0));
  return points.map((point) => (point.salesKrw === null ? null : point.salesKrw / max));
}
