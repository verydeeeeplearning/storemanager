import { expect, test } from '@playwright/test';
import { acceptNativeWork, requireNativeProfile } from '../fixtures/native-work';
import { RUN_TAG } from '../harness';

test.beforeAll(() => { requireNativeProfile(); });

test('활동 기록은 현재 매장의 실제 업무와 종료 실행을 보여 주고 비공개 요약은 노출하지 않는다', async ({ page }) => {
  const text = `상품별 마진을 확인해 주세요. [activity ${RUN_TAG}]`;
  const { href } = await acceptNativeWork(page, text);
  await page.getByRole('link', { name: '맡긴 일', exact: true }).click();
  const activityResponse = page.waitForResponse((response) => response.url().includes('/api/manager/activity?'));
  await page.getByRole('link', { name: '활동 기록', exact: true }).click();
  await expect(page).toHaveURL(/\/manager\/activity$/);
  const response = await activityResponse;
  expect(response.ok()).toBeTruthy();
  const payload = await response.json() as { items: Array<{ kind: string; case_id: string | null; store_id: string; occurred_at: string; label: string }> };
  expect(payload.items.some((item) => item.kind === 'case_active' && href === `/cases/${item.case_id}`)).toBeTruthy();
  expect(payload.items.some((item) => item.kind === 'run_finished')).toBeTruthy();
  expect(JSON.stringify(payload)).not.toContain(RUN_TAG);
  expect(JSON.stringify(payload)).not.toMatch(/"(?:actor_id|runtime_identity|body|title|payload_ref)"/);
  const times = payload.items.map((item) => new Date(item.occurred_at).valueOf());
  expect(times).toEqual([...times].sort((a, b) => b - a));
  await expect(page.locator('a[href="' + href + '"]').first()).toBeVisible();
  await expect(page.getByRole('link', { name: '맡긴 일', exact: true })).toHaveAttribute('aria-current', 'page');
  await page.setViewportSize({ width: 320, height: 700 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
  const activity = page.getByRole('region', { name: '성수점 활동', exact: true });
  const refreshResponse = page.waitForResponse((result) => result.url().includes('/api/manager/activity?'));
  const refresh = activity.getByRole('button', { name: '활동 다시 확인하기' });
  await refresh.click();
  expect((await refreshResponse).ok()).toBeTruthy();
  await expect(refresh).toBeEnabled();
  await expect(activity.getByRole('alert')).toHaveCount(0);
  await expect(activity.locator('a[href="' + href + '"]').first()).toBeVisible();
});
