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
});
