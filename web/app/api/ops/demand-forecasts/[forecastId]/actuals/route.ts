import { managerCaseId, managerError } from '@/lib/manager-bff';
import { proxyFeaturePostAt } from '@/lib/manager-feature-route';

export async function POST(request: Request, { params }: { params: Promise<{ forecastId: string }> }) {
  const forecastId = managerCaseId((await params).forecastId);
  if (!forecastId) return managerError(404, 'forecast_not_found', '예측을 찾을 수 없습니다.', false, '예측 목록을 다시 확인해 주세요.');
  return proxyFeaturePostAt({ request, path: `/v1/ops/demand-forecasts/${forecastId}/actuals`, kind: 'forecast-actuals' });
}
