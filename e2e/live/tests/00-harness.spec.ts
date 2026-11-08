import { expect, test } from '@playwright/test';

import { NEVER_REAL, seedStore } from '../harness';

/**
 * 하네스 자체를 먼저 검사한다 (PLAN_53 Phase 7).
 *
 * ## 왜 별도 파일이고 왜 `00-` 인가
 *
 * 아래 두 조건 중 하나라도 깨지면 이 스위트의 **모든 단언이 의미를 잃는다** — 그런데
 * 그때 나오는 실패는 원인과 전혀 닮지 않았다. fixture 가 켜져 있으면 테스트는 그냥
 * 통과하고, 하이드레이션이 안 되면 "입력이 안 먹는다" 로 보인다.
 *
 * 파일명 숫자는 장식이 아니다 — Playwright 는 파일을 사전순으로 돌리고, 이 스위트는
 * `workers: 1` 직렬이라 **순서가 곧 상태 설계**다. `01` 은 미결제 상태를 요구하고
 * `02` 가 결제를 켜므로 그 순서가 뒤집히면 `01` 이 통째로 무의미해진다.
 */

test('실 백엔드를 보고 있다 — fixture 가 아니다', async ({ page }) => {
  await page.goto('/onboarding');

  // 🔒 **양성 대조 먼저.** 시드 매장이 안 보이면 아래 "fixture 없음" 단언은 그냥
  //    페이지가 안 그려진 것일 수도 있다 — 부재는 렌더 실패와 구별되지 않는다.
  await expect(page.getByRole('heading', { name: '매장 추가' })).toBeVisible();
  // 🔒 이름을 **DB 에서 읽는다.** 상수로 박으면 다른 시드가 돌 때 이 대조가 fixture 와
  //    무관한 이유로 빨개지고, 그 실패가 원인을 가리키지 않는다.
  await expect(page.getByText(seedStore().name, { exact: false }).first()).toBeVisible();

  // 🔒 `연남점` 은 `onboarding-status-e2e.ts` fixture 에만 있고 시드에는 없다.
  //    보이면 fixture 가 켜진 것이다.
  await expect(page.getByText(NEVER_REAL)).toHaveCount(0);
});

test('폼이 살아 있다 — 하이드레이션 확인', async ({ page }) => {
  /**
   * 🔴 **오늘의 교훈을 테스트에 새긴다** (2026-08-20).
   *
   * 페이지가 하이드레이션되지 않으면 서버 HTML 은 완벽히 그려지고 `fill()` 도 성공하는데
   * `onChange` 만 React 에 닿지 않는다. 그러면 등록 테스트가 **60초 동안 disabled 버튼을
   * 클릭하려 재시도하다** 타임아웃으로 죽고, 증상은 "입력이 안 먹는다" 처럼 보인다 —
   * 실제 원인(Next dev 의 교차 출처 차단)과 아무 관련 없어 보이는 모습이다.
   *
   * 여기서 먼저 터뜨리면 그 60초짜리 수수께끼가 **한 줄짜리 실패**가 된다.
   */
  await page.goto('/onboarding');
  await page.getByLabel('상호').fill('하이드레이션 확인');
  await page.getByLabel('주소').fill('확인용 주소');

  await expect(
    page.getByRole('button', { name: '매장 추가' }),
    '입력을 채웠는데 버튼이 열리지 않는다 — 하이드레이션이 안 됐을 가능성이 높다. ' +
      'Next dev 로그에서 "Blocked cross-origin request" 를 찾아라 ' +
      '(baseURL 은 127.0.0.1 이 아니라 localhost 여야 한다).',
  ).toBeEnabled();
});
