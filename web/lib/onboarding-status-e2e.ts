import 'server-only';

import { cookies } from 'next/headers';
import { shouldServeFixture } from '@/lib/e2e-mock';
import { parseOnboardingStatus, type OnboardingStatus } from '@/lib/onboarding-status';

/**
 * E2E 전용 온보딩 상태 upstream mock (SSOT §5 server-side mock 정책 · PLAN_49 M1.4).
 *
 * `GET /v1/onboarding/status` 는 **서버측 fetch** 라 브라우저 route 인터셉트가 불가능하다.
 * `manager-briefing-e2e.ts` 와 같은 방식으로, `E2E_MOCK=1` 이고 seed branch 쿠키가
 * `onboarding:*` 갈래일 때만 고정 fixture 를 돌려준다.
 *
 * 🔒 **fixture 를 실제 파서에 통과시킨다.** 파서를 우회해 객체를 그대로 돌려주면, 실앱이
 *    거부할 형태로도 E2E 가 초록이 된다 — 그러면 이 테스트는 화면이 아니라 fixture 를
 *    검증하게 된다. `manager-briefing-e2e` 가 같은 이유로 타입가드를 통과시킨다.
 *
 * 🔒 **production 에서는 항상 비활성**이다(`isE2EMockEnabled` 가드).
 */

const STORE_ID = '11111111-1111-4111-8111-111111111111';

const CANDIDATES = [
  {
    placeRef: 'mock-place-0',
    name: '성수점 후보 1',
    address: '서울 성동구 성수동 1',
    origin: 'AUTO_ADDRESS',
  },
  {
    placeRef: 'mock-place-1',
    name: '성수점 후보 2',
    address: '서울 성동구 성수동 1-2',
    origin: 'AUTO_ADDRESS',
  },
];

const BASE = {
  ddayAt: '2026-08-30T00:00:00+09:00',
  stores: [
    {
      id: STORE_ID,
      name: '성수점',
      address: '서울 성동구 성수동 1',
      // 자동 검색이 후보를 **제시**한 상태. 🔒 확정은 사용자 액션이라 여기서 멈춘다.
      mapState: 'MATCH_SUGGESTED',
      onboardingState: 'STORE_DRAFT',
      mapPlaceRef: null,
      candidates: CANDIDATES,
    },
  ],
};

/** 갈래 → 원시 응답. 실제 백엔드가 내려주는 모양 그대로여야 한다. */
const FIXTURES: Record<string, unknown> = {
  // 가입 직후 — 체험 중. Benefit 톤 배너가 떠야 한다 [C3-c].
  'onboarding:trial': {
    ...BASE,
    workspaceState: 'WORKSPACE_TRIAL',
    daysRemaining: 14,
    billing: { state: 'PAYMENT_PENDING', billableStores: 1 },
  },
  // D-day 도달 — 결제 전까지 기능 5+ 잠금 [D1]. 🔒 삭제가 아니라 잠금이다 [P3].
  'onboarding:payment-required': {
    ...BASE,
    workspaceState: 'PAYMENT_REQUIRED',
    daysRemaining: 0,
    billing: { state: 'PAYMENT_PENDING', billableStores: 1 },
  },
  // 결제 완료 — 배너가 사라진다.
  'onboarding:active': {
    ...BASE,
    workspaceState: 'ONBOARDING_ACTIVE',
    daysRemaining: 0,
    billing: { state: 'PAYMENT_ACTIVE', billableStores: 1 },
    stores: [
      {
        ...BASE.stores[0],
        mapState: 'MATCH_CONFIRMED',
        onboardingState: 'STORE_ACTIVE',
        mapPlaceRef: CANDIDATES[0].placeRef,
      },
    ],
  },
  /**
   * 확정에 실패한 매장 — `C7a` 의 갈래.
   *
   * 🔴 **보드는 이 상태를 표현하지 못했다.** `onboardingState` 를 `=== 'STORE_ACTIVE'` 로만
   *    봐서, 확정에 실패한 매장이 자기 **지도 상태**("위치 확정")로 표시됐다. 실패가
   *    보이지 않으니 점주는 왜 다음으로 못 가는지 알 방법이 없었다.
   */
  'onboarding:failed-retryable': {
    ...BASE,
    workspaceState: 'ONBOARDING_ACTIVE',
    daysRemaining: 0,
    billing: { state: 'PAYMENT_ACTIVE', billableStores: 1 },
    stores: [
      {
        ...BASE.stores[0],
        mapState: 'MATCH_CONFIRMED',
        onboardingState: 'STORE_FAILED_RETRYABLE',
        mapPlaceRef: CANDIDATES[0].placeRef,
      },
    ],
  },
  /**
   * 다점포 — 매장 스위처 `E0` 의 갈래.
   *
   * 🔒 **둘째 매장은 잠긴 상태여야 한다.** 설계(`42` §3)가 이 화면에 요구하는 것은 목록이
   *    아니라 *"왜 이 매장은 기능이 잠겨 있는지"* 다. 둘 다 열려 있으면 배지가 늘 같은
   *    값이라 그 요구가 검증되지 않는다.
   */
  'onboarding:multi-store': {
    ...BASE,
    workspaceState: 'ONBOARDING_ACTIVE',
    daysRemaining: 0,
    billing: { state: 'PAYMENT_ACTIVE', billableStores: 2 },
    stores: [
      {
        ...BASE.stores[0],
        mapState: 'MATCH_CONFIRMED',
        onboardingState: 'STORE_ACTIVE',
        mapPlaceRef: CANDIDATES[0].placeRef,
      },
      {
        ...BASE.stores[0],
        id: '22222222-2222-4222-8222-222222222222',
        name: '연남점',
        address: '서울 마포구 연남동 2',
        mapState: 'MATCH_PENDING',
        onboardingState: 'STORE_DRAFT',
        mapPlaceRef: null,
      },
    ],
  },
};

/**
 * `error:*` 갈래(`G2`)도 여기서 **활성 매장 하나**를 받는다.
 *
 * 🔒 그러지 않으면 기능 화면이 상류에 닿기도 전에 *"아직 등록한 매장이 없습니다"* 에서
 *    멈춘다 — `FeatureScreenShell` 이 매장 없이는 조회하지 않기 때문이다(`store_id` 없이
 *    부르면 422 고, 그 422 는 화면에 "불러오지 못함"으로 뭉개진다). `error:*` 가 재현하려는
 *    것은 **기능 상류의 실패**이지 온보딩 미완이 아니므로, 온보딩은 통과 상태로 둔다.
 */
function fixtureFor(branch: string): unknown {
  if (branch.startsWith('error:')) return FIXTURES['onboarding:active'];
  return FIXTURES[branch];
}

/** 갈래에 해당하면 상태를, 아니면 `undefined`(실 API 경로로 진행). */
export async function e2eOnboardingStatus(): Promise<OnboardingStatus | null | undefined> {
  // 🔒 **상류가 붙어 있으면 fixture 를 내보내지 않는다** (PLAN_53 Phase 3).
  //    `isE2EMockEnabled()` + 쿠키 직접 읽기로는 그 판단이 빠진다 — 그 조합이 F3 을
  //    만들었다(이 화면은 fixture 신원, 옆 라우트는 실 권한 → 403).
  const branch = (await cookies()).get('storeos_e2e_branch')?.value;
  if (!shouldServeFixture(branch)) return undefined;
  if (!(branch.startsWith('onboarding:') || branch.startsWith('error:'))) {
    return undefined;
  }
  const fixture = fixtureFor(branch);
  if (fixture === undefined) return null;
  return parseOnboardingStatus(fixture);
}
