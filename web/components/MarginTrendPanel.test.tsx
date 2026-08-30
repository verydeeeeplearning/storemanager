/**
 * 추이 구획의 **렌더** (PLAN_54 C2 Phase 5 · x4 하네스).
 *
 * 🔴 자료가 없는 날을 0 막대로 그리면 점주는 **없었던 폭락**을 본다.
 */
import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { MarginTrendPanel } from './MarginTrendPanel';

const PAYLOAD = {
  data: {
    points: [
      { business_date: '2026-08-20', total_sales_krw: null, direct_cost_margin_rate: null },
      { business_date: '2026-08-21', total_sales_krw: 80000, direct_cost_margin_rate: 0.7 },
      { business_date: '2026-08-22', total_sales_krw: 100000, direct_cost_margin_rate: 0.65 },
    ],
    comparison: {
      previous_business_date: '2026-08-21',
      sales_delta_krw: 20000,
      margin_rate_delta_pp: -5,
    },
  },
};

describe('MarginTrendPanel', () => {
  it('🔒 못 읽으면 아무것도 그리지 않는다 — 빈 상자는 "추이가 없다" 로 읽힌다', () => {
    const { container } = render(<MarginTrendPanel payload={null} />);
    expect(container.querySelector('.margin-trend')).toBeNull();
  });

  it('"늘었나 줄었나" 를 문장으로 낸다', () => {
    render(<MarginTrendPanel payload={PAYLOAD} />);
    expect(screen.getByText(/20,000원 늘었습니다/)).toBeTruthy();
  });

  it('🔴 자료 없는 날은 빈 막대이고, 몇 날이 비었는지 말한다', () => {
    const { container } = render(<MarginTrendPanel payload={PAYLOAD} />);

    const empty = container.querySelectorAll('.margin-trend-bar[data-empty="true"]');
    expect(empty).toHaveLength(1);
    expect(screen.getByText(/1일은 자료가 없어 비워 뒀습니다/)).toBeTruthy();
    // 🔒 0원이라 말하지 않는다.
    expect(screen.getByText(/08-20 자료 없음/)).toBeTruthy();
  });

  it('🔒 막대만 두지 않는다 — 값이 글자로도 남아야 낭독기가 읽는다', () => {
    render(<MarginTrendPanel payload={PAYLOAD} />);
    expect(screen.getByText(/08-22 100,000원/)).toBeTruthy();
  });
});
