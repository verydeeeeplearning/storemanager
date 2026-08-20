type E2EMockEnvironment = { NODE_ENV?: string; E2E_MOCK?: string; STOREOS_API_URL?: string };

export function isE2EMockEnabled(env: E2EMockEnvironment = process.env) {
  return env.NODE_ENV !== 'production' && env.E2E_MOCK === '1';
}

/**
 * 고정 fixture 를 내보내도 되는가.
 *
 * 🔒 **`E2E_MOCK=1` 하나로는 부족하다.** 그 스위치의 뜻은 *"테스트 표면(`/api/test/*`)을
 *    연다"* 이고, fixture 를 내보낼지는 **갈래를 심었는지**(`storeos_e2e_branch`)로 정한다.
 *
 *    둘을 한 스위치에 묶으면 로컬 개발에서 실 백엔드를 붙여도 **fixture 가 조용히 이긴다**.
 *    실제로 그랬다(2026-08-17): `/api/onboarding` 과 `/api/stores` 가 실 DB 대신 하드코딩된
 *    성수점·연남점을 돌려주는데, 화면은 정상으로 보이고 오류도 없어 **실데이터인지 아닌지
 *    구분할 방법이 없었다.** 세션 쿠키를 받으려면 `E2E_MOCK=1` 이 필요하므로 로컬 개발자는
 *    그 상태를 벗어날 수도 없었다.
 *
 *    lib 계층 mock(`manager-briefing-e2e`·`onboarding-status-e2e`·`labor-e2e`)은 처음부터
 *    갈래를 함께 봤다 — 이 함수는 그 규칙을 라우트 핸들러로 넓힌 것이지 새 규칙이 아니다.
 *
 * 🔒 **그리고 상류가 붙어 있으면 갈래가 있어도 내보내지 않는다** (PLAN_53 Phase 3).
 *
 *    갈래 쿠키는 `httpOnly` 라 콘솔에서 보이지도 지워지지도 않는다. 그래서 이전 세션의
 *    갈래가 남은 채 실 백엔드를 붙이면 **한 화면 안에서 신원이 갈렸다**: `loadOnboardingStatus`
 *    는 fixture 매장(`1111…`)을 주고, `MemberInvites` 의 `/api/invitations` 는 그 id 로 실
 *    백엔드를 쳐서 **403** 을 받았다. 화면에는 *"이 매장의 초대를 볼 권한이 없습니다"* 가 떴고,
 *    이건 인가 결함과 구별되지 않는다. 게다가 fixture 매장 이름도 시드 매장 이름도 "성수점"
 *    이라 눈으로는 아무 이상이 없었다(2026-08-20 실측, F3).
 *
 *    ⇒ 섞이는 것을 **보고**하는 대신 **발생 자체를 막는다.** 상류가 있으면 상류가 이긴다.
 *
 *    이 규칙은 새로 만든 것이 아니다 — `app/api/onboarding/stores/[[...operation]]/route.ts`
 *    가 이미 `&& !process.env.STOREOS_API_URL` 로 혼자 하고 있었다. 한 곳에만 있던 판단을
 *    공용 술어로 올린 것이다.
 *
 *    ⚠️ E2E·CI 는 영향이 없다. `STOREOS_API_URL` 은 그 경로에서 **한 번도 설정되지 않는다**
 *    (설정하는 것은 `web-deploy.yml` 뿐이고 거기선 `NODE_ENV=production` 이라 이미 닫혀 있다).
 */
export function shouldServeFixture(
  branch: string | undefined | null,
  env: E2EMockEnvironment = process.env,
): branch is string {
  // 🔒 **타입 술어**다. `true` 면 갈래가 비어 있지 않음이 보장되므로 호출자가 `!` 로
  //    우기지 않아도 된다 — `!` 는 컴파일러를 이기는 것이지 사실을 만드는 게 아니다.
  return isE2EMockEnabled(env) && Boolean(branch) && !env.STOREOS_API_URL;
}
