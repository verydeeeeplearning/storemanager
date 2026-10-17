import { loadStoreScopedRead } from '@/lib/feature-server';
import { seoulToday } from '@/lib/business-date';
import { ForecastActualsForm } from './ForecastActualsForm';
import {
  FORECAST_SCOPE_NOTE,
  forecastFacts,
  forecastTargetDays,
  latestForecast,
  type LatestForecast,
} from '@/lib/demand-forecast';

/**
 * 수요 예측을 재고 옆에 **나란히** (PLAN_54 C8 Phase 7 · PLAN_16).
 *
 * 🔴 이 제품은 발주 수량을 두 번 계산한다 — 재고 화면의 품목별 제안과 수요 예측의
 *    `order_units`. **나란히 본 적이 없었다**: 예측은 구 프로토타입 표면에서만
 *    그려졌고, 재고 화면은 예측을 몰랐다.
 *
 * 🔒 **곁들이다.** 예측을 못 읽는 것이 재고 화면 전체를 막지 않는다 —
 *    `loadMarginTrend` 가 같은 판단을 한다. 못 읽으면 이 구획만 조용히 빠진다.
 *
 * ⚠️ **차이를 계산해 주지 않는다.** 예측은 매장 전체, 발주 제안은 품목 하나다. 화면이
 *    빼 주면 그것은 근거 없는 숫자가 된다 — `FORECAST_SCOPE_NOTE` 가 그 사실을 말한다.
 */
export async function DemandForecastSection({ storeId }: { storeId: string }) {
  const load = await loadStoreScopedRead('/v1/ops/demand-forecasts', storeId, wrap);
  // 🔒 3상태를 여기서 펼치지 않는다 — 곁들이가 저하 화면을 띄우면 본문보다 커진다.
  if (load.kind !== 'ok') return null;
  const forecast = load.data.forecast;
  const days = forecast ? forecastTargetDays(forecast) : [];

  return (
    <section className="pending-wiring">
      <p className="pending-wiring-what">수요 예측</p>
      {forecast === null ? (
        <p className="pending-wiring-owner">
          아직 수요 예측이 없습니다. 판매 기록이 쌓이면 여기에서 예상 판매량을 보여 드립니다.
        </p>
      ) : (
        <>
          {forecast.degraded && (
            // 🔴 저하를 숨기면 "품질이 충분할 때만 예측한다" 는 전제가 깨진다.
            <p className="shell-warn">
              입력 자료가 충분하지 않습니다. {forecast.degradedReason}
            </p>
          )}
          <dl className="reg-hint feature-item-lines">
            {forecastFacts(forecast).map((item) => (
              <div key={item.label}>
                <dt>{item.label}</dt>
                <dd>{item.value}</dd>
              </div>
            ))}
          </dl>
          {/* 🔒 나란히 두기 전에 반드시 하는 말. */}
          <p className="reg-hint">{FORECAST_SCOPE_NOTE}</p>
          {forecast.dateCoverage === 'all' && days.length > 0 && days[days.length - 1] < seoulToday() && (
            <ForecastActualsForm key={forecast.id} forecastId={forecast.id} days={days} />
          )}
        </>
      )}
    </section>
  );
}

/** `loadStoreScopedRead` 는 `null` 을 "못 읽음" 으로 본다 — 예측 0건과 구별해 감싼다. */
function wrap(payload: unknown): { forecast: LatestForecast | null } | null {
  if (typeof payload !== 'object' || payload === null) return null;
  if (!Array.isArray((payload as Record<string, unknown>).items)) return null;
  return { forecast: latestForecast(payload) };
}
