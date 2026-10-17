import { describe, expect, it } from 'vitest';

import { parseLiveFeature } from './live-feature-types';

/**
 * `monitoring`(INT-01) 표면의 live 배선 — PLAN_47 Phase 3.
 *
 * 백엔드·BFF는 이미 있었고 **프론트만 정적**이었다:
 *   backend `/v1/ops/monitor` (internal_operations.py:1790)
 *   BFF     `/api/ops/monitor` (web/app/api/ops/monitor/route.ts)
 *   프론트   surfaces.ts 의 하드코딩된 metrics/sections
 *
 * ⚠️ 이 응답은 다른 live 표면과 **봉투가 다르다** — `{status, snapshot}`이지
 * `{data, data_source_mode, ...}`가 아니다. 그래서 `common()`을 타지 않고
 * `reviews`·`orders`처럼 자기 분기를 갖는다.
 */

const snapshot = (cells: unknown[], total: number | null = 2_840_000) => ({
  status: 'ok',
  snapshot: { tenant_id: 't1', total_sales_krw: total, autonomy_level: 'L0', cells },
});

const cell = (over: Record<string, unknown> = {}) => ({
  store_id: 's1', health_score: 0.82, fulfillment_rate: 0.91, sales_krw: 2_840_000, claims: 2, ...over,
});

describe('monitoring surface (INT-01)', () => {
  it('projects the ops monitor snapshot into cards', () => {
    const view = parseLiveFeature('monitoring', snapshot([cell(), cell({ store_id: 's2', claims: 0 })]));
    expect(view).not.toBeNull();
    expect(view!.cards).toHaveLength(2);
    expect(view!.cards[0].id).toBe('s1');
    expect(view!.metrics.map((m) => m.label)).toContain('매장');
  });

  it('reports read-only provenance — this endpoint has no effect capability', () => {
    const view = parseLiveFeature('monitoring', snapshot([cell()]));
    expect(view!.effectCapability).toBe('READ_ONLY_SURFACE');
    expect(view!.sourceMode).toBe('SERVER_PROJECTION');
  });

  it('accepts an empty tenant — zero stores is a real answer, not a parse failure', () => {
    const view = parseLiveFeature('monitoring', snapshot([]));
    expect(view).not.toBeNull();
    expect(view!.cards).toHaveLength(0);
  });

  it('refuses a cell that is missing its store id', () => {
    // 🔒 매장을 식별하지 못하는 셀을 그리면 어느 매장 숫자인지 모르는 카드가 나온다.
    expect(parseLiveFeature('monitoring', snapshot([cell({ store_id: null })]))).toBeNull();
  });

  it('refuses prototype/fixture payloads', () => {
    // 🔒 이 표면이 정적이었다는 사실 자체가 위험이다 — 프로토타입 값이 live 로 보이면 안 된다.
    expect(parseLiveFeature('monitoring', {
      status: 'ok',
      snapshot: { tenant_id: 't1', total_sales_krw: 1, autonomy_level: 'L0', cells: [], static_prototype: true },
    })).toBeNull();
  });

  it('refuses a response without a snapshot', () => {
    expect(parseLiveFeature('monitoring', { status: 'ok' })).toBeNull();
    expect(parseLiveFeature('monitoring', null)).toBeNull();
  });

  it('shows a non-numeric total as unavailable rather than zero', () => {
    // 🔒 금액 미상을 0원으로 그리면 "매출이 없었다"로 읽힌다.
    const view = parseLiveFeature('monitoring', snapshot([cell()], null));
    const total = view!.metrics.find((m) => m.label === '오늘 매출');
    expect(total!.value).not.toBe('0원');
  });
});

/**
 * P71-F044 — 기간을 고정한 지점 비교.
 *
 * 서버는 모든 매장을 같은 기간으로 비교하고, 그 기간에 자료가 없거나 일부만 있는 매장도
 * 응답에 남긴다. 화면은 그런 매장을 0%·0원·정상으로 그리면 안 된다.
 */
const periodSnapshot = (cells: unknown[], extra: Record<string, unknown> = {}) => ({
  status: 'ok',
  snapshot: {
    tenant_id: 't1',
    total_sales_krw: 300_000,
    autonomy_level: 'L0',
    period: { start: '2026-07-14', end: '2026-07-14' },
    metric_units: { fulfillment_rate: 'ratio', sales_krw: 'KRW', claims: 'count' },
    comparable_store_count: 1,
    excluded_store_count: 1,
    cells,
    ...extra,
  },
});

const comparableCell = (over: Record<string, unknown> = {}) => ({
  store_id: 's1', comparable: true, data_state: 'ok', health_score: 0.85, fulfillment_rate: 0.9,
  sales_krw: 300_000, claims: 1, missing_metrics: [], ...over,
});

const noDataCell = (over: Record<string, unknown> = {}) => ({
  store_id: 's2', comparable: false, data_state: 'no_data', health_score: null,
  fulfillment_rate: null, sales_krw: null, claims: null,
  missing_metrics: ['fulfillment_rate', 'sales_krw', 'claims'], ...over,
});

describe('monitoring surface — fixed-period comparison (F044)', () => {
  it('shows a store without data as 자료 없음, never as normal, 0% or 0원', () => {
    const view = parseLiveFeature('monitoring', periodSnapshot([comparableCell(), noDataCell()]));
    const card = view!.cards.find((item) => item.id === 's2')!;
    expect(card.status).toBe('자료 없음');
    expect(card.body).toContain('이행률');
    expect(card.body).toContain('매출');
    expect(card.body).not.toContain('0%');
    expect(card.body).not.toContain('0원');
    expect(card.status).not.toBe('정상');
  });

  it('lists a partly measured store with its values and what is missing', () => {
    const partial = noDataCell({
      data_state: 'partial', sales_krw: 777_000, missing_metrics: ['fulfillment_rate', 'claims'],
    });
    const view = parseLiveFeature('monitoring', periodSnapshot([comparableCell(), partial]));
    const card = view!.cards.find((item) => item.id === 's2')!;
    expect(card.status).toBe('일부 자료 없음');
    expect(card.body).toContain('777,000원');
    expect(card.body).toContain('이행률');
    expect(card.body).toContain('이의 건수');
  });

  it('names the comparison period and counts the stores left out', () => {
    const view = parseLiveFeature('monitoring', periodSnapshot([comparableCell(), noDataCell()]));
    const byLabel = Object.fromEntries(view!.metrics.map((m) => [m.label, m]));
    expect(byLabel['기준 기간'].value).toBe('2026-07-14');
    expect(byLabel['자료 없음 매장'].value).toBe('1');
    expect(byLabel['자료 없음 매장'].tone).toBe('warn');
    expect(byLabel['기간 매출'].value).toBe('300,000원');
  });

  it('writes a multi-day period as a range', () => {
    const view = parseLiveFeature('monitoring', periodSnapshot([comparableCell()], {
      period: { start: '2026-07-08', end: '2026-07-14' }, excluded_store_count: 0,
    }));
    expect(view!.metrics.find((m) => m.label === '기준 기간')!.value).toBe('2026-07-08 ~ 2026-07-14');
  });

  it('does not count a store without data as a dispute', () => {
    const view = parseLiveFeature('monitoring', periodSnapshot([
      comparableCell({ claims: 0 }), noDataCell({ claims: 5 }),
    ]));
    const disputed = view!.metrics.find((m) => m.label === '이의 제기')!;
    expect(disputed.value).toBe('0');
  });

  it('says there is nothing comparable instead of a zero total', () => {
    const view = parseLiveFeature('monitoring', periodSnapshot([noDataCell()], {
      total_sales_krw: null, period: null, comparable_store_count: 0, excluded_store_count: 1,
    }));
    const byLabel = Object.fromEntries(view!.metrics.map((m) => [m.label, m]));
    expect(byLabel['기간 매출'].value).not.toBe('0원');
    expect(byLabel['기간 매출'].value).toBe('비교할 매장 없음');
    expect(byLabel['기준 기간'].value).toBe('자료 없음');
  });

  it('still reads an older payload that has no comparable flag as comparable', () => {
    const view = parseLiveFeature('monitoring', snapshot([cell()]));
    expect(view!.cards[0].status).not.toBe('자료 없음');
    expect(view!.cards[0].body).toContain('91.0%');
  });
});
