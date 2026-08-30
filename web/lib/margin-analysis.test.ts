import { describe, expect, it } from 'vitest';

import {
  breakEvenProgress,
  gapAmount,
  isMeaningfulGap,
  marginQuadrant,
  pareto,
  type MarginLine,
} from '@/lib/margin-analysis';

/**
 * 마진 해석 층 (PLAN_56 Phase 2).
 *
 * ## 무엇을 더하는가
 *
 * 백엔드는 이미 줄마다 판매량·판매가·단가·매출·재료비·마진·마진율·구역을 보낸다.
 * 화면은 그중 넷만 그렸다(실측 2026-08-25). 여기는 **그 위에 얹는 해석**이다 —
 * 계산이 아니라 **주어진 값의 재배열**이다(PLAN_56 §2.1: 웹은 새 사실을 만들지 않는다).
 *
 * | 함수 | 무엇을 답하나 |
 * |---|---|
 * | `gapAmount` | *"표준보다 4.2%p 낮다"* 가 **하루 얼마인가** |
 * | `pareto` | **상위 몇 개**가 마진의 대부분을 만드나 |
 * | `marginQuadrant` | 어느 메뉴가 **스타/문제아**인가 |
 */

/**
 * 🔒 **변동비를 아직 안 넣은 매장**의 모양이다 (PLAN_56 Phase 3).
 *
 * 🔴 그래도 이 줄들은 표·파레토·사분면에 **그대로 남는다** — 마진은 재료비만으로도
 *    옳은 숫자이기 때문이다. 여기가 `null` 이라고 줄이 사라지면 그것이 결함이다.
 */
const NO_CONTRIBUTION = {
  variableCost: null,
  variableCostBreakdown: null,
  contribution: null,
  contributionRate: null,
} as const;

const LINES: MarginLine[] = [
  { id: 'a', name: '아메리카노', unitsSold: 120, sellPrice: 4_000, unitCost: 1_424, sales: 480_000, ingredientCost: 175_845, margin: 304_155, rate: 0.644, zone: 'healthy', costBasis: 'menu_cost', costRef: 'menu_costs:x', salesRefs: ['sales:x'], ...NO_CONTRIBUTION },
  { id: 'b', name: '카페라떼', unitsSold: 80, sellPrice: 4_500, unitCost: 1_687, sales: 360_000, ingredientCost: 157_608, margin: 202_392, rate: 0.625, zone: 'healthy', costBasis: 'menu_cost', costRef: 'menu_costs:x', salesRefs: ['sales:x'], ...NO_CONTRIBUTION },
  { id: 'c', name: '크루아상', unitsSold: 20, sellPrice: 6_500, unitCost: 3_055, sales: 130_000, ingredientCost: 61_056, margin: 68_944, rate: 0.53, zone: 'thin', costBasis: 'menu_cost', costRef: 'menu_costs:x', salesRefs: ['sales:x'], ...NO_CONTRIBUTION },
  { id: 'd', name: '바닐라라떼', unitsSold: 40, sellPrice: 5_000, unitCost: 1_910, sales: 200_000, ingredientCost: 76_400, margin: 123_600, rate: 0.618, zone: 'healthy', costBasis: 'menu_cost', costRef: 'menu_costs:x', salesRefs: ['sales:x'], ...NO_CONTRIBUTION },
];

describe('gapAmount — %p 를 금액으로', () => {
  it('표준 격차를 오늘 매출에 곱해 하루 금액으로 만든다', () => {
    // 🔒 "4.2%p 낮다" 는 그 자체로는 결정을 못 만든다. 하루 얼마인지가 결정을 만든다.
    // 🔒 **부호를 유지한다** — 음수는 "그만큼 덜 남았다". 화면이 `Math.abs` 로 절대값을
    //    떼어 "메우면 +68,565원" 이라고 말하는 것은 표현의 몫이고, 값은 사실대로 둔다.
    expect(gapAmount({ deltaPp: -4.2, sales: 1_632_500 })).toBe(-68_565);
  });

  it('표준보다 높으면 양수 — 부호를 잃지 않는다', () => {
    expect(gapAmount({ deltaPp: 2.5, sales: 1_000_000 })).toBe(25_000);
  });

  it('🔒 비교 기준이 없으면 `null` — 0 이 아니다', () => {
    // 0 원으로 그리면 "격차가 없다" 는 거짓 신호다. 매장이 하나뿐인 점주가 그 경우다.
    expect(gapAmount({ deltaPp: null, sales: 1_000_000 })).toBeNull();
  });

  it('🔒 매출을 못 읽었으면 `null` — 0 매출에 곱해 0 을 내놓지 않는다', () => {
    expect(gapAmount({ deltaPp: -4.2, sales: null })).toBeNull();
  });
});

describe('pareto — 상위 몇 개가 대부분을 만드나', () => {
  it('마진 내림차순 + 누적 비율', () => {
    const rows = pareto(LINES);
    expect(rows.map((row) => row.line.name)).toEqual([
      '아메리카노',
      '카페라떼',
      '바닐라라떼',
      '크루아상',
    ]);
    expect(rows.at(-1)?.cumulative).toBeCloseTo(1, 6);
  });

  it('🔒 적자 줄(음수 마진)은 누적에서 제외한다', () => {
    /*
      🔴 음수를 누적에 섞으면 **누적이 100% 를 넘었다가 내려온다** — "상위 3개가 90%"
         같은 문장이 성립하지 않는다. 적자는 파레토가 답하는 질문(기여 순위)의 대상이
         아니라 별도 경고다.
    */
    const withLoss = [...LINES, { ...LINES[2], id: 'e', name: '적자메뉴', margin: -30_000, zone: 'loss' as const }];
    const rows = pareto(withLoss);
    expect(rows.map((row) => row.line.name)).not.toContain('적자메뉴');
    expect(rows.at(-1)?.cumulative).toBeCloseTo(1, 6);
  });

  it('줄이 없으면 빈 배열', () => {
    expect(pareto([])).toEqual([]);
  });
});

describe('marginQuadrant — 판매량 × 마진율', () => {
  it('중앙값 기준으로 네 구역에 배치한다', () => {
    const points = marginQuadrant(LINES);
    expect(points).not.toBeNull();
    expect(points).toHaveLength(4);
    expect(points?.map((point) => point.label)).toContain('아메리카노');
  });

  it('🔒 줄이 하나면 `null` — 중앙값이 자기 자신이라 구역이 무의미하다', () => {
    expect(marginQuadrant([LINES[0]])).toBeNull();
  });

  it('🔒 마진율이 전부 같으면 `null` — 세로축이 아무것도 가르지 못한다', () => {
    // 축 하나가 죽은 사분면은 "네 구역" 이라 말하면서 두 구역만 쓴다.
    const flat = LINES.map((line) => ({ ...line, rate: 0.6 }));
    expect(marginQuadrant(flat)).toBeNull();
  });
});

describe('breakEvenProgress — 손익분기까지 얼마 남았나', () => {
  it('목표와 오늘 매출의 차를 금액으로 낸다', () => {
    // 🔴 목표 금액만 그리면 *"그래서 오늘은?"* 에 답하지 못한다.
    const progress = breakEvenProgress({ target: 400_000, sales: 280_000 });
    expect(progress?.remaining).toBe(120_000);
    expect(progress?.reached).toBe(false);
  });

  it('🔒 넘었으면 음수가 아니라 0 이고 `reached` 가 그 사실을 말한다', () => {
    // "−12만원 남았다" 는 읽는 사람을 멈추게 한다.
    const progress = breakEvenProgress({ target: 400_000, sales: 520_000 });
    expect(progress?.remaining).toBe(0);
    expect(progress?.reached).toBe(true);
  });

  it('🔒 목표가 없거나 0 이하면 `null` — 나누지 않는다', () => {
    expect(breakEvenProgress({ target: null, sales: 280_000 })).toBeNull();
    expect(breakEvenProgress({ target: 400_000, sales: null })).toBeNull();
    expect(breakEvenProgress({ target: 0, sales: 280_000 })).toBeNull();
  });
});

describe('isMeaningfulGap — 적을 만한 격차인가', () => {
  it('🔴 0.0%p 로 반올림되는 격차에는 금액을 붙이지 않는다', () => {
    // 실측: 표준 원가 그대로인 매장이 "오늘 154원이 더 남았습니다" 라고 말했다.
    expect(isMeaningfulGap(0.04)).toBe(false);
    expect(isMeaningfulGap(-0.04)).toBe(false);
    expect(isMeaningfulGap(0)).toBe(false);
  });

  it('🔒 막대가 0.1%p 라고 말하는 순간부터 문장도 말한다 — 두 줄이 어긋나면 안 된다', () => {
    expect(isMeaningfulGap(0.05)).toBe(true);
    expect(isMeaningfulGap(-4.2)).toBe(true);
  });

  it('⚠️ 모르는 값은 "적을 만하다" 로 넘기지 않는다', () => {
    expect(isMeaningfulGap(null)).toBe(false);
    expect(isMeaningfulGap(Number.NaN)).toBe(false);
  });
});
