import { expect, test } from '@playwright/test';

import { liveStoreName } from '../harness';

/**
 * 등록 이력 + 점주가 직원 화면을 열었을 때 (PLAN_54 C4 Phase 7 · M5 Exit ③).
 *
 * ## 🔴 이력이 없었다는 것은 데이터가 없었다는 뜻이다
 *
 * `stores` 에는 시각 컬럼이 하나도 없고(`map_search_attempted_at` 제외) `audit_log` 는
 * 0행에 writer 가 에이전트 런타임 둘뿐이었다. 그래서 점주가 *"내 매장이 왜 아직 안
 * 열렸나"* 라고 물으면 **현재 상태 한 글자** 말고 보여 줄 것이 없었다.
 *
 * 🔒 **`02` 가 만든 매장을 읽는다.** 이 파일이 스스로 등록하지 않는 이유는, 이력이
 *    *실제 등록 여정*을 담는지를 보려는 것이기 때문이다 — 손으로 심은 행이면 그 질문에
 *    답하지 못한다. 그래서 파일 번호가 `06` 이다(`02` 뒤여야 한다).
 *
 * ## 그리고 점주가 `/work` 를 열면
 *
 * 백엔드 `_CLOCK_ROLES = {staff}` 라 점주에게는 403 이다. 화면이 그것을 일반 장애로
 * 접으면 *"확인하지 못했습니다 … [다시 확인]"* 이 뜨는데 **그 다시 확인은 영원히
 * 실패한다.** M5 Exit ③ 이 요구하는 것은 그 403 이 **고장이 아니라 설명**으로 읽히는 것이다.
 */

const STORE = liveStoreName('main');

test('등록 여정이 업장 관리에 이력으로 남는다', async ({ page }) => {
  await page.goto('/settings/stores');

  const history = page.getByRole('list', { name: `${STORE} 등록 이력` });
  await expect(history, '등록한 매장에 이력이 없다').toBeVisible({ timeout: 15_000 });

  // 🔒 **걸음이 여럿이어야 이력이다.** 한 줄만 있으면 그건 현재 상태를 다시 적은 것에
  //    가깝고, 등록이 어디서 멈췄는지는 여전히 알 수 없다.
  //    `02` 의 여정은 등록 → 위치 확정 → 확정이므로 최소 3걸음이다.
  const steps = history.getByRole('listitem');
  await expect(steps.first()).toBeVisible();
  expect(await steps.count(), '이력이 한 걸음뿐이다 — 여정이 아니다').toBeGreaterThanOrEqual(3);

  // 🔒 두 상태 기계를 **각자의 표**로 번역하는지. 한 표만 쓰면 다른 쪽 값이 fallback 으로
  //    떨어져 이력 전체가 같은 말만 반복한다.
  await expect(history).toContainText('위치 확정');

  // 🔴 **배지와 같은 말이어야 한다.** 처음엔 `onboardingStage`("등록 완료")를 썼는데 같은
  //    카드의 배지는 "운영 중" 이었다 — 같은 매장의 같은 상태가 한 화면에서 두 말이었고,
  //    이 단언이 그것을 잡았다. 그래서 여기서는 **둘을 함께** 확인한다.
  const card = page.locator('.gate-row').filter({ hasText: STORE });
  await expect(history).toContainText('운영 중');
  await expect(card.locator('.state-badge')).toContainText('운영 중');
});

test('점주가 직원 화면을 열면 고장이 아니라 설명을 본다 [M5 Exit ③]', async ({ page }) => {
  await page.goto('/work');

  await expect(
    page.getByText('출퇴근은 직원 계정에서만 기록할 수 있습니다'),
    '점주에게 403 이 설명으로 읽히지 않는다',
  ).toBeVisible({ timeout: 15_000 });

  // 🔴 고치기 전에는 **이 문구**가 떴다. 영구 차단을 일시 장애로 그리면 점주는 오지 않을
  //    순간을 기다린다.
  await expect(
    page.getByText('지금 근무 상태를 읽지 못해'),
    '403 이 여전히 일시 장애로 그려진다',
  ).toHaveCount(0);

  // 🔒 **재시도 버튼을 주지 않는다.** 역할이 바뀌지 않는 한 다시 눌러도 403 이다.
  await expect(page.getByRole('button', { name: '다시 확인' })).toHaveCount(0);
});
