import { expect, test } from '@playwright/test';
import { randomUUID } from 'node:crypto';

import { workControlFixture } from '../harness';

test.afterEach(() => { workControlFixture('cleanup-runs'); });

function mutation(version = 1) {
  return {
    expected_case_version: version,
    idempotency_key: randomUUID(),
    actor_intent: 'U05 합성 업무의 상태를 확인합니다',
    client_observed_at: new Date().toISOString(),
  };
}

test('실행 중 중단은 현재 단계 후 확인되며 맡긴 일로 돌아간다', async ({ page }) => {
  const ids = JSON.parse(workControlFixture('seed')) as { stop_case: string; run_id: string };
  await page.goto('/manager/work');
  await page.getByRole('link', { name: new RegExp(`U05 stop_case ${ids.stop_case}`) }).click();
  await expect(page).toHaveURL(new RegExp(`/cases/${ids.stop_case}\\?from=work`));
  await page.getByLabel('작업', { exact: true }).selectOption('stop');
  await page.getByLabel('지시 내용').fill('이 업무의 자동 처리를 중단합니다');
  await page.getByRole('button', { name: '이 케이스 자동 처리 중지', exact: true }).click();
  await expect(page.getByText('중단 요청됨 · 현재 단계 후 중단').first()).toBeVisible();
  await expect(page.getByText('실패 · 사람 개입 필요', { exact: true })).toHaveCount(0);
  workControlFixture('finish-stop', ids.run_id);
  await page.reload();
  await expect(page.getByText('자동 처리 중단 확인').first()).toBeVisible();
  await page.getByRole('link', { name: '← 맡긴 일', exact: true }).click();
  await expect(page).toHaveURL(/\/manager\/work$/);
});

test('등록된 다음 확인은 실제 worker heartbeat에 따라 예정과 지연을 구분한다', async ({ page }) => {
  const ids = JSON.parse(workControlFixture('seed')) as { monitor_case: string };
  const resume = await page.request.post(`/api/manager/cases/${ids.monitor_case}/resume-monitoring`, {
    data: { ...mutation(), monitoring_ref: 'monitoring:u05-e2e',
      next_check_at: new Date(Date.now() + 3600_000).toISOString(), evidence_refs: ['evidence:u05-e2e'] },
  });
  expect(resume.status(), await resume.text()).toBe(200);
  workControlFixture('heartbeat-live');
  await page.goto(`/cases/${ids.monitor_case}`);
  await expect(page.locator('[data-next-check="scheduled"]')).toContainText('다시 확인 예정');
  workControlFixture('heartbeat-missing');
  await page.reload();
  await expect(page.locator('[data-next-check="delayed"]')).toContainText('처리 지연');
  await expect(page.locator('[data-next-check="delayed"]')).not.toContainText(/\d월/);
});

test('다른 탭의 변경과 충돌하면 최신 버전을 불러와 다음 명령에 사용한다', async ({ page }) => {
  const ids = JSON.parse(workControlFixture('seed')) as { stop_case: string };
  await page.goto(`/cases/${ids.stop_case}`);
  const otherTab = await page.request.post(`/api/manager/cases/${ids.stop_case}/manual-result`, {
    data: { ...mutation(), result: 'unknown', human_attestation_ref: `attestation:u05-${randomUUID()}`, evidence_refs: [] },
  });
  expect(otherTab.status(), await otherTab.text()).toBe(200);
  await page.getByLabel('작업', { exact: true }).selectOption('stop');
  await page.getByLabel('지시 내용').fill('현재 상태를 확인했습니다');
  await page.getByRole('button', { name: '이 케이스 자동 처리 중지', exact: true }).click();
  await expect(page.getByRole('status').filter({ hasText: '다른 변경이 먼저 저장되었습니다' })).toBeVisible();
  await expect(page.getByText('관찰 중', { exact: true })).toBeVisible();
  // 새 관찰 상태는 takeover만 허용한다. 갱신된 액션과 버전을 함께 사용한다.
  await expect(page.getByRole('button', { name: '이 케이스 자동 처리 중지', exact: true })).toHaveCount(0);
  const saved = page.waitForResponse((response) => response.url().endsWith('/takeover') && response.status() === 200);
  await page.getByRole('button', { name: '내가 처리하기', exact: true }).click();
  await saved;
  await expect(page.getByText('서버에 기록했습니다. 최신 상태를 다시 불러옵니다.')).toBeVisible();
});
