import 'server-only';

import { getVerifiedIdentity } from '@/lib/auth';
import { upstreamGateFlagOf } from '@/lib/feature-flags';
import { featureQuery, type FeatureScreen } from '@/lib/feature-screens';
import { e2eFeatureOutcome } from '@/lib/feature-view-e2e';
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
  // 🔒 갈래 쿠키가 `error:` 일 때만. 분류는 아래 실제 `decideOpsLoad` 가 한다 — 픽스처가
  //    판정을 대신하면 E2E 가 화면이 아니라 픽스처를 검증하게 된다.
  const staged = await e2eFeatureOutcome();
  if (staged) {
    return decideOpsLoad(staged.status, staged.ok, staged.payload, parse, upstreamGateFlagOf);
  }

  const identity = await getVerifiedIdentity();
  const apiUrl = process.env.STOREOS_API_URL;
  // 🔒 **두 실패는 다른 실패다.** 세션이 없으면 사용자가 할 일은 재로그인이고, API 주소가
  //    없으면 사용자가 할 수 있는 일이 없다. 하나로 접으면 로그인이 풀린 사람에게
  //    "잠시 후 다시 시도"를 권하게 된다 — 그 잠시 후는 오지 않는다.
  if (!identity?.accessToken) return { kind: 'unavailable', reason: 'signed_out' };
  if (!apiUrl) return { kind: 'unavailable', reason: 'transient' };

  const query = new URLSearchParams(featureQuery(screen, storeId, businessDate));
  let response: Response;
  try {
    response = await fetch(`${apiUrl.replace(/\/$/, '')}${screen.upstream}?${query}`, {
      headers: { authorization: `Bearer ${identity.accessToken}` },
      cache: 'no-store',
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
  } catch {
    // 도달 실패·시간 초과 — 다시 시도하면 열릴 수 있다.
    return { kind: 'unavailable', reason: 'transient' };
  }

  const payload: unknown = await response.json().catch(() => null);
  return decideOpsLoad(response.status, response.ok, payload, parse, upstreamGateFlagOf);
}

/**
 * **매장 범위 단건 조회** 로더 (PLAN_54 C7 Phase 2 · C8 Phase 5 에서 개명).
 *
 * 🔒 목록과 **같은 3상태** 로 가른다. 게이트(503)를 장애로 접으면 *"기다리면 된다"* 가
 *    나가는데, 기능이 꺼진 것은 기다려도 안 열린다.
 * ⚠️ 날짜 질의가 없다 — `storeId` 만 실는다(라우트 실측).
 *
 * 🔴 이름이 `loadCaseDetail` 이었다. C8 Phase 5 가 발주안 **목록**을 같은 계약으로
 *    부르면서, 이름이 하는 일과 어긋났다 — 하는 일은 "매장 범위 GET 하나" 뿐이다.
 *    이름이 좁으면 다음 사람이 같은 것을 한 벌 더 만든다.
 */
export async function loadStoreScopedRead<T>(
  upstream: string,
  storeId: string,
  parse: (value: unknown) => T | null,
): Promise<OpsLoad<T>> {
  const identity = await getVerifiedIdentity();
  const apiUrl = process.env.STOREOS_API_URL;
  if (!identity?.accessToken) return { kind: 'unavailable', reason: 'signed_out' };
  if (!apiUrl) return { kind: 'unavailable', reason: 'transient' };

  const query = new URLSearchParams({ storeId });
  let response: Response;
  try {
    response = await fetch(`${apiUrl.replace(/\/$/, '')}${upstream}?${query}`, {
      headers: { authorization: `Bearer ${identity.accessToken}` },
      cache: 'no-store',
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
  } catch {
    return { kind: 'unavailable', reason: 'transient' };
  }
  const payload: unknown = await response.json().catch(() => null);
  return decideOpsLoad(response.status, response.ok, payload, parse, upstreamGateFlagOf);
}

/**
 * 마진 추이 원문 (PLAN_54 C2 Phase 5).
 *
 * 🔒 **실패를 3상태로 접지 않는다.** 추이는 **곁들이**다 — 못 읽으면 그 구획만 안 그리고
 *    본문(오늘 마진)은 그대로 뜬다. 여기서 `OpsLoad` 를 쓰면 추이 하나 때문에 화면
 *    전체가 저하 상태로 떨어질 수 있다.
 *
 * 🔒 **본문과 같은 매장·같은 날짜를 받는다.** 각자 고르면 위아래가 다른 날을 말한다.
 */
export async function loadMarginTrend(
  storeId: string,
  businessDate: string,
  days = 7,
): Promise<unknown> {
  const identity = await getVerifiedIdentity();
  const apiUrl = process.env.STOREOS_API_URL;
  if (!identity?.accessToken || !apiUrl) return null;

  const query = new URLSearchParams({
    store_id: storeId,
    date: businessDate,
    days: String(days),
  });
  try {
    const response = await fetch(
      `${apiUrl.replace(/\/$/, '')}/v1/finance/margin-trend?${query}`,
      {
        headers: { authorization: `Bearer ${identity.accessToken}` },
        cache: 'no-store',
        signal: AbortSignal.timeout(TIMEOUT_MS),
      },
    );
    if (!response.ok) return null;
    return await response.json().catch(() => null);
  } catch {
    return null;
  }
}
