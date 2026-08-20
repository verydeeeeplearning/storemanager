import { expect, test } from '@playwright/test';

import { DEMO_PROPOSALS, ROUTES } from '../harness';

/**
 * **S3 — 승인 검토함. 차별점 1번** (`11_시연_시나리오` §1 S3).
 *
 * 🔴 이 화면의 가치는 목록이 아니라 **버튼 문구**다. "에이전트는 제안만 하고 실행하지
 *    않는다" 를 말로 하면 주장이지만, 버튼에 `실행 없음` 이 박혀 있으면 증거다.
 *    그래서 이 spec 이 지키는 것은 개수가 아니라 **그 다섯 글자**다.
 */

test('S3-① 검토 대기 제안이 목록에 있다', async ({ page }) => {
  await page.goto(ROUTES.approvals);

  await expect(page.getByRole('heading', { name: /검토 대기/ })).toBeVisible();
  for (const title of DEMO_PROPOSALS) {
    await expect(page.getByText(title)).toBeVisible();
  }
});

test('S3-② 🔴 버튼이 "실행 없음" 을 명시한다', async ({ page }) => {
  await page.goto(ROUTES.approvals);

  const adopt = page.getByRole('button', { name: '제안 채택 (실행 없음)' });
  const reject = page.getByRole('button', { name: '제안 반려 (실행 없음)' });

  await expect(adopt.first()).toBeVisible();
  await expect(reject.first()).toBeVisible();
  await expect(adopt).toHaveCount(DEMO_PROPOSALS.length);
});

test('S3-③ 각 제안이 적용 매장과 근거를 밝힌다', async ({ page }) => {
  await page.goto(ROUTES.approvals);

  const card = page.locator('article, li, section').filter({ hasText: DEMO_PROPOSALS[0] }).last();
  await expect(card).toContainText('수성점');
  // "채택해도 실행되지 않는다" 를 본문에서도 한 번 더 말한다.
  await expect(card).toContainText(/실제 실행은 하지 않습니다/);
});
