import { describe, expect, it } from 'vitest';

import {
  describeGap,
  formatKrw,
  parseTaxHandoff,
  periodProblems,
  previousMonthPeriod,
  taxHandoffFailureMessage,
  taxHandoffQuery,
} from './tax-handoff';

const STORE = 'aaaaaaaa-1111-4111-8111-111111111111';

function body(overrides: Record<string, unknown> = {}) {
  return {
    store_id: STORE,
    period_start: '2026-09-01',
    period_end: '2026-09-30',
    format_key: 'tax-handoff-csv-v1',
    file_name: 'tax-handoff-2026-09-01_2026-09-30.csv',
    content_sha256: 'a'.repeat(64),
    byte_size: 1234,
    columns: ['일자'],
    max_period_days: 62,
    row_count: 2,
    totals: {
      day_count: 30,
      days_with_sales: 20,
      sales_krw: 1_000_000,
      observed_amount_krw: null,
      direct_ingredient_cost_krw: 300_000,
      variable_cost_krw: 0,
      purchase_krw: 0,
      purchase_line_count: 0,
    },
    gaps: [{ code: 'no_sales_day:2026-09-03', detail: 'x' }],
    rows: [
      {
        business_date: '2026-09-01',
        section: '매출',
        item: '라떼 (latte)',
        quantity: 2,
        amount_krw: 10000,
        compare_amount_krw: null,
        basis: '판매가',
        evidence: '',
        memo: '',
      },
    ],
    rows_truncated: false,
    professional_review_done: false,
    external_effect_count: 0,
    ...overrides,
  };
}

describe('세무 전달 파일 순수 규칙', () => {
  it('정상 응답을 읽고 모양이 틀린 응답은 거절한다', () => {
    expect(parseTaxHandoff(body())?.totals.sales_krw).toBe(1_000_000);
    expect(parseTaxHandoff(null)).toBeNull();
    expect(parseTaxHandoff(body({ totals: { day_count: 1 } }))).toBeNull();
    expect(parseTaxHandoff(body({ period_start: '2026-9-1' }))).toBeNull();
    expect(parseTaxHandoff(body({ rows: [{ section: 1 }] }))).toBeNull();
    expect(parseTaxHandoff(body({ gaps: [{ code: 1 }] }))).toBeNull();
  });

  it('전문가 검토가 끝났다는 응답은 받아들이지 않는다', () => {
    expect(parseTaxHandoff(body({ professional_review_done: true }))).toBeNull();
  });

  it('점검 코드를 문장으로 바꾸고 모르는 코드는 서버 설명을 쓴다', () => {
    expect(describeGap({ code: 'no_sales_day:2026-09-03', detail: 'x' })).toBe('매출 기록이 없는 날: 2026-09-03');
    expect(describeGap({ code: 'fixed_cost_not_set', detail: 'x' })).toBe('월 고정비가 설정되지 않음');
    expect(describeGap({ code: 'brand_new:1', detail: '서버 설명' })).toBe('서버 설명');
  });

  it('지난달 기간을 서울 날짜 기준으로 만든다', () => {
    expect(previousMonthPeriod('2026-10-10')).toEqual({ start: '2026-09-01', end: '2026-09-30' });
    expect(previousMonthPeriod('2026-01-05')).toEqual({ start: '2025-12-01', end: '2025-12-31' });
    expect(previousMonthPeriod('2024-03-01')).toEqual({ start: '2024-02-01', end: '2024-02-29' });
  });

  it('기간 입력을 서버와 같은 규칙으로 확인한다', () => {
    const today = '2026-10-10';
    expect(periodProblems('2026-09-01', '2026-09-30', today)).toEqual([]);
    expect(periodProblems('2026-09-30', '2026-09-01', today)).toHaveLength(1);
    expect(periodProblems('2026-09-01', '2026-10-11', today)).toHaveLength(1);
    expect(periodProblems('', '2026-09-01', today)).toHaveLength(1);
    // 양 끝을 포함해 62일은 허용하고 63일은 거절한다.
    expect(periodProblems('2026-08-10', '2026-10-10', today)).toEqual([]);
    expect(periodProblems('2026-08-09', '2026-10-10', today)).toHaveLength(1);
  });

  it('질의 문자열과 금액 표기', () => {
    expect(taxHandoffQuery(STORE, '2026-09-01', '2026-09-30')).toBe(
      `store_id=${STORE}&period_start=2026-09-01&period_end=2026-09-30`,
    );
    expect(formatKrw(1234567)).toBe('1,234,567원');
    expect(formatKrw(null)).toBe('');
  });

  it('실패 메시지는 상태별로 다르고 내부 코드를 드러내지 않는다', () => {
    expect(taxHandoffFailureMessage(403)).toContain('권한');
    expect(taxHandoffFailureMessage(422)).toContain('기간');
    expect(taxHandoffFailureMessage(500)).not.toMatch(/detail|undefined/);
  });
});
