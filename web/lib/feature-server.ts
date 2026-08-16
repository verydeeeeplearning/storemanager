import 'server-only';

import { getVerifiedIdentity } from '@/lib/auth';
import { upstreamGateFlagOf } from '@/lib/feature-flags';
import { featureQuery, type FeatureScreen } from '@/lib/feature-screens';
import type { FeatureView } from '@/lib/feature-views';
import { decideOpsLoad, type OpsLoad } from '@/lib/ops-deep';

/**
 * 기능 5+ 상세 화면의 서버 로더 (PLAN_49 M4).
 *
 * `ops-deep-server` 의 `loadFeature` 와 같은 계약을 쓴다 — 게이트(503)를 장애로 접지 않는
 * 3상태다. 다른 점은 **질의명이 레지스트리에서 온다**는 것뿐이다: 백엔드가 `store_id` 와
 * `storeId` 를 섞어 써서, 화면마다 손으로 적으면 한 곳은 반드시 422 가 된다
 * (`test/harness/test_feature_screen_param_parity.py` 가 CI 에서 대조한다).
 */

const TIMEOUT_MS = 10_000;

export function loadFeatureView(
  screen: FeatureScreen,
  storeId: string,
  businessDate: string,
  parse: (value: unknown) => FeatureView | null,
): Promise<OpsLoad<FeatureView>> {
  return request(screen, storeId, businessDate, parse);
}

async function request(
  screen: FeatureScreen,
  storeId: string,
  businessDate: string,
  parse: (value: unknown) => FeatureView | null,
): Promise<OpsLoad<FeatureView>> {
  const identity = await getVerifiedIdentity();
  const apiUrl = process.env.STOREOS_API_URL;
  if (!identity?.accessToken || !apiUrl) return { kind: 'unavailable' };

  const query = new URLSearchParams(featureQuery(screen, storeId, businessDate));
  let response: Response;
  try {
    response = await fetch(`${apiUrl.replace(/\/$/, '')}${screen.upstream}?${query}`, {
      headers: { authorization: `Bearer ${identity.accessToken}` },
      cache: 'no-store',
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
  } catch {
    return { kind: 'unavailable' };
  }

  const payload: unknown = await response.json().catch(() => null);
  return decideOpsLoad(response.status, response.ok, payload, parse, upstreamGateFlagOf);
}
