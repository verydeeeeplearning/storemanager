/**
 * 진입 분기 `B0` — 도메인 루트가 누구를 어디로 보내는가 (`22` §2 라우팅 가드).
 *
 * 🔴 **무엇이 있었나 (2026-08-17)**: `/` 가 역할과 무관하게 `/today`(점주 셸)로 보냈다.
 *    직원 표면 `/work` 을 만들었는데 **앱 코드에 그 링크가 0건**이라(빌드 산출물에만
 *    있었다) 직원은 URL 을 아는 사람만 자기 화면에 갈 수 있었다. 만들어 놓고 닿지
 *    못하는 상태였고, 그 상태로도 build·tsc·유닛·E2E 가 전부 통과했다 — E2E 는 화면에
 *    **직접 진입**하므로 루트를 아예 지나지 않는다.
 *
 * `22` §2 의 분기를 그대로 옮기되, 두 가지를 명시적으로 다르게 처리한다.
 */

/** `loadOnboardingStatus()` 결과 중 분기에 필요한 부분만. */
export type EntryStatus = {
  readonly workspaceState: string;
  readonly stores: readonly unknown[];
};

export type EntryDestination =
  | '/login'
  | '/work'
  | '/today'
  | '/onboarding/dday'
  | '/onboarding/intro';

/** 점주 셸을 쓰는 역할. `22` §2 의 "ADMIN 포함". */
export const OWNER_ROLES: ReadonlySet<string> = new Set(['owner', 'hq_admin', 'store_manager']);

export function entryDestination(
  role: string | null | undefined,
  status: EntryStatus | null,
): EntryDestination {
  if (!role) return '/login';

  // 🔒 **직원 분기가 온보딩 분기보다 먼저다.** 온보딩(매장 등록·결제)은 점주의 여정이라
  //    직원을 그 흐름에 태우면 자기 권한으로 할 수 없는 일을 요구받는다.
  if (role === 'staff') return '/work';

  // 🔒 모르는 역할을 점주로 접지 않는다. 데이터는 백엔드가 막지만, 점주 셸이 열린다는
  //    것 자체가 잘못된 신호다.
  if (!OWNER_ROLES.has(role)) return '/login';

  // 🔒 **`status === null` 은 "신규"가 아니다.** `loadOnboardingStatus()` 는 신규와
  //    "못 읽음"을 **둘 다 null** 로 준다. null 을 신규로 읽으면 API 가 한 번 삐끗할 때
  //    기존 점주가 기능 소개 화면으로 떨어진다. 역할 홈은 안전하다 — 그 화면들이 스스로
  //    3상태로 로드하고 실제 게이트는 서버가 재평가한다(`21` §3.1 이중 방어).
  if (!status) return '/today';

  if (status.workspaceState === 'PAYMENT_REQUIRED') return '/onboarding/dday';
  // 매장이 하나도 없는 체험 사용자 = 아직 아무것도 시작하지 않은 사람.
  if (status.workspaceState === 'WORKSPACE_TRIAL' && status.stores.length === 0) {
    return '/onboarding/intro';
  }
  return '/today';
}
