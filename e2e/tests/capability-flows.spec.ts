import { expect, test } from '../fixtures/seed-state';

test('근무표·마진·지원사업·노무 critical flow', async ({ page, seedTo }) => {
  await seedTo('capabilities-ready');
  await page.goto('/schedule');
  await expect(page.getByText('법정 위반').first()).toBeVisible();
  await page.getByRole('button', { name: '근무표 확정 요청' }).click();
  await expect(page.getByRole('status')).toBeVisible();

  await page.goto('/margin');
  await expect(page.getByText('18.4%')).toBeVisible();
  await page.getByRole('button', { name: '다시 계산 요청' }).click();
  await expect(page.getByRole('status')).toBeVisible();

  await page.goto('/grants');
  await expect(page.getByRole('button', { name: /제출/ })).toHaveCount(0);
  await page.getByRole('button', { name: '신청서 초안 요청' }).click();
  await expect(page.getByRole('status')).toBeVisible();

  await page.goto('/labor');
  await expect(page.getByText('신고·제출·법률 확정은 자동화하지 않습니다.')).toBeVisible();
});
