import { expect, test } from '../fixtures/seed-state';

/**
 * 점주 Agent-first 셸의 진입 판정 (PLAN68 U02).
 *
 * 🔒 이 스위트는 mock 서버(`STOREOS_API_URL` 비어 있음)에서 돈다. 따라서 상류가 매니저 대화를
 *    열었다고 확인할 수 없는 상태이고, 확인할 것은 **닫힌 기능을 열린 것처럼 보이지 않는가**다.
 *    셸이 열린 상태는 실제 API 를 쓰는 live 구성에서 다룬다.
 */

for (const path of ['/manager', '/manager/work']) {
  test(`${path} 는 열림을 확인하지 못하면 오늘 화면으로 안내한다`, async ({ page }) => {
    await page.goto(path);
    await expect(page.getByRole('heading', { name: '매니저를 아직 쓸 수 없어요' })).toBeVisible();
    // 🔒 닫힌 기능은 새로고침으로 열리지 않는다. 다시 시도하라고 말하지 않는다.
    await expect(page.locator('main')).not.toContainText('다시 시도');
    await page.getByRole('link', { name: '오늘 화면으로 가기' }).click();
    await expect(page).toHaveURL(/\/today$/);
  });
}

test('이전 우리 가게 주소도 같은 매장 기능과 공통 메뉴를 보여 준다', async ({ page }) => {
  await page.goto('/manager/context');
  await expect(page.getByRole('heading', { name: '우리 가게', level: 1 })).toBeVisible();
  const nav = page.getByRole('navigation', { name: '주요 메뉴' });
  await expect(nav.locator('> .pos-nav a')).toHaveCount(8);
  await expect(nav.locator('> .pos-nav a[href="/store"]')).toHaveAttribute('aria-current', 'page');
  await expect(page.getByRole('link', { name: '매장 화면', exact: true })).toHaveCount(0);
});

test('오늘 화면은 서버가 열지 않은 매니저 진입 링크를 보이지 않는다', async ({ page }) => {
  await page.goto('/today');
  await expect(page.getByRole('heading', { name: '오늘', level: 1 })).toBeVisible();
  await expect(page.getByRole('link', { name: '매니저에게 일 맡기기' })).toHaveCount(0);
  // 기존 내비는 그대로 남는다.
  await expect(page.getByRole('navigation', { name: '주요 메뉴' })).toBeVisible();
});

test('직원은 매니저 셸 대신 직원 화면으로 간다', async ({ page }) => {
  const response = await page.request.post('/api/test/session', {
    data: { secret: process.env.E2E_TEST_SECRET ?? 'local-only', email: 'e2e-staff', role: 'staff' },
  });
  expect(response.ok(), '직원 세션 발급 실패').toBeTruthy();
  await page.goto('/manager');
  await expect(page).toHaveURL(/\/work$/);
});
