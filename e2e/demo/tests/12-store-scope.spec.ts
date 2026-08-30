import { expect, test, type Page } from '@playwright/test';

import { DEMO_CASES, ROUTES, selectDemoStore } from '../harness';
import { actionCell, rows } from '../../fixtures/table';

/**
 * **화면이 어느 매장을 말하는지 밝힌다** (PLAN_59 Phase 6 · 리뷰 A-02·A-03·A-04·A-19).
 *
 * ## 🔴 무엇이 있었나 (실측 2026-08-26)
 *
 * | | |
 * |---|---|
 * | `/ops` 본문의 선택 매장 언급 | **0건** — 그러면서 같은 화면이 다른 매장 케이스를 이름과 함께 보여 줬다 |
 * | `/ops` 근태 카드 | `확인 필요 2건` 아래 **74px** 에 `지금 확인할 일이 없습니다.` |
 * | `/cases/<id>` 본문의 매장명 | **0건**. 화면에 보이는 유일한 매장명은 셸의 **다른 매장** |
 * | 기능 점프 뒤 | 전역 선택 매장이 **조용히** 바뀌고 되돌리는 길이 없다 |
 *
 * ## 🔒 이 spec 이 전제하는 것
 *
 * 시연 시드는 수성점에 직원·근무표·근태를 붙이고, 케이스 셋은 **서로 다른 매장**
 * (칠곡점·해운대점·수성점)에 붙인다. 그 어긋남이 바로 A-04 가 재현되는 조건이다 —
 * 수성점을 보면서 칠곡점 케이스를 여는 것.
 */

async function openOps(page: Page) {
  await page.goto(ROUTES.today);
  // 🔒 선택 매장은 쿠키가 정하고 그 쿠키는 `POST /api/stores/select` 로만 바뀐다.
  await selectDemoStore(page);
  await page.goto(ROUTES.ops);
}

test('A-02 🔒 운영 허브가 본문에 선택 매장을 적는다', async ({ page }) => {
  await openOps(page);

  const scope = page.locator('.ops-scope');
  await expect(scope).toBeVisible();
  // 🔒 셸 크롬이 아니라 **본문**이다 — 헤더의 전환기는 모든 화면에 늘 있으므로 증거가 못 된다.
  await expect(page.locator('main.pos-content .ops-scope')).toHaveCount(1);
  await expect(scope).toContainText('수성점');

  /*
    🔒 **범위가 둘이라는 사실도 함께 말한다.** 지표는 선택 매장, 확인 요청 목록은 전 매장이다.
       그 문장이 없으면 목록의 다른 매장 이름이 지표를 반박하는 것처럼 읽힌다.
  */
  await expect(scope).toContainText('전 매장');
});

test('A-03 🔒 한 카드 안에서 지표와 목록이 서로를 반박하지 않는다', async ({ page }) => {
  await openOps(page);

  const cards = page.locator('[data-ops-area]');
  const count = await cards.count();
  expect(count, '운영 영역 카드가 하나도 없다 — 아래 단언이 공허해진다').toBe(3);

  for (let index = 0; index < count; index += 1) {
    const card = cards.nth(index);
    const label = await card.locator('h2').innerText();

    // 🔒 목록에는 **이름이 있어야** 한다 — 이름이 없으면 "없습니다" 가 무엇이 없다는
    //    말인지 정해지지 않고, 위 지표를 반박하는 문장으로 읽힌다.
    await expect(card.locator('.ops-list-label'), `${label} 카드의 목록에 이름이 없다`)
      .toHaveText('올라온 확인 요청');

    /*
      ⚠️ **범위 없는 옛 문장이 남아 있으면 안 된다.** `지금 확인할 일이 없습니다.` 는
         무엇의 목록인지 말하지 않아서, 지표가 0이 아닌 카드에서 정면으로 모순됐다.
    */
    await expect(card.getByText('지금 확인할 일이 없습니다.'), `${label} 카드에 범위 없는 빈 문구가 남아 있다`)
      .toHaveCount(0);
  }
});

test('A-04 🔒 케이스 상세가 **그 케이스의** 매장을 적는다', async ({ page }) => {
  await page.goto(ROUTES.today);
  // 🔒 셸은 수성점을 보게 하고, 여는 케이스는 **칠곡점** 것이다. 리뷰가 잰 그 어긋남이다.
  await selectDemoStore(page);
  await page.goto(ROUTES.today);

  const card = rows(page.getByRole('region', { name: '내 결정이 필요한 일' }))
    .filter({ hasText: DEMO_CASES[0].store })
    .filter({ hasText: DEMO_CASES[0].title });
  await actionCell(card).getByRole('link').click();
  await page.waitForURL(/\/cases\//);

  const eyebrow = page.locator('.case-hero .eyebrow');
  await expect(eyebrow).toContainText(DEMO_CASES[0].store);
  await expect(eyebrow).toContainText(DEMO_CASES[0].feature);

  // 🔒 셸은 여전히 다른 매장을 보고 있다 — 그래서 본문이 말해야 했다.
  await expect(page.locator('.pos-head-store')).toContainText('수성점');
});

test('A-19 🔒 기능 점프가 매장을 바꾸면 그렇다고 말하고 되돌릴 길을 준다', async ({ page }) => {
  await page.goto(ROUTES.today);
  await selectDemoStore(page);
  await page.goto(ROUTES.today);

  const card = rows(page.getByRole('region', { name: '내 결정이 필요한 일' }))
    .filter({ hasText: DEMO_CASES[0].store })
    .filter({ hasText: DEMO_CASES[0].title });
  await actionCell(card).getByRole('link').click();
  await page.waitForURL(/\/cases\//);

  await page.getByRole('button', { name: /화면에서 자세히 보기/ }).click();
  await page.waitForURL(/\/store\/margin/);

  const notice = page.locator('.store-scope-notice');
  await expect(notice, '매장이 바뀐 것을 화면이 말하지 않는다').toBeVisible();
  await expect(notice).toContainText(DEMO_CASES[0].store);
  await expect(notice.getByRole('button', { name: /수성점으로 되돌리기/ })).toBeVisible();

  // 🔒 되돌리기가 **실제로 되돌린다** — 문구만 있고 안 되면 없느니만 못하다.
  await notice.getByRole('button', { name: /수성점으로 되돌리기/ }).click();
  await expect(page.locator('.pos-head-store')).toContainText('수성점');
});
