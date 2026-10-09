import { expect, test } from '@playwright/test';

import { answerRow, openConversation, sendMessage, userRow, waitForReview } from '../flow';
import { DEV_STORE_ID, RUN_TAG, runManagerTicks } from '../harness';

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

test('다매장 대화는 쿠키를 선택으로 쓰지 않고 점주가 고른 매장을 원래 접수에 고정한다', async ({ page }) => {
  const available = await page.request.get('/api/stores');
  expect(available.ok()).toBeTruthy();
  const stores = (await available.json() as { items: Array<{ id: string; name: string }> }).items;
  const other = stores.find((store) => store.id !== DEV_STORE_ID);
  expect(other, '독립 브라우저 시드에 현재 점주가 볼 수 있는 두 번째 합성 매장이 필요합니다').toBeTruthy();
  const created = await page.request.post('/api/manager/conversations', {
    data: { store_ids: [DEV_STORE_ID, other!.id], idempotency_key: `multi-conversation-${RUN_TAG}` },
  });
  expect(created.ok()).toBeTruthy();
  const conversation = await created.json() as { conversation_id: string };
  await page.goto('/manager');
  const picker = page.getByLabel('이번 메시지의 매장');
  await expect(picker).toHaveValue('');
  const unselected = `어느 매장인지 먼저 확인해 주세요 [unselected ${RUN_TAG}]`;
  const firstRequest = page.waitForRequest((request) => request.method() === 'POST'
    && request.url().includes(`/api/manager/conversations/${conversation.conversation_id}/messages`));
  await sendMessage(page, unselected);
  expect((await firstRequest).postDataJSON()).not.toHaveProperty('selected_store_id');
  runManagerTicks();
  await page.reload();
  await expect(answerRow(page, unselected)).toContainText('어느 매장을 확인할까요?');
  await expect(picker).toHaveValue('');

  await page.setViewportSize({ width: 320, height: 700 });
  await picker.selectOption(other!.id);
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
  const chosen = `선택한 매장의 정보를 확인해 주세요 [selected ${RUN_TAG}]`;
  const selectedRequest = page.waitForRequest((request) => request.method() === 'POST'
    && request.url().includes(`/api/manager/conversations/${conversation.conversation_id}/messages`));
  await sendMessage(page, chosen);
  const original = (await selectedRequest).postDataJSON() as Record<string, unknown>;
  expect(original.selected_store_id).toBe(other!.id);
  await expect(picker).toHaveValue('');

  // Revisit/replay must retain the first selection and request hash, even though
  // the view cookie still points to the first store and the selector is blank.
  const path = `/api/manager/conversations/${conversation.conversation_id}/messages`;
  const replay = await page.request.post(path, { data: original });
  expect(replay.ok()).toBeTruthy();
  expect((await replay.json() as { client_message_id: string }).client_message_id).toBe(original.client_message_id);
  const changed = await page.request.post(path, { data: { ...original, selected_store_id: DEV_STORE_ID } });
  expect(changed.status()).toBe(409);
  await page.reload();
  await expect(userRow(page, chosen)).toHaveCount(1);
});
