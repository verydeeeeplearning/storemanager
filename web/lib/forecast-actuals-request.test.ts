import { expect, it } from 'vitest';
import { featureMutation } from './manager-bff';
import { forecastTargetDays, latestForecast } from './demand-forecast';

it('실제값 요청은 권한·계산 결과를 본문에 섞어 넣을 수 없다', () => {
  const body = { sourceRef: '판매 마감표', idempotencyKey: 'actuals:one',
    actuals: [{ day: '2026-10-11', units: 0 }] };
  expect(featureMutation('forecast-actuals', body)).toEqual(body);
  expect(featureMutation('forecast-actuals', { ...body, tenantId: 'another' })).toBeNull();
  expect(featureMutation('forecast-actuals', { ...body, forecast_error: 0 })).toBeNull();
  expect(featureMutation('forecast-actuals', { ...body, actuals: [{ day: '2026-02-30', units: 1 }] })).toBeNull();
});

it('보완할 날짜는 실제 예측 기간만 쓰며 잘못된 날짜와 무제한 기간은 거절한다', () => {
  const forecast = (start: string, end: string) => latestForecast({ items: [{ id: 'one',
    payload: { target_start: start, target_end: end } }] })!;
  expect(forecastTargetDays(forecast('2026-10-11', '2026-10-12'))).toEqual(['2026-10-11', '2026-10-12']);
  expect(forecastTargetDays(forecast('2026-02-30', '2026-03-03'))).toEqual([]);
  expect(forecastTargetDays(forecast('2026-01-01', '2028-01-01'))).toEqual([]);
});
