import { describe, expect, it } from 'vitest';

import { parseLiveFeature } from './live-feature-types';

/**
 * `forecast`(INT-02) 표면의 live 배선 — PLAN_47 Phase 3.
 *
 *   backend `/v1/ops/demand-forecasts` (internal_operations.py:1840)
 *   BFF     `/api/ops/demand-forecasts`
 *
 * 응답은 `forecasts` 테이블 행 그대로다(`SELECT *`). 신뢰도·저하 사유 같은 판단 근거는
 * 평평한 컬럼이 아니라 **`payload` jsonb 안**에 있다(0018에서 추가됐다).
 *
 * 🔒 **INT-02의 제품 규칙은 "품질이 충분할 때만 예측을 낸다"** 이다. 그래서 숫자만 그리고
 * `degraded`·`reason`을 빠뜨리면 신뢰할 수 없는 예측이 신뢰할 수 있는 것처럼 보인다.
 * 아래 테스트가 그 누락을 막는다.
 */

const row = (payload: Record<string, unknown> = {}, over: Record<string, unknown> = {}) => ({
  id: 'f1', tenant_id: 't1', store_id: 's1', type: 'demand', horizon: '7d',
  value: 320, quality_score: 0.91, data_source: 'pos',
  payload: {
    active: true, source: 'pos', peak_units: 420, expected_units: 320,
    staffing_headcount: 4, order_units: 120, seasonal_units: 30,
    confidence: 0.91, degraded: false, reason: null,
    autonomy_level: 'L2', external_effect: false, ...payload,
  },
  ...over,
});

const listing = (items: unknown[]) => ({ status: 'ok', items });

describe('forecast surface (INT-02)', () => {
  it('projects persisted forecasts into cards', () => {
    const view = parseLiveFeature('forecast', listing([row(), row({}, { id: 'f2', horizon: '1d' })]));
    expect(view).not.toBeNull();
    expect(view!.cards).toHaveLength(2);
    expect(view!.cards[0].id).toBe('f1');
  });

  it('surfaces the degradation reason instead of hiding it', () => {
    // 🔒 품질 미달 예측을 정상처럼 그리면 INT-02의 전제가 깨진다.
    const view = parseLiveFeature('forecast', listing([
      row({ degraded: true, reason: 'insufficient_pos_samples', confidence: 0.2 }),
    ]));
    expect(view).not.toBeNull();
    expect(JSON.stringify(view!.cards[0])).toContain('insufficient_pos_samples');
    expect(view!.cards[0].status).not.toBe('정상');
  });

  it('counts degraded forecasts as a warned metric', () => {
    const view = parseLiveFeature('forecast', listing([row(), row({ degraded: true })]));
    const degraded = view!.metrics.find((m) => m.label === '품질 미달');
    expect(degraded!.value).toBe('1');
    expect(degraded!.tone).toBe('warn');
  });

  it('accepts an empty history — no forecast yet is a real answer', () => {
    const view = parseLiveFeature('forecast', listing([]));
    expect(view).not.toBeNull();
    expect(view!.cards).toHaveLength(0);
  });

  it('refuses a row whose payload is missing', () => {
    // payload 가 없으면 판단 근거가 통째로 없다 — 숫자만 그리지 않는다.
    expect(parseLiveFeature('forecast', listing([row({}, { payload: null })]))).toBeNull();
  });

  it('refuses prototype/fixture payloads', () => {
    expect(parseLiveFeature('forecast', listing([row({ static_prototype: true })]))).toBeNull();
  });

  it('reports read-only provenance', () => {
    const view = parseLiveFeature('forecast', listing([row()]));
    expect(view!.effectCapability).toBe('READ_ONLY_SURFACE');
  });
});
