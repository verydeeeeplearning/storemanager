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
