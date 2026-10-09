import { expect, type Locator, type Page } from '@playwright/test';

import { DEV_STORE_ID, runManagerTicks } from './harness';

/** 선택 매장의 대화를 연다. 대화가 없으면 시작한다. */
export async function openConversation(page: Page): Promise<void> {
  await page.goto('/manager');
  const start = page.getByRole('button', { name: '대화 시작하기' });
  const title = page.getByRole('heading', { name: /매니저 대화$/ });
  await expect(start.or(title)).toBeVisible();
  if (await start.isVisible()) await start.click();
  await expect(title).toBeVisible();
  // A previous multi-store test may be the latest conversation. These helpers
  // exercise a single selected store; create it through the actual intake API.
  if (await page.getByLabel('이번 메시지의 매장').isVisible()) {
    const created = await page.request.post('/api/manager/conversations', {
      data: { store_ids: [DEV_STORE_ID], idempotency_key: `single-store-${crypto.randomUUID()}` },
    });
    expect(created.ok(), `단일 매장 대화 생성 실패 (${created.status()})`).toBeTruthy();
    await page.reload();
    await expect(title).toBeVisible();
    await expect(page.getByLabel('이번 메시지의 매장')).toHaveCount(0);
  }
}

export function userRow(page: Page, text: string): Locator {
  return page.locator('li.mgr-message[data-role="user"]', { hasText: text });
}

/** 같은 메시지의 답변 행. 타임라인은 sequence 순이고 답변은 원 메시지 바로 다음이다. */
export function answerRow(page: Page, text: string): Locator {
  return userRow(page, text).locator('xpath=following-sibling::li[1]');
}

export async function sendMessage(page: Page, text: string): Promise<void> {
  await page.getByLabel('매니저에게 보낼 메시지').fill(text);
  await page.getByRole('button', { name: '보내기', exact: true }).click();
  // 🔴 화면에 행이 보이는 것은 접수가 아니다. 전송 중 행도 `data-status`('sending')를 갖는다.
  //    그 상태에서 새로고침하면 요청이 끊겨 메시지가 서버에 닿지 않는다(2026-10-04 실측).
  //    M1 규칙상 전체 새로고침 뒤 미접수 초안은 복원하지 않으므로, 서버가 받은 시각(`.mgr-time`)이
  //    붙은 뒤 새로고침한다. 접수 전 행은 시각이 없다(`TimelineRow.at`).
  //    첫 요청은 dev 서버가 라우트를 컴파일하느라 POST 5.5초, 목록 8.9초가 걸렸다(2026-10-04 실측).
  //    접수 자체를 기다리는 단계이므로 기본 5초보다 길게 기다린다.
  await expect(userRow(page, text).locator('.mgr-time')).toBeVisible({ timeout: 30_000 });
  await page.reload();
  await expect(userRow(page, text)).toBeVisible();
}

/**
 * tick 을 실행하고 새로고침해 답변의 검토 버튼이 나타날 때까지 기다린다.
 *
 * 🔒 한 번에 끝나지 않을 수 있다. 해석 단계와 계획 단계가 각각 tick 의 메시지 pass 를 쓰고,
 *    앞선 실행이 남긴 메시지가 먼저 처리될 수 있다. 상한을 넘으면 실패로 끝낸다.
 */
export async function waitForReview(page: Page, text: string, attempts = 4): Promise<Locator> {
  const answer = answerRow(page, text);
  const review = answer.getByRole('button', { name: '맡길 내용 확인하기' });
  const reports: string[] = [];
  for (let attempt = 0; attempt < attempts; attempt += 1) {
    reports.push(runManagerTicks());
    await page.reload();
    await expect(userRow(page, text)).toBeVisible();
    if (await review.count()) return answer;
  }
  throw new Error(`tick ${attempts}회 뒤에도 '${text}' 의 답변 검토 버튼이 없다\n${reports.join('\n')}`);
}
