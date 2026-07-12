import { expect, test } from '../fixtures/seed-state';

test('직원 동의 → 오늘 할 일 → 출근 기록', async ({ page, seedTo }) => {
  await seedTo('staff-ready');
  await page.goto('/consent');
  await expect(page.getByRole('heading', { name: '빠른 동의' })).toBeVisible();
  await page.getByRole('button', { name: /위치 동의함/ }).click();
  await expect(page.getByRole('status')).toContainText('위치 동의가 철회되었습니다.');
  await page.getByRole('button', { name: /위치 동의 안 함/ }).click();
  await expect(page.getByRole('status')).toContainText('위치 동의가 저장되었습니다.');

  await page.goto('/staff');
  const clockIn = page.getByRole('button', { name: '출근 찍기 요청' });
  await expect(clockIn).toBeDisabled();
  await page.getByRole('checkbox', { name: '민감 기능 동의 완료' }).check();
  await clockIn.click();
  await expect(page.getByRole('status')).toContainText('출근 찍기');
  await page.getByRole('button', { name: '미시작 요청' }).first().click();
  await expect(page.getByRole('button', { name: '요청됨' })).toBeVisible();
});

test('모바일 전체 메뉴는 modal dialog로 열리고 닫힌다', async ({ page, seedTo }) => {
  await seedTo('staff-ready');
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/staff');
  await page.getByRole('button', { name: '전체 메뉴 열기' }).click();
  const menu = page.getByRole('dialog', { name: '전체 메뉴' });
  await expect(menu).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(menu).not.toBeVisible();
});
