import { describe, expect, it } from 'vitest';

import {
  horizonLabel,
  FORECAST_SCOPE_NOTE,
  ratioPercent,
  forecastFacts,
  latestForecast,
} from './demand-forecast';

/**
 * 수요 예측 병기 (PLAN_54 C8 Phase 7).
 *
 * 픽스처의 모양은 `internal_operations.py` 의 `_forecast_item`(payload)과 `forecasts`
 * 행(0018)에서 가져왔다.
 */

function row(payload: Record<string, unknown>, extra: Record<string, unknown> = {}) {
  return {
    id: 'ffffffff-ffff-4fff-8fff-ffffffffffff',
    horizon: '7d',
    data_source: 'pos',
    created_at: '2026-08-23T01:00:00+00:00',
    payload,
    ...extra,
  };
}

const HEALTHY = {
  active: true,
  source: 'pos',
  peak_units: 12,
  expected_units: 8,
  staffing_headcount: 2,
  order_units: 56,
  seasonal_units: 8,
  confidence: 0.92,
  degraded: false,
  reason: '',
};

describe('가장 최근 예측', () => {
  it('🔴 첫 줄이 최신이다 — 마지막 줄을 집으면 100건 중 가장 오래된 것을 "지금" 이라 한다', () => {
    const older = row({ ...HEALTHY, expected_units: 1 }, { id: 'old', created_at: '2026-01-01T00:00:00Z' });
    const forecast = latestForecast({ status: 'ok', items: [row(HEALTHY), older] });
    expect(forecast?.expectedUnits).toBe(8);
  });

  it('🔒 payload 가 없으면 그 줄을 건너뛴다 — 숫자만 그리지 않는다', () => {
    const broken = { id: 'x', horizon: '7d', created_at: '2026-08-23T01:00:00Z' };
    expect(latestForecast({ status: 'ok', items: [broken] })).toBeNull();
    // 뒤에 성한 줄이 있으면 그것을 쓴다.
    expect(latestForecast({ status: 'ok', items: [broken, row(HEALTHY)] })?.expectedUnits).toBe(8);
  });

  it('목록이 아니면 못 읽음', () => {
    expect(latestForecast({ status: 'ok' })).toBeNull();
    expect(latestForecast(null)).toBeNull();
  });

  it('예측이 0건이면 null — "못 읽음" 과 구별은 부르는 쪽이 한다', () => {
    expect(latestForecast({ status: 'ok', items: [] })).toBeNull();
  });
});

describe('저하 사유', () => {
  it('🔴 POS 품질 미달로 손 입력에 떨어진 경우 — 백엔드 reason 이 비어 있다', () => {
    // `calculate_demand_forecast` 의 두 번째 분기는 `reason` 을 채우지 않는다.
    // 그대로 두면 화면에 "품질 미달" 네 글자만 뜨고 무엇을 고칠지 알 수 없다.
    const fallback = { ...HEALTHY, source: 'user_input', degraded: true, confidence: 0.5, reason: '' };
    const forecast = latestForecast({ status: 'ok', items: [row(fallback)] });
    expect(forecast?.degraded).toBe(true);
    expect(forecast?.degradedReason).toMatch(/POS/);
    expect(forecast?.degradedReason).toMatch(/[가-힣]/);
  });

  it('🔴 표본이 아예 없는 경우의 영문 한 문장을 한글로 옮긴다', () => {
    const disabled = {
      ...HEALTHY,
      active: false,
      source: 'disabled',
      degraded: true,
      reason: 'POS quality below threshold and USER-INPUT fallback missing',
    };
    const forecast = latestForecast({ status: 'ok', items: [row(disabled)] });
    expect(forecast?.degradedReason).toMatch(/[가-힣]/);
    expect(forecast?.degradedReason).not.toContain('threshold');
  });

  it('저하가 아니면 사유가 없다', () => {
    expect(latestForecast({ status: 'ok', items: [row(HEALTHY)] })?.degradedReason).toBeNull();
  });
});

describe('나란히 놓기', () => {
  it('🔴 매장 전체라는 사실을 라벨에 박는다 — 없으면 품목별 수량과 같은 종류로 읽힌다', () => {
    const forecast = latestForecast({ status: 'ok', items: [row(HEALTHY)] });
    const said = forecastFacts(forecast!).map((item) => item.label);
    expect(said.some((label) => label.includes('매장 전체'))).toBe(true);
  });

  it('🔴 차이를 계산해 주지 않는다 — 세는 대상이 다르다', () => {
    const forecast = latestForecast({ status: 'ok', items: [row(HEALTHY)] });
    const said = forecastFacts(forecast!).map((item) => item.label);
    for (const forbidden of ['차이', '부족', '남는']) {
      expect(said.some((label) => label.includes(forbidden))).toBe(false);
    }
    // 🔒 대신 비교하면 안 된다는 것을 말한다.
    expect(FORECAST_SCOPE_NOTE).toMatch(/빼지 마세요|세는 대상이 다릅니다/);
  });

  it('🔒 출처가 사람 말로 떨어진다 — user_input 은 실패가 아니라 대체 경로다', () => {
    const fallback = { ...HEALTHY, source: 'user_input', degraded: true };
    const forecast = latestForecast({ status: 'ok', items: [row(fallback)] });
    const said = forecastFacts(forecast!).find((item) => item.label === '무엇으로 계산했나');
    expect(said?.value).toMatch(/[가-힣]/);
    expect(said?.value).not.toContain('user_input');
    expect(said?.value).not.toMatch(/실패|고장/);
  });

  it('비율은 퍼센트로', () => {
    expect(ratioPercent(0.92)).toBe('92%');
    expect(ratioPercent(null)).toBeNull();
  });

  it('🔒 없는 숫자는 그리지 않는다 — 0 으로 채우면 틀린 계산이 된다', () => {
    const partial = { degraded: false, source: 'pos' };
    const forecast = latestForecast({ status: 'ok', items: [row(partial)] });
    const said = forecastFacts(forecast!).map((item) => item.label);
    expect(said.some((label) => label.includes('매장 전체'))).toBe(false);
    expect(said.some((label) => label.includes('예상 판매'))).toBe(false);
  });
});

describe('horizonLabel — 상류 토큰을 사람 말로 (PLAN_56 Phase 8)', () => {
  /*
    🔴 시연 캡처의 재고 화면에 `보는 기간 **7d**` 가 떠 있었다(눈으로 찾았다).
       상류 값을 그대로 찍고 있었고, 점주에게 `d` 는 아무 뜻이 없다.
    🔒 **모르는 형식은 그대로 둔다** — 지어내면 상류가 형식을 바꿨을 때 화면이 조용히
       틀린 말을 한다. 낯선 글자가 뜨는 편이 낫다.
  */
  it('일·주 토큰을 옮긴다', () => {
    expect(horizonLabel('7d')).toBe('7일');
    expect(horizonLabel('14 D')).toBe('14일');
    expect(horizonLabel('2w')).toBe('2주');
  });

  it('모르는 형식은 건드리지 않는다', () => {
    expect(horizonLabel('다음 주')).toBe('다음 주');
    expect(horizonLabel('P7D')).toBe('P7D');
    expect(horizonLabel('')).toBe('');
  });
});

describe('R3-B 자료 품질과 관측 오차', () => {
  it('자료 품질을 예측 성공 확률로 표시하지 않는다', () => {
    const forecast = latestForecast({ items: [row({ ...HEALTHY, payload_version: 3,
      data_quality: 0.6, quality_basis: 'assumed_for_user_input', forecast_error: 0.25,
    })] });
    const facts = forecastFacts(forecast!);
    expect(facts).toContainEqual({ label: '자료 품질(가정)', value: '60%' });
    expect(facts).toContainEqual({ label: '실제값 대비 오차', value: '25%' });
    expect(facts.some(item => item.label.includes('신뢰도'))).toBe(false);
  });

  it('실제값 대조 전의 오차와 실제 오차 0을 구분한다', () => {
    const facts = (error: number | null) => forecastFacts(latestForecast({ items: [row({
      ...HEALTHY, payload_version: 3, data_quality: 0.9, forecast_error: error,
    })] })!);
    expect(facts(null)).toContainEqual({ label: '실제값 대비 오차', value: '아직 비교하지 않았습니다' });
    expect(facts(0)).toContainEqual({ label: '실제값 대비 오차', value: '0%' });
  });
});
