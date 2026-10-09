import { expect, test } from '@playwright/test';

import { answerRow, openConversation, sendMessage, waitForReview } from '../flow';
import { FIXED_MODEL_PREFIX, RUN_TAG } from '../harness';

/**
 * PLAN68 U04 텍스트 의도 검토 — 실 API·실 DB, 모델만 고정 응답.
 *
 * 🔒 단언은 이번 실행의 `RUN_TAG` 가 든 메시지만 대상으로 한다. 시연 DB 에는 이전 실행의
 *    대화와 초안이 남아 있다.
 */

test('맡긴 일을 접수하지 않으면 그 상태가 새로고침 뒤에도 서버에서 복원된다', async ({ page }) => {
  const text = `오늘 상품별 마진을 확인해 주세요. [dismiss ${RUN_TAG}]`;
  await openConversation(page);
  await sendMessage(page, text);
  const answer = await waitForReview(page, text);

  await answer.getByRole('button', { name: '맡길 내용 확인하기' }).click();
  const card = answer.locator('li.mgr-intent').first();
  await expect(card.locator('.mgr-intent-summary')).toContainText(FIXED_MODEL_PREFIX);
  await card.getByRole('button', { name: '접수하지 않기' }).click();
  await expect(card).toContainText('접수하지 않기로 했어요.');
  await expect(card.getByRole('button')).toHaveCount(0);

  await page.reload();
  const restored = answerRow(page, text);
  await restored.getByRole('button', { name: '맡길 내용 확인하기' }).click();
  const restoredCard = restored.locator('li.mgr-intent').first();
  await expect(restoredCard).toContainText('접수하지 않기로 했어요.');
  await expect(restoredCard.getByRole('button')).toHaveCount(0);
});

test('초안을 맡기면 업무 접수 결과와 업무 링크가 보인다', async ({ page }) => {
  const text = `오늘 상품별 마진을 확인해 주세요. [confirm ${RUN_TAG}]`;
  await openConversation(page);
  await sendMessage(page, text);
  const answer = await waitForReview(page, text);

  await answer.getByRole('button', { name: '맡길 내용 확인하기' }).click();
  const card = answer.locator('li.mgr-intent').first();
  await expect(card.locator('.mgr-intent-summary')).toContainText(FIXED_MODEL_PREFIX);
  await card.getByRole('button', { name: '이 업무 맡기기' }).click();
  await expect(card).toContainText('업무가 접수됐어요.');
  await expect(card.getByRole('link', { name: '업무 보기' })).toHaveAttribute('href', /^\/cases\//);

  // The autonomous intake has a receipt/snapshot, with no acceptance decision.
  // Reloading must restore that acceptance rather than offering a second intake.
  await page.reload();
  const restored = answerRow(page, text);
  const response = page.waitForResponse((result) => result.url().includes('/api/manager/intents?'));
  await restored.getByRole('button', { name: '맡길 내용 확인하기' }).click();
  const payload = await (await response).json() as { accepted_outcomes: Array<{
    acceptance_decision_id: string | null; command_receipt_id: string; snapshot_id: string;
  }> };
  expect(payload.accepted_outcomes).toHaveLength(1);
  expect(payload.accepted_outcomes[0].acceptance_decision_id).toBeNull();
  expect(payload.accepted_outcomes[0].command_receipt_id).toBeTruthy();
  expect(payload.accepted_outcomes[0].snapshot_id).toBeTruthy();
  const restoredCard = restored.locator('li.mgr-intent').first();
  await expect(restoredCard).toContainText('업무가 접수됐어요.');
  await expect(restoredCard.getByRole('link', { name: '업무 보기' })).toHaveAttribute('href', /^\/cases\//);
  await expect(restoredCard.getByRole('button', { name: '이 업무 맡기기' })).toHaveCount(0);
});

test('묶음 목표는 원래 제목과 완료 조건을 보고 전체 항목을 한 번에 접수한다', async ({ page }) => {
  const text = `묶음 목표로 상품별 마진을 확인해 주세요. [goal ${RUN_TAG}]`;
  await openConversation(page);
  await sendMessage(page, text);
  const answer = await waitForReview(page, text);
  const reviewResponse = page.waitForResponse((response) => response.url().includes('/api/manager/intents?'));
  await answer.getByRole('button', { name: '맡길 내용 확인하기' }).click();
  const reviewed = await (await reviewResponse).json() as { items: Array<{
    intent_id: string; draft_version: number; preview_hash: string; target_refs: string[];
    goal_id: string; goal_title: string; declared_completion_conditions: string[];
  }> };
  expect(reviewed.items).toHaveLength(2);
  const goal = reviewed.items[0].goal_id;
  expect(goal).toBeTruthy();
  expect(reviewed.items.every((item) => item.goal_id === goal)).toBeTruthy();
  await expect(answer.getByRole('heading', { name: reviewed.items[0].goal_title })).toBeVisible();
  for (const item of reviewed.items) {
    expect(item.declared_completion_conditions.length).toBeGreaterThan(0);
    for (const condition of item.declared_completion_conditions) await expect(answer.getByText(condition, { exact: true })).toBeVisible();
  }
  await expect(answer.getByRole('button', { name: '이 업무 맡기기' })).toHaveCount(0);
  await page.setViewportSize({ width: 320, height: 700 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
  const exact = reviewed.items.map((item) => ({
    intent_id: item.intent_id, draft_version: item.draft_version,
    expected_version: item.draft_version, preview_hash: item.preview_hash,
    resolved_target_refs: item.target_refs,
  }));
  // The existing server guard must still reject a partial goal.
  const partial = await page.request.post('/api/manager/intents/confirm', {
    data: { items: [exact[0]], idempotency_key: `partial-goal-${RUN_TAG}` },
  });
  expect(partial.status()).toBe(409);
  const request = page.waitForRequest((result) => result.method() === 'POST'
    && result.url().endsWith('/api/manager/intents/confirm'));
  const acceptedResponse = page.waitForResponse((result) => result.request().method() === 'POST'
    && result.url().endsWith('/api/manager/intents/confirm'));
  await answer.getByRole('button', { name: '이 목표 함께 맡기기' }).click();
  const original = (await request).postDataJSON() as { items: typeof exact; idempotency_key: string };
  expect(original.items).toEqual([...exact].sort((a, b) => a.intent_id.localeCompare(b.intent_id)));
  const accepted = await (await acceptedResponse).json() as {
    command_receipt_id: string; outcomes: Array<{ goal_id: string; case_ids: string[] }>;
  };
  expect(accepted.outcomes).toHaveLength(2);
  expect(accepted.outcomes.every((item) => item.goal_id === goal && item.case_ids.length === 1)).toBeTruthy();
  expect(new Set(accepted.outcomes.map((item) => item.case_ids[0])).size).toBe(2);
  await expect(answer.locator('.mgr-status[data-status="accepted"]')).toHaveCount(2);
  const replay = await page.request.post('/api/manager/intents/confirm', { data: original });
  expect(replay.ok()).toBeTruthy();
  expect((await replay.json() as { command_receipt_id: string }).command_receipt_id).toBe(accepted.command_receipt_id);
  await page.reload();
  const restored = answerRow(page, text);
  await restored.getByRole('button', { name: '맡길 내용 확인하기' }).click();
  await expect(restored.getByRole('heading', { name: reviewed.items[0].goal_title })).toBeVisible();
  await expect(restored.locator('.mgr-status[data-status="accepted"]')).toHaveCount(2);
  await expect(restored.getByRole('button', { name: '이 목표 함께 맡기기' })).toHaveCount(0);
  await expect(restored.getByRole('link', { name: '업무 보기' })).toHaveCount(2);
});
