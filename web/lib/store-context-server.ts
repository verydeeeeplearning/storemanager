import 'server-only';

import { cookies } from 'next/headers';

import { loadOnboardingStatus } from '@/lib/onboarding-server';
import type { OnboardingStatus, OnboardingStore } from '@/lib/onboarding-status';
import { STORE_COOKIE, selectStore } from '@/lib/store-context';

/**
 * 점주 화면이 **지금 보고 있는 매장** (`E0` · `SPEC_화면_배선` §7.5).
 *
 * 🔒 **모든 점주 화면이 이 하나를 쓴다.** 화면마다 `status.stores[0]` 를 적으면 그중
 *    하나는 반드시 전환을 놓치고, 그 화면만 늘 1호점을 보여 준다 — 오류 없이.
 *
 * 🔒 **`GET /v1/stores` 가 아니라 온보딩 상태를 쓴다.** 설계는 `GET /v1/me/stores
 *    (Claim 상태 포함)` 를 적었지만 그 경로는 **없고**, 실재하는 `/v1/stores` 는 상태를
 *    주지 않는다. 온보딩 상태는 `onboardingState`·`mapState` 를 함께 주므로 설계가 요구한
 *    *"왜 이 매장은 잠겨 있는지"* 배지를 만들 수 있다.
 */

export type StoreContext = {
  readonly status: OnboardingStatus | null;
  readonly stores: readonly OnboardingStore[];
  readonly selected: OnboardingStore | null;
};

export async function loadStoreContext(): Promise<StoreContext> {
  const [status, jar] = await Promise.all([loadOnboardingStatus(), cookies()]);
  const stores = status?.stores ?? [];
  return {
    status,
    stores,
    selected: selectStore(stores, jar.get(STORE_COOKIE)?.value ?? null),
  };
}
