import 'server-only';

import { cache } from 'react';

import { getVerifiedIdentity } from '@/lib/auth';
import { parseEntitlements, type Entitlement } from '@/lib/entitlements';
import { e2eOnboardingStatus } from '@/lib/onboarding-status-e2e';
import { parseIndustryOptions, type IndustryOption } from '@/lib/onboarding-industries';
import { parseOnboardingStatus, type OnboardingStatus } from '@/lib/onboarding-status';
import { parseStoreHistory, type StoreHistoryEntry } from '@/lib/store-history';

/**
 * 서버 컴포넌트용 온보딩 상태 로더 (PLAN_49 M1.4).
 *
 * 🔒 **실패하면 `null` 이고, 그때 배너는 그리지 않는다.** 실패를 "체험 중"으로 떨어뜨리면
 *    잠긴 사용자에게 잠기지 않은 화면을 보여주게 된다 — 게이트를 여는 쪽으로 틀리는 것이
 *    가장 나쁜 실패다. 반대로 잠금으로 떨어뜨리면 API 장애 때 전원이 잠긴다.
 *    그래서 **아무 말도 하지 않는다**: 배너 없음 ≠ 열림. 실제 게이트는 서버가 잡는다.
 *
 * 🔒 **`cache()` 로 감싼 것은 성능 최적화가 아니라 일관성 문제다** (PLAN_53 Phase 4).
 *    `AppShell` 이 자기도 `loadStoreContext()` 를 부르고 그것이 다시 이 함수를 부르기
 *    때문에, 감싸지 않으면 화면 한 장이 상류를 **2~3번** 친다(실측: `/settings/members` 3회).
 *    호출이 `cache: 'no-store'` 라 응답이 매번 새로 오고, 그러면 같은 렌더 안에서
 *    유예 배너와 매장 선택기가 **서로 다른 사실**을 말할 수 있다.
 *
 *    ⚠️ `cache()` 는 **요청 단위**다. 요청 사이에는 공유되지 않으므로 테넌트 간 누수가
 *    없다 — "캐시" 라는 단어를 보고 과신하지도, 겁내지도 말 것.
 */
export const loadOnboardingStatus = cache(async (): Promise<OnboardingStatus | null> => {
  const identity = await getVerifiedIdentity();
  // E2E 서버측 mock 훅(SSOT §5) — 🔒 **인증 가드는 유지한 채**로만 단락한다.
  // 로그인 없이도 fixture 가 나오면 그 테스트는 게이트가 아니라 fixture 를 검증한다.
  const mocked = identity?.accessToken ? await e2eOnboardingStatus() : undefined;
  if (mocked !== undefined) return mocked;
  const apiUrl = process.env.STOREOS_API_URL;
  if (!identity?.accessToken || !apiUrl) return null;

  let response: Response;
  try {
    response = await fetch(`${apiUrl.replace(/\/$/, '')}/v1/onboarding/status`, {
      headers: { authorization: `Bearer ${identity.accessToken}` },
      cache: 'no-store',
      signal: AbortSignal.timeout(10_000),
    });
  } catch {
    return null;
  }
  if (!response.ok) return null;
  return parseOnboardingStatus(await response.json().catch(() => null));
});

/**
 * 업장별 기능 게이트 (`23` §2.1 `GET /v1/me/entitlements`).
 *
 * 🔒 **실패하면 `null` 이고, 화면은 "확인할 수 없음"으로 그린다.** 빈 배열로 떨어뜨리면
 *    "잠긴 기능이 하나도 없다"로 읽혀 게이트가 사라진 것처럼 보인다.
 */
export async function loadEntitlements(storeId: string): Promise<Entitlement[] | null> {
  const identity = await getVerifiedIdentity();
  const apiUrl = process.env.STOREOS_API_URL;
  if (!identity?.accessToken || !apiUrl) return null;

  let response: Response;
  try {
    response = await fetch(
      `${apiUrl.replace(/\/$/, '')}/v1/me/entitlements?storeId=${encodeURIComponent(storeId)}`,
      {
        headers: { authorization: `Bearer ${identity.accessToken}` },
        cache: 'no-store',
        signal: AbortSignal.timeout(10_000),
      },
    );
  } catch {
    return null;
  }
  if (!response.ok) return null;
  return parseEntitlements(await response.json().catch(() => null));
}

/**
 * 매장 등록 이력 (PLAN_54 C4 Phase 7).
 *
 * 🔒 **BFF 를 거치지 않는다.** 이 페이지(`/settings/stores`)는 서버 컴포넌트라
 *    `loadOnboardingStatus` 와 같은 경로로 백엔드를 직접 부른다. BFF 라우트를 따로 열면
 *    **아무도 부르지 않는 프록시 경로**가 하나 생기고, 그건 허용목록만 넓힌다
 *    ([[wiring-exists-vs-wiring-runs]] — 이 레포가 반복해 겪은 자리다).
 *
 * 🔒 **실패는 `null` 이고 빈 이력이 아니다.** 빈 이력은 *"이 기능 이전에 등록된 매장"*
 *    이라는 별개의 사실이라, 장애를 그것으로 접으면 화면이 조용히 틀린 말을 한다.
 */
export const loadStoreHistory = cache(
  async (): Promise<Record<string, StoreHistoryEntry[]> | null> => {
    const identity = await getVerifiedIdentity();
    const apiUrl = process.env.STOREOS_API_URL;
    if (!identity?.accessToken || !apiUrl) return null;

    let response: Response;
    try {
      response = await fetch(`${apiUrl.replace(/\/$/, '')}/v1/onboarding/stores/history`, {
        headers: { authorization: `Bearer ${identity.accessToken}` },
        cache: 'no-store',
        signal: AbortSignal.timeout(10_000),
      });
    } catch {
      return null;
    }
    if (!response.ok) return null;
    return parseStoreHistory(await response.json().catch(() => null));
  },
);

/**
 * 매장 등록 폼의 업종 선택지 (P71-F052 · `GET /v1/onboarding/industries`).
 *
 * 🔒 **BFF 를 거치지 않는다.** 서버 컴포넌트가 직접 읽으므로(`loadStoreHistory` 와 같은 이유)
 *    아무도 부르지 않는 프록시 경로를 늘리지 않는다.
 *
 * 🔒 **실패하면 빈 배열이다.** 업종 칸이 없어도 매장 등록은 되어야 한다 - 업종은 선택 입력이고,
 *    고르지 않은 매장의 동작은 이전과 같다. 오류로 올려 보드 전체를 막는 쪽이 더 나쁘다.
 */
export const loadIndustryOptions = cache(async (): Promise<IndustryOption[]> => {
  const identity = await getVerifiedIdentity();
  const apiUrl = process.env.STOREOS_API_URL;
  if (!identity?.accessToken || !apiUrl) return [];

  let response: Response;
  try {
    response = await fetch(`${apiUrl.replace(/\/$/, '')}/v1/onboarding/industries`, {
      headers: { authorization: `Bearer ${identity.accessToken}` },
      cache: 'no-store',
      signal: AbortSignal.timeout(10_000),
    });
  } catch {
    return [];
  }
  if (!response.ok) return [];
  return parseIndustryOptions(await response.json().catch(() => null)) ?? [];
});
