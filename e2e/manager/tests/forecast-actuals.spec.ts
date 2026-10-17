import { spawnSync } from 'node:child_process';
import { expect, test } from '@playwright/test';
import { MANAGER_APP_DSN, MANAGER_ADMIN_DSN } from '../harness';
import { managerTestChildEnv } from '../dsn';
import { requireNativeProfile } from '../fixtures/native-work';

test('예측의 실제값을 보완하고 새로 읽어도 품질과 오차를 구분한다', async ({ page }) => {
  requireNativeProfile();
  const seeded = spawnSync(process.platform === 'win32' ? 'uv.exe' : 'uv', [
    'run', '--frozen', '--no-sync', 'python', 'e2e/manager/fixtures/forecast_actuals.py', MANAGER_APP_DSN,
  ], { encoding: 'utf8', windowsHide: true, timeout: 60_000,
    env: { ...managerTestChildEnv(process.env, MANAGER_APP_DSN, MANAGER_ADMIN_DSN), PYTHONUTF8: '1' } });
  expect(seeded.status, seeded.stderr).toBe(0);
  const fixture = JSON.parse(seeded.stdout) as { forecast_id: string; days: string[] };
  await page.goto('/store/inventory');
  const section = page.getByText('수요 예측', { exact: true }).locator('..');
  await expect(section.getByText('과거 자료 대조', { exact: true })).toBeVisible();
  await expect(section.getByText('아직 비교하지 않았습니다', { exact: true })).toBeVisible();
  await section.getByText('실제 판매량 보완', { exact: true }).click();
  await section.getByLabel('기록 근거').fill('합성 판매 마감표');
  for (const day of fixture.days) await section.getByLabel(`${day} 판매 수량`).fill('5');
  const saved = page.waitForResponse(response => response.url().endsWith(`/demand-forecasts/${fixture.forecast_id}/actuals`));
  await section.getByRole('button', { name: '실제 판매량 기록', exact: true }).click();
  expect((await saved).status()).toBe(201);
  await expect(section.getByText('100%', { exact: true })).toBeVisible();
  await page.reload();
  await expect(section.getByText('90%', { exact: true })).toBeVisible();
  await expect(section.getByText('실제값 대비 오차', { exact: true })).toBeVisible();
  await expect(section.getByText('100%', { exact: true })).toBeVisible();
  await page.setViewportSize({ width: 320, height: 700 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth)).toBe(true);
});
