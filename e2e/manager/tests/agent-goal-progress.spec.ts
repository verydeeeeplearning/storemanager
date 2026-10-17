import { expect, test } from '@playwright/test';

import { openConversation, sendMessage, waitForReview } from '../flow';
import { RUN_TAG } from '../harness';
import { requireNativeProfile } from '../fixtures/native-work';

/**
 * PLAN70 7.9 목표 진척(A3) — 실 API·실 DB, 모델만 고정 응답.
 *
 * ⚠️ 작성만 했고 실행하지 않았다(p7e). 통합 담당이 `playwright.manager.config.ts` 로 실행한다.
 * 🔒 묶음 목표 접수는 `agent-intake.spec.ts` 가 이미 검증한다. 여기서는 그 결과로 생긴
 *    목표가 '맡긴 일' 화면에 사실 집계로만 보이고 달성을 말하지 않는지를 본다.
 */

test.beforeAll(() => { requireNativeProfile(); });

test('묶음 목표를 맡기면 맡긴 일 화면에 업무 수와 남은 일만 보이고 달성은 말하지 않는다', async ({ page }) => {
  const text = `묶음 목표로 상품별 마진을 확인해 주세요. [goal-progress ${RUN_TAG}]`;
  await openConversation(page);
  await sendMessage(page, text);
  const answer = await waitForReview(page, text);
  const reviewResponse = page.waitForResponse((response) => response.url().includes('/api/manager/intents?'));
  await answer.getByRole('button', { name: '맡길 내용 확인하기' }).click();
  const reviewed = await (await reviewResponse).json() as { items: Array<{ goal_title: string }> };
  expect(reviewed.items).toHaveLength(2);
  const goalTitle = reviewed.items[0].goal_title;
  const acceptedResponse = page.waitForResponse((result) => result.request().method() === 'POST'
    && result.url().endsWith('/api/manager/intents/confirm'));
  await answer.getByRole('button', { name: '이 목표 함께 맡기기' }).click();
  expect((await acceptedResponse).ok()).toBeTruthy();

  const goalsResponse = page.waitForResponse((result) => result.url().includes('/api/manager/goals?'));
  await page.getByRole('link', { name: '맡긴 일', exact: true }).click();
  await expect(page).toHaveURL(/\/manager\/work$/);
  const response = await goalsResponse;
  expect(response.ok()).toBeTruthy();
  const payload = await response.json() as { goals: Array<{
    goal_id: string; title: string | null; own: boolean; item_count: number;
    counts: Record<string, number>; items: Array<{ case_id: string; state: string }>;
  }> };
  const goal = payload.goals.find((entry) => entry.title === goalTitle);
  expect(goal).toBeTruthy();
  expect(goal!.own).toBe(true);
  expect(goal!.item_count).toBe(2);
  expect(goal!.items).toHaveLength(2);
  // 백엔드가 달성·성공을 뜻하는 필드를 내지 않는다.
  expect(Object.keys(goal!)).not.toContain('achieved');
  expect(JSON.stringify(payload)).not.toMatch(/achiev|success/i);

  const panel = page.getByRole('region', { name: '성수점 목표 진척', exact: true });
  // 고정 모델의 목표 제목은 실행마다 같아서, 같은 DB 에 앞선 실행의 목표 카드가 남아 있다. 방금 접수한
  // 목표는 자기 업무 링크로 구분한다(제목만으로 찾으면 두 번째 실행부터 strict mode 위반이 난다).
  const card = panel.getByRole('region', { name: goalTitle, exact: true })
    .filter({ has: page.locator(`a[href="/cases/${goal!.items[0].case_id}"]`) });
  await expect(card.getByText('2개 중 0개 완료')).toBeVisible();
  await expect(card.getByText('묶인 업무의 현재 상태예요. 목표를 이뤘는지는 판단하지 않아요.')).toBeVisible();
  await expect(card.getByRole('heading', { name: '남은 일' })).toBeVisible();
  for (const item of goal!.items) {
    await expect(card.locator(`a[href="/cases/${item.case_id}"]`)).toBeVisible();
  }
  // 영문 ref 와 UUID 는 화면 문장에 나오지 않는다.
  const visible = (await panel.innerText());
  expect(visible).not.toContain(goal!.goal_id);
  expect(visible).not.toMatch(/manager-goal:|in_progress|awaiting_decision/);
  await expect(panel.getByText(/달성|성공/)).toHaveCount(0);

  await page.setViewportSize({ width: 320, height: 700 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
  const refreshResponse = page.waitForResponse((result) => result.url().includes('/api/manager/goals?'));
  const refresh = panel.getByRole('button', { name: '목표 진척 다시 확인하기' });
  await refresh.click();
  expect((await refreshResponse).ok()).toBeTruthy();
  await expect(refresh).toBeEnabled();
  await expect(panel.getByRole('alert')).toHaveCount(0);
});
