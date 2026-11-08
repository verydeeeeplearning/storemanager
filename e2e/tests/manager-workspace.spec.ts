import { expect, test } from '../fixtures/seed-state';

test('기존 매장 기능에서 매니저를 열어도 현재 화면과 매장이 유지된다', async ({ page, seedTo }) => {
  await seedTo('onboarding:multi-store');
  await page.goto('/store');
  const selected = await page.locator('.pos-storepick-current .pos-storepick-name').innerText();
  await page.locator('.workspace-navigation > .pos-nav a[href="/manager"]').click();
  await expect(page.locator('dialog[open]')).toBeVisible();
  await expect(page).toHaveURL(/\/store$/);
  await expect(page.getByRole('heading', { name: '우리 가게', level: 1 })).toBeVisible();
  await expect(page.locator('.pos-storepick-current .pos-storepick-name')).toHaveText(selected);
  await page.getByRole('button', { name: '넓게 보기', exact: true }).click();
  await expect(page).toHaveURL(/\/store$/);
  await page.getByRole('button', { name: '대화 패널 닫기', exact: true }).click();
  await expect(page.locator('dialog[open]')).toHaveCount(0);
  await page.locator('.workspace-navigation > .pos-nav a[href="/ops"]').click();
  await expect(page.getByRole('heading', { name: '운영', level: 1 })).toBeVisible();
  await expect(page.locator('.pos-storepick-current .pos-storepick-name')).toHaveText(selected);
});

test('모바일 더보기에서 설정으로 이동하고 같은 매니저 패널을 닫을 수 있다', async ({ page, seedTo }) => {
  await seedTo('onboarding:multi-store');
  await page.setViewportSize({ width: 320, height: 812 });
  await page.goto('/store');
  await page.getByRole('button', { name: '전체 메뉴', exact: true }).click();
  await expect(page.locator('#workspace-menu:popover-open')).toBeVisible();
  await page.locator('#workspace-menu a[href="/settings"]').click();
  await expect(page.getByRole('heading', { name: '설정', level: 1 })).toBeVisible();
  await page.locator('.workspace-navigation > .pos-nav a[href="/manager"]').click();
  const panel = page.locator('dialog[open]');
  await expect(panel).toHaveAttribute('aria-modal', 'true');
  await expect(page).toHaveURL(/\/settings$/);
  await page.keyboard.press('Escape');
  await expect(panel).toHaveCount(0);
  await expect(page.locator('.workspace-navigation > .pos-nav a[href="/manager"]')).toBeFocused();
  expect(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)).toBe(false);
});

test('설정 화면의 기본 작업 대상도 상단에서 고른 매장을 따른다', async ({ page, seedTo }) => {
  await seedTo('onboarding:multi-store');
  await page.goto('/store');
  await page.locator('.pos-storepick-current').click();
  const choices = page.locator('.pos-storepick-list button');
  await expect(choices).toHaveCount(2);
  const name = await choices.last().locator('.pos-storepick-name').innerText();
  await choices.last().click();
  await expect(page.locator('.pos-storepick-list')).toHaveCount(0);
  await expect(page.locator('.pos-storepick-current .pos-storepick-name')).toHaveText(name);
  const storeId = (await page.context().cookies()).find((cookie) => cookie.name === 'storeos_store')?.value;
  expect(storeId).toBeTruthy();
  for (const path of ['sales-import', 'tax-handoff', 'data-return', 'settlement', 'morning-check', 'connections']) {
    await page.goto(`/settings/${path}`);
    await expect(page.locator('.pos-storepick-current .pos-storepick-name')).toHaveText(name);
    await expect(page.locator('main select').first()).toHaveValue(storeId!);
  }
});
