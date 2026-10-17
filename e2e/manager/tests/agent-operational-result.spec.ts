import { expect, test } from '@playwright/test';
import { acceptNativeWork, caseDetail, publishMarginInputs, requireNativeProfile, settleNativeMargin } from '../fixtures/native-work';
import { MANAGER_DEMO_BUSINESS_DATE, RUN_TAG } from '../harness';

test.beforeAll(() => { requireNativeProfile(); });

test('실제 원천 확인 결과를 업무 상세에서 읽고 새로고침·중지 뒤에도 기록된 결과로 구분한다', async ({ page }) => {
  test.setTimeout(180_000);
  const accepted = await acceptNativeWork(page,
    `오늘 상품별 마진을 확인해 주세요. [reobserve retained-result-${RUN_TAG}]`);
  expect(accepted.draft.business_date).toBe(MANAGER_DEMO_BUSINESS_DATE);
  const menu = await publishMarginInputs(page, MANAGER_DEMO_BUSINESS_DATE, 'native-result');
  const detail = await settleNativeMargin(page, accepted.caseId, MANAGER_DEMO_BUSINESS_DATE, menu);
  const recorded = detail.operational_result;
  expect(recorded).toBeTruthy();
  expect(recorded!.result_ref).toMatch(/^manager-operational-output:[0-9a-f-]{36}$/);
  expect(Object.keys(recorded!).sort()).toEqual(['body', 'created_at', 'result_ref']);
  expect(recorded!.body).toContain('고정 모델 시연: [native margin]');
  expect(Number.isFinite(Date.parse(recorded!.created_at))).toBeTruthy();
  expect(detail.case.lifecycle).not.toBe('resolved');
  await page.goto(accepted.href);
  const result = page.getByRole('region', { name: '기록된 확인 결과' });
  await expect(result.getByText(recorded!.body, { exact: true })).toBeVisible();
  await expect(result.getByText(/기록 시각/)).toBeVisible();
  await expect(result).not.toContainText(recorded!.result_ref);
  await page.reload();
  expect((await caseDetail(page, accepted.caseId)).operational_result).toEqual(recorded);
  await expect(result.getByText(recorded!.body, { exact: true })).toBeVisible();
  const stop = await page.request.post(`/api/manager/cases/${accepted.caseId}/stop`, {
    data: { expected_case_version: detail.case.version, idempotency_key: `retained-stop-${RUN_TAG}`,
      actor_intent: '이 업무의 자동 처리를 중지합니다', client_observed_at: new Date().toISOString() },
  });
  expect(stop.ok(), await stop.text()).toBeTruthy();
  await page.reload();
  const stopped = await caseDetail(page, accepted.caseId);
  // 진행 중인 업무의 중지는 정본 상태 기계에서 사람 인수 대기(needs_takeover)다.
  // 취소(cancelled)는 실행 전 업무에만 해당한다. 기록된 결과는 그대로 남아야 한다.
  expect(stopped.case.lifecycle).toBe('needs_takeover');
  expect(stopped.operational_result).toEqual(recorded);
  await expect(result.getByText(recorded!.body, { exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: '이 케이스 자동 처리 중지', exact: true })).toHaveCount(0);
  await page.setViewportSize({ width: 320, height: 700 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
  await expect(result.getByText(recorded!.body, { exact: true })).toBeVisible();
});
