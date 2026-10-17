import { expect, test } from '@playwright/test';
import { acceptNativeWork, caseDetail, nativeWork, publishMarginInputs, requireNativeProfile, settleNativeMargin } from '../fixtures/native-work';
import { MANAGER_DEMO_BUSINESS_DATE, RUN_TAG, runManagerTicks } from '../harness';

test.beforeAll(() => { requireNativeProfile(); });

test('점주는 접수 당시 완료 조건을 직접 확인하고 기록하며 같은 요청을 다시 보내도 기록이 하나다', async ({ page }) => {
  test.setTimeout(180_000);
  const text = `상품별 마진을 확인해 주세요. [reobserve human-completion-${RUN_TAG}]`;
  const accepted = await acceptNativeWork(page, text);
  expect(accepted.draft.business_date).toBe(MANAGER_DEMO_BUSINESS_DATE);
  const menu = await publishMarginInputs(page, MANAGER_DEMO_BUSINESS_DATE, 'native-completion');
  await settleNativeMargin(page, accepted.caseId, MANAGER_DEMO_BUSINESS_DATE, menu);
  const before = nativeWork(accepted.caseId);
  expect(before.tool_receipts.some((item) => item.action === 'record_result')).toBeTruthy();
  expect(before.case.lifecycle).not.toBe('resolved');
  expect(before.human_confirmation_count).toBe(0);
  await page.goto(accepted.href);
  const panel = page.getByRole('region', { name: '점주의 완료 조건 확인' });
  const reviewResponse = page.waitForResponse((response) => response.url().includes('/completion-attestation?'));
  await page.getByRole('button', { name: '완료 조건 확인하기' }).click();
  const review = await (await reviewResponse).json() as {
    case_id: string; store_id: string; accepted_snapshot_id: string; contract_hash: string;
    case_version: number; completion_conditions: string[];
  };
  expect(review.completion_conditions.length).toBeGreaterThan(0);
  for (const condition of review.completion_conditions) await expect(panel.getByText(condition, { exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: '내 확인 기록하기' })).toBeDisabled();
  await page.getByLabel('완료 조건을 모두 직접 확인했습니다').check();
  const confirmationResponse = page.waitForResponse((response) => response.request().method() === 'POST'
    && response.url().includes('/completion-attestation'));
  await page.getByRole('button', { name: '내 확인 기록하기' }).click();
  const response = await confirmationResponse;
  expect(response.ok()).toBeTruthy();
  const proof = await response.json() as { attestation_id: string; confirmed: boolean; recorded_at: string };
  const requestBody = response.request().postDataJSON();
  expect(requestBody.expected_case_version).toBe(review.case_version);
  expect(requestBody.accepted_snapshot_id).toBe(review.accepted_snapshot_id);
  expect(requestBody.contract_hash).toBe(review.contract_hash);
  expect(proof.confirmed).toBe(true);
  expect(Object.keys(proof).sort()).toEqual(['attestation_id', 'confirmed', 'recorded_at']);
  await expect(page.getByText('완료 조건을 직접 확인했다고 기록했습니다.', { exact: true })).toBeVisible();
  const replay = await page.request.post(response.url(), { data: requestBody });
  expect(replay.ok()).toBeTruthy();
  expect(await replay.json()).toEqual(proof);
  await page.reload();
  const restoredResponse = page.waitForResponse((item) => item.url().includes('/completion-attestation?'));
  await page.getByRole('button', { name: '완료 조건 확인하기' }).click();
  const restored = await (await restoredResponse).json();
  expect(restored.case_version).toBe(review.case_version);
  expect(restored.latest_confirmation).toEqual(proof);
  await expect(page.getByText(/최근 확인: 직접 확인함/)).toBeVisible();
  expect(nativeWork(accepted.caseId).human_confirmation_count).toBe(1);
  for (let round = 0; round < 4; round += 1) {
    runManagerTicks();
    if ((await caseDetail(page, accepted.caseId)).case.lifecycle === 'resolved') break;
  }
  const completed = nativeWork(accepted.caseId);
  expect(completed.case.lifecycle).toBe('resolved');
  expect(completed.tool_receipts.some((item) => item.action === 'complete_case' && item.terminal)).toBeTruthy();
  expect(completed.human_confirmation_count).toBe(1);
  await page.reload();
  await page.setViewportSize({ width: 320, height: 700 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
});
