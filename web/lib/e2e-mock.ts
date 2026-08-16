type E2EMockEnvironment = { NODE_ENV?: string; E2E_MOCK?: string };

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
 */
export function shouldServeFixture(
  branch: string | undefined | null,
  env: E2EMockEnvironment = process.env,
) {
  return isE2EMockEnabled(env) && Boolean(branch);
}
