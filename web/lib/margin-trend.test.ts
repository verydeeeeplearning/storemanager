import { describe, expect, it } from 'vitest';

import { barHeights, parseTrendView } from '@/lib/margin-trend';

/**
 * 추이·기간 비교 (PLAN_54 C2 Phase 5).
 *
 * 🔴 이 화면을 "매출 분석" 이라 부르기 어려웠다 — 단일 시점 마진표였다.
 * 🔒 자료가 없는 날을 0 으로 그리면 점주는 **없었던 폭락**을 본다.
 */

const PAYLOAD = {
  data: {
    store_id: 's1',
    points: [
      {
        business_date: '2026-08-20',
        calculation_status: 'blocked',
        total_sales_krw: null,
        total_direct_cost_margin_krw: null,
        direct_cost_margin_rate: null,
      },
      {
        business_date: '2026-08-21',
        calculation_status: 'complete',
        total_sales_krw: 80000,
        total_direct_cost_margin_krw: 56000,
        direct_cost_margin_rate: 0.7,
      },
      {
        business_date: '2026-08-22',
        calculation_status: 'complete',
        total_sales_krw: 100000,
        total_direct_cost_margin_krw: 65000,
        direct_cost_margin_rate: 0.65,
      },
    ],
    comparison: {
      previous_business_date: '2026-08-21',
      sales_delta_krw: 20000,
      margin_rate_delta_pp: -5,
    },
  },
};

describe('parseTrendView', () => {
  it('봉투가 아니면 null — 못 읽음과 비어 있음을 섞지 않는다', () => {
    expect(parseTrendView(null)).toBeNull();
    expect(parseTrendView({ data: {} })).toBeNull();
  });

  it('🔴 자료가 없는 날은 null 이다 — 0 이 아니다', () => {
    const view = parseTrendView(PAYLOAD)!;
    expect(view.points[0]).toEqual({ date: '2026-08-20', salesKrw: null, marginRate: null });
    expect(view.quietDays).toBe(1);
  });

  it('🔒 "늘었나 줄었나" 에 문장으로 답한다', () => {
    const sentence = parseTrendView(PAYLOAD)!.comparison!;
    expect(sentence).toContain('20,000원 늘었습니다');
    expect(sentence).toContain('5.0%p 내렸습니다');
  });

  it('🔒 어느 날과 견줬는지 말한다 — 휴무 때문에 어제가 아닐 수 있다', () => {
    expect(parseTrendView(PAYLOAD)!.comparison).toContain('2026-08-21');
  });

  it('변화가 없으면 "같다" 고 말한다 — 0 을 그대로 쓰면 문장이 이상해진다', () => {
    const sentence = parseTrendView({
      data: {
        points: [],
        comparison: {
          previous_business_date: '2026-08-21',
          sales_delta_krw: 0,
          margin_rate_delta_pp: 0,
        },
      },
    })!.comparison!;
    expect(sentence).toContain('매출은 같습니다');
    expect(sentence).toContain('거의 같습니다');
  });

  it('비교가 없으면 null — 0 을 그리면 "변화 없음" 이라는 거짓 주장이다', () => {
    const view = parseTrendView({ data: { points: [], comparison: null } })!;
    expect(view.comparison).toBeNull();
  });
});

describe('barHeights', () => {
  it('가장 큰 날이 1 이고 나머지는 비율이다', () => {
    const view = parseTrendView(PAYLOAD)!;
    expect(barHeights(view.points)).toEqual([null, 0.8, 1]);
  });

  it('🔒 자료 없는 날은 높이가 없다 — 0 은 "매출 0원" 이라는 주장이다', () => {
    expect(barHeights([{ date: 'd', salesKrw: null, marginRate: null }])).toEqual([null]);
  });

  it('전부 자료가 없으면 전부 없음이다', () => {
    expect(
      barHeights([
        { date: 'a', salesKrw: null, marginRate: null },
        { date: 'b', salesKrw: null, marginRate: null },
      ]),
    ).toEqual([null, null]);
  });

  it('⚠️ 모든 날이 같으면 전부 최대다 — 0 으로 눕히면 "변화 없음" 이 "아무것도 없음" 이 된다', () => {
    expect(
      barHeights([
        { date: 'a', salesKrw: 5000, marginRate: 0.5 },
        { date: 'b', salesKrw: 5000, marginRate: 0.5 },
      ]),
    ).toEqual([1, 1]);
  });
});
