import { expect, test } from '@playwright/test';
import { openConversation, sendMessage, waitForReview } from '../flow';
import { RUN_TAG, runManagerTicks } from '../harness';
import { requireNativeProfile } from '../fixtures/native-work';

test.beforeAll(() => { requireNativeProfile(); });

test('실제 예정 확인이 남긴 비공개 질문을 읽으며 별도 대화가 지난 업무를 자동 재개하지 않는다', async ({ page }) => {
  const text = `지원사업을 짧은 확인으로 맡기고 지시가 충돌하면 점주에게 질문해 주세요. [owner-question ${RUN_TAG}]`;
  await openConversation(page);
  await sendMessage(page, text);
  const answer = await waitForReview(page, text);
  const reviewedResponse = page.waitForResponse((response) => response.url().includes('/api/manager/intents?'));
  await answer.getByRole('button', { name: '맡길 내용 확인하기' }).click();
  const reviewed = await (await reviewedResponse).json() as { items: Array<{ kind: string; due_at: string | null; store_id: string }> };
  const check = reviewed.items.find((item) => item.kind === 'check');
  expect(check?.due_at).toBeTruthy();
  await expect(answer.getByText('예정 확인', { exact: true })).toBeVisible();
  const due = Date.parse(check!.due_at!);
  expect(Number.isFinite(due)).toBeTruthy();
  await answer.getByRole('button', { name: '이 업무 맡기기' }).click();
  const caseHref = await answer.getByRole('link', { name: '업무 보기' }).getAttribute('href');
  expect(caseHref).toMatch(/^\/cases\/[0-9a-f-]+$/);
  const questionHref = `${caseHref}?from=work`;
  await expect.poll(() => Date.now(), { timeout: 30_000, intervals: [250] }).toBeGreaterThanOrEqual(due);
  for (let round = 0; round < 4; round += 1) {
    runManagerTicks();
    await page.reload();
    if (await page.locator(`a[href="${questionHref}"]`).count()) break;
  }
  // The displayed link comes only from the real current private note API.
  const questionCard = page.getByRole('region', { name: '현재 점주 질문' }).getByRole('listitem')
    .filter({ has: page.locator(`a[href="${questionHref}"]`) });
  await expect(questionCard).toBeVisible();
  const storeId = check!.store_id;
  const currentResponse = await page.request.get(`/api/manager/questions?store_id=${storeId}`);
  expect(currentResponse.ok()).toBeTruthy();
  const current = await currentResponse.json() as { items: Array<{ note_id: string; body: string; result_ref: string; case_id: string }> };
  const question = current.items.find((item) => questionHref === `/cases/${item.case_id}?from=work`)!;
  expect(question).toBeTruthy();
  const activityResponse = await page.request.get(`/api/manager/activity?store_id=${storeId}`);
  expect(activityResponse.ok()).toBeTruthy();
  const activity = await activityResponse.json() as { items: Array<{ kind: string; case_id: string | null }> };
  expect(activity.items.some((item) => item.kind === 'owner_question' && item.case_id === question.case_id)).toBeTruthy();
  expect(JSON.stringify(activity)).not.toContain(question.body);
  await expect(questionCard.getByText(question.body, { exact: true })).toBeVisible();
  await expect(questionCard.getByText('이 업무는 점주님의 판단을 기다리고 있습니다.', { exact: true })).toBeVisible();
  await sendMessage(page, `오늘 매장 정보를 알려 주세요. [separate-request ${RUN_TAG}]`);
  runManagerTicks();
  await page.reload();
  const afterResponse = await page.request.get(`/api/manager/questions?store_id=${storeId}`);
  expect(afterResponse.ok()).toBeTruthy();
  const after = await afterResponse.json() as typeof current;
  expect(after.items.find((item) => item.note_id === question.note_id)).toEqual(question);
  await expect(questionCard.getByText(question.body, { exact: true })).toBeVisible();
  await page.setViewportSize({ width: 320, height: 700 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
});
