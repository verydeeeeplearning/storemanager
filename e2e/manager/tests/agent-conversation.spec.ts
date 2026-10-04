import { expect, test } from '@playwright/test';

import { answerRow, openConversation, sendMessage, userRow, waitForReview } from '../flow';
import { RUN_TAG } from '../harness';

/** PLAN68 U03 지속 대화·재방문 — 실 API·실 DB, 모델만 고정 응답. */

test('다른 목적지로 갔다가 돌아오면 보낸 메시지와 답변이 같은 대화에 남아 있다', async ({ page }) => {
  const text = `재고 말고 마진만 봐 주세요. [revisit ${RUN_TAG}]`;
  await openConversation(page);
  await sendMessage(page, text);
  await waitForReview(page, text);

  // U02 열린 셸: 세 목적지 중 지금 화면 하나만 aria-current 를 가진다.
  const work = page.getByRole('link', { name: '맡긴 일' });
  const manager = page.getByRole('link', { name: '매니저', exact: true });
  await expect(manager).toHaveAttribute('aria-current', 'page');
  await work.click();
  await expect(page).toHaveURL(/\/manager\/work$/);
  await expect(work).toHaveAttribute('aria-current', 'page');
  await expect(manager).not.toHaveAttribute('aria-current', 'page');
  await manager.click();
  await expect(page).toHaveURL(/\/manager$/);
  await expect(manager).toHaveAttribute('aria-current', 'page');
  await expect(userRow(page, text)).toHaveCount(1);
  await expect(answerRow(page, text).getByRole('button', { name: '맡길 내용 확인하기' })).toBeVisible();
});

test('Enter 는 줄바꿈이고 메시지는 보내기 버튼으로만 전송된다', async ({ page }) => {
  await openConversation(page);
  const input = page.getByLabel('매니저에게 보낼 메시지');
  const first = `첫 줄 ${RUN_TAG}`;
  await input.click();
  await input.pressSequentially(first);
  await input.press('Enter');
  await input.pressSequentially('둘째 줄');
  await expect(input).toHaveValue(`${first}\n둘째 줄`);
  // 개수를 세지 않는다. 기록은 화면이 열린 뒤 따로 불러오므로 개수는 시점에 따라 달라진다.
  await expect(userRow(page, first)).toHaveCount(0);
  // 보내지 않은 초안을 남기지 않는다. 다음 실행이 이 문장을 서버 메시지로 오인하지 않게 한다.
  await input.fill('');
});

test('검토 카드를 연 대화 화면은 320px 에서 가로로 넘치지 않는다', async ({ page }) => {
  const text = `오늘 상품별 마진을 확인해 주세요. [narrow ${RUN_TAG}]`;
  await openConversation(page);
  await sendMessage(page, text);
  const answer = await waitForReview(page, text);
  await page.setViewportSize({ width: 320, height: 700 });
  await answer.getByRole('button', { name: '맡길 내용 확인하기' }).click();
  await expect(answer.locator('li.mgr-intent').first()).toBeVisible();
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
});
