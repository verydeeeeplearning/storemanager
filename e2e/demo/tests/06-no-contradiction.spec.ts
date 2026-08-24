import { expect, test } from '@playwright/test';

import { DEMO_STORE_COUNT, ROUTES } from '../harness';

/**
 * **화면끼리 서로를 반박하지 않는다** (`12_기능_전체목록_및_시연범위.md` §3).
 *
 * 🔴 2026-08-21 실측으로 세 군데를 찾았고, 셋 다 *"눌러 보기 전에는 정상으로 보이는"*
 *    형태였다 — 각 화면은 자기 안에서 일관됐고, **두 화면을 나란히 놓아야만** 어긋났다.
 *    그래서 유닛도 기존 E2E 도 잡지 못했다.
 *
 * | 어디 | 무엇이 어긋났나 | 원인 |
 * |---|---|---|
 * | `/store` ↔ 기능 상세 | "사용 가능" 인데 눌러 들어가면 "사용할 수 없습니다" | 로컬 점주 신원이 **매장 하나에 못박혀** 있었다 |
 * | `/settings/stores` | 12곳 전부 "지도 확인 전" 인데 DB 는 확정 | 시드가 **제품이 만들 수 없는 행**을 심었다 |
 * | `/settings/billing` ↔ `/settings/stores` | 과금 3곳 ↔ 매장 12곳 | 저장 컬럼을 갱신하는 문(`commit_store`)을 시드가 우회했다 |
 *
 * 🔒 **이 검사는 브라우저에서만 가능하다.** 셋 다 "한 화면의 값이 틀렸다" 가 아니라
 *    **"두 화면이 다른 답을 낸다"** 이고, 그것은 두 화면을 실제로 열어야 보인다.
 */

/** 잠금·게이트 문구 — 허브가 "사용 가능" 이라 말한 화면에서는 나오면 안 된다. */
const LOCKED_COPY = [
  '이 기능을 사용할 수 없습니다',
  '아직 열리지 않았습니다',
  '로그인이 필요합니다',
];

test('🔴 허브가 "사용 가능" 이라 한 기능은 눌러도 잠겨 있지 않다', async ({ page }) => {
  await page.goto(ROUTES.store);

  // 열려 있다고 표시된 항목 중 **갈 곳이 있는 것**만 고른다.
  const openLinks = page.locator('li.gate-row[data-unlocked="true"] a');
  const count = await openLinks.count();

  // 🔒 양성 대조 — 링크가 0개면 아래 루프가 통째로 공허하다.
  expect(count, '허브에 진입 가능한 기능 링크가 없다 — 검사가 공허해졌다').toBeGreaterThanOrEqual(4);

  const targets: { label: string; href: string }[] = [];
  for (let index = 0; index < count; index += 1) {
    const link = openLinks.nth(index);
    targets.push({
      label: (await link.innerText()).trim(),
      href: (await link.getAttribute('href')) ?? '',
    });
  }

  /**
   * 🔴 **캠페인만 뺀다 — 여기를 열면 이 스위트가 자기 다음 실행을 깨뜨린다** (2026-08-21 실측).
   *
   * `/store/campaigns` 가 `recommend_campaign` 을 내면 제품이 곧바로
   * `캠페인 기회 검토 필요` 케이스를 만든다(설계다 — 추천은 검토 대상이니까). 그런데
   * 브리핑은 `_cap_nonurgent` 로 결정 카드 수를 제한하므로, 그 케이스가 들어오면
   * 시드한 3건 중 하나가 밀려난다. 결과: **연달아 두 번 돌리면 두 번째 실행의
   * `01-briefing` 이 실패한다.** 한 실행 안에서는 브리핑이 먼저 도니 통과한다 —
   * 그래서 이 결함은 "가끔 빨간" 것처럼 보인다.
   *
   * ⚠️ 이 함정은 **POS 수요 표본을 넣어 캠페인을 연 뒤에 생겼다**. 그전에는
   *    `insufficient_data` 라 케이스가 만들어지지 않았다.
   *
   * 🔒 **덮어 두지 않고 여기 적는다.** 잃는 것은 "허브가 사용 가능이라 한 캠페인이
   *    실제로 안 잠겼다"는 확인 하나다. 그 확인은 `05-no-jargon` 이 캠페인 라우트를
   *    등재하면 되살아난다 — 다만 그러면 같은 함정이 그쪽으로 옮겨간다. 되살릴 때는
   *    스위트 시작 시점의 **상태 리셋**(`e2e:live` 의 `reset_live_e2e.py` 같은 것)을
   *    함께 만들어야 한다.
   */
  const SELF_CORRUPTING = ['/store/campaigns'];
  const visitable = targets.filter((target) => !SELF_CORRUPTING.includes(target.href));
  expect(
    targets.length - visitable.length,
    '제외 대상이 허브에서 사라졌다 — 목록이 낡았으니 위 주석과 함께 갱신하라',
  ).toBe(1);

  for (const target of visitable) {
    await test.step(`${target.label} → ${target.href}`, async () => {
      await page.goto(target.href);
      for (const copy of LOCKED_COPY) {
        await expect(
          page.getByText(copy),
          `허브는 "${target.label}" 을 사용 가능이라 했는데 ${target.href} 는 "${copy}" 라고 말한다`,
        ).toHaveCount(0);
      }
    });
  }
});

test('🔴 과금 대상 매장 수를 두 화면이 같은 값으로 말한다', async ({ page }) => {
  await page.goto(ROUTES.stores);
  const storesSubtitle = await page.locator('header p, .shell-subtitle').first().innerText();
  const onStores = storesSubtitle.match(/과금 대상\s*(\d+)/)?.[1];

  await page.goto(ROUTES.billing);
  const billingBody = await page.locator('body').innerText();
  const onBilling = billingBody.match(/과금 대상 매장\s*(\d+)/)?.[1];

  // 🔒 양성 대조 — 둘 중 하나라도 못 읽었으면 `undefined === undefined` 로 통과한다.
  expect(onStores, '업장 관리에서 과금 대상 수를 못 읽었다').toBeTruthy();
  expect(onBilling, '결제 화면에서 과금 대상 수를 못 읽었다').toBeTruthy();

  expect(
    onBilling,
    `과금 대상 수가 화면마다 다르다 — 업장 관리 ${onStores}곳 · 결제 ${onBilling}곳`,
  ).toBe(onStores);
  expect(Number(onBilling), '시연 시드는 12곳 전부를 과금 대상으로 만든다').toBe(DEMO_STORE_COUNT);
});

test('🔴 DB 가 지도 확정인 매장을 "지도 확인 전" 이라 하지 않는다', async ({ page }) => {
  await page.goto(ROUTES.stores);

  const rows = page.locator('li.gate-row');
  // 🔒 먼저 목록이 실제로 그려졌음을 세운다. 빈 목록이면 아래 부재 검사는 공허하다.
  await expect(rows, '매장 목록이 그려지지 않았다').toHaveCount(DEMO_STORE_COUNT);

  await expect(
    page.getByText('지도 확인 전'),
    '시드는 12곳 모두 지도를 확정했다 — 화면이 DB 와 다른 말을 한다',
  ).toHaveCount(0);

  // 🔒 그리고 **내부 enum 을 그대로 그리지 않는다.** 전에는 배지가 `STORE_ACTIVE` 였다.
  await expect(page.getByText('STORE_ACTIVE')).toHaveCount(0);
  await expect(page.getByText('운영 중').first()).toBeVisible();
});
