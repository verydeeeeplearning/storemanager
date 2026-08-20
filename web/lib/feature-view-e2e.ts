import 'server-only';

import { cookies } from 'next/headers';

import { shouldServeFixture } from '@/lib/e2e-mock';

/**
 * `G2` 비-정상 상태의 E2E 전용 상류 mock (SSOT §5 server-side mock 정책).
 *
 * ## 왜 필요한가
 *
 * `DeepSurfaceState` 는 기능 5+ 여섯 화면과 심화 표면이 공유하는데 **어떤 테스트에서도
 * 렌더된 적이 없었다.** vitest 는 node 환경이라 렌더 테스트가 없고, E2E 는 이 상태에
 * 도달할 방법이 없었다. 그래서 403 을 *"잠시 후 다시 시도해 주세요"* 로 그리는 결함이
 * 여섯 화면에 걸쳐 살아남았다.
 *
 * ## 🔒 판정을 우회하지 않는다
 *
 * 완성된 `OpsLoad` 를 돌려주면 이 픽스처가 **판정 자체를 대신하게 되고**, 그러면 E2E 는
 * 화면이 아니라 픽스처를 검증한다. 그래서 돌려주는 것은 **HTTP 결과**이고, 분류는 실제
 * `decideOpsLoad` 가 한다 — `onboarding-status-e2e` 가 fixture 를 실제 파서에 통과시키는
 * 것과 같은 이유다.
 *
 * ## 🔒 끄는 길이 있다
 *
 * `E2E_MOCK` 하나로 켜지지 않는다. **갈래 쿠키가 `error:` 로 시작할 때만** 작동하고,
 * 갈래 해제는 `POST /api/test/seed` 의 `{"branch": null}` 이다. 스위치 하나가 두 일을
 * 하면 실 백엔드를 붙여도 픽스처가 조용히 이긴다([[one-switch-two-concerns]]).
 *
 * 🔒 production 에서는 항상 비활성이다(`isE2EMockEnabled` 가드).
 */

export type UpstreamOutcome = { status: number; ok: boolean; payload: unknown };

/** 갈래 → 상류가 낸 결과. 실제 백엔드가 내려주는 모양 그대로여야 한다. */
const OUTCOMES: Record<string, UpstreamOutcome> = {
  // 서버가 권한을 재평가해 막았다 — `21` §3.1 이중 방어의 정상 동작.
  'error:denied': { status: 403, ok: false, payload: { detail: 'forbidden' } },
  // 세션 만료. 재로그인 말고는 방법이 없다.
  'error:signed-out': { status: 401, ok: false, payload: { detail: 'unauthorized' } },
  // 기능 게이트 — 503 이되 **본문에 명시 신호**가 있어야 게이트로 읽힌다.
  'error:gated': {
    status: 503,
    ok: false,
    payload: { detail: 'feature_disabled', featureFlag: 'F05_MARGIN_GUARD' },
  },
  // 게이트 신호 없는 503 = 진짜 장애. 준비 중으로 위장하면 안 된다.
  'error:transient': { status: 503, ok: false, payload: { detail: 'upstream_busy' } },
};

/** 갈래에 해당하면 상류 결과를, 아니면 `undefined`(실 API 경로로 진행). */
export async function e2eFeatureOutcome(): Promise<UpstreamOutcome | undefined> {
  // 🔒 **상류가 붙어 있으면 fixture 를 내보내지 않는다** (PLAN_53 Phase 3).
  //    `isE2EMockEnabled()` + 쿠키 직접 읽기로는 그 판단이 빠진다 — 그 조합이 F3 을
  //    만들었다(이 화면은 fixture 신원, 옆 라우트는 실 권한 → 403).
  const branch = (await cookies()).get('storeos_e2e_branch')?.value;
  if (!shouldServeFixture(branch) || !branch.startsWith('error:')) return undefined;
  return OUTCOMES[branch];
}
