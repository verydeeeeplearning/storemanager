import { spawnSync } from 'node:child_process';
import { expect, test } from '@playwright/test';
import { measureReadability } from '../fixtures/readable';

// The HQ suite starts from its own reset; ordinary live tests create store overrides.

function proof(command: string, id?: string) {
  const result = spawnSync('uv', ['run', '--frozen', '--no-sync', 'python',
    'scripts/e2e/hq_authoring_probe.py', command, ...(id ? [id] : [])],
  { encoding: 'utf8', shell: process.platform === 'win32' });
  expect(result.status, result.stderr).toBe(0);
  return JSON.parse(result.stdout);
}

test('HQ creates the first standard in the browser, publishes and recovers its receipt after reload', async ({ page }) => {
  test.setTimeout(120_000);
  proof('prepare');
  await page.goto('/ops/standards');
  await expect(page.getByRole('heading', { name: '본사 점검 기준 작성', exact: true })).toBeVisible();
  await page.getByRole('button', { name: '초안 저장', exact: true }).click();
  await expect(page.getByText('검토 전에 채울 항목:')).toBeVisible();
  await expect(page.getByRole('button', { name: '저장한 초안의 적용 범위 검토' })).toBeDisabled();

  await page.getByRole('combobox', { name: '운영일', exact: true }).selectOption('daily');
  await page.getByRole('button', { name: '점검 항목 추가' }).click();
  await page.getByLabel('항목 1 이름', { exact: true }).fill('냉장고 문 닫힘 확인');
  await page.getByRole('combobox', { name: '항목 1 담당 역할', exact: true }).selectOption('staff');
  await page.getByLabel('항목 1 제출기한(기준 시각 대비 분)', { exact: true }).fill('30');
  await page.getByRole('combobox', { name: '항목 1 미제출 중요도', exact: true }).selectOption('warning');
  await page.getByRole('combobox', { name: '항목 1 완료 증빙', exact: true }).selectOption('acknowledgment');
  await page.getByRole('combobox', { name: '항목 1 정보 분류', exact: true }).selectOption('internal');
  await page.getByRole('button', { name: '초안 저장', exact: true }).click();
  await expect(page.getByText('검토 전에 채울 항목:')).toHaveCount(0);

  await page.getByLabel('발효 시각(한국 표준시)', { exact: true }).fill('2026-09-01T09:00');
  await page.getByRole('checkbox', { name: '성수점', exact: true }).check();
  await page.getByRole('button', { name: '저장한 초안의 적용 범위 검토' }).click();
  const applications = page.getByRole('list', { name: '발효 시각의 매장별 적용 기준' });
  await expect(applications.getByText('본사 공통 기준 적용')).toHaveCount(2);
  await expect(applications.getByText('수신 대상 밖', { exact: true })).toHaveCount(1);
  await expect(page.getByText('기준 근거 확인 전 · 자동 차단 권한 없음')).toBeVisible();
  await page.setViewportSize({ width: 375, height: 812 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  const readability = await measureReadability(page);
  expect(readability.checked).toBeGreaterThan(10);
  expect(readability.unreadable).toEqual([]);
  await page.screenshot({ path: '.omx/plan66/hq-browser-stage/review-mobile.png', fullPage: true });
  await page.getByRole('checkbox', { name: '발효 시각, 매장별 적용 기준과 수신 대상을 확인했습니다.' }).check();
  await page.getByRole('button', { name: '검토한 기준 발행', exact: true }).click();
  await expect(page.getByText('검토한 기준의 발행 기록을 확인했습니다.')).toBeVisible();
  const href = await page.getByRole('link', { name: '이 초안 이어서 작성' }).getAttribute('href');
  const id = new URL(href!, 'http://localhost').searchParams.get('draft')!;
  const saved = proof('probe', id);
  expect(saved.publicationCount).toBe(1);
  expect(saved.publication.template_version).toBe(1);
  expect(saved.effective.map((row: { layer: string }) => row.layer)).toEqual(['brand', 'brand']);
  expect(saved.effective.every((row: { contentSha256: string }) => row.contentSha256 === saved.publication.content_sha256)).toBe(true);

  await page.goto(href!);
  await expect(page.getByText('검토한 기준의 발행 기록을 확인했습니다.')).toBeVisible();
  await page.reload();
  await expect(page.getByText('검토한 기준의 발행 기록을 확인했습니다.')).toBeVisible();
  expect(proof('probe', id).publicationCount).toBe(1);
});
