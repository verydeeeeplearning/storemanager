/**
 * keyboard-shell — **셸을 키보드만으로 지날 수 있는가** (PLAN_59 Phase 2).
 *
 * 🔴 2026-08-26 리뷰 실측:
 *    - 건너뛰기 링크가 없어 본문 첫 요소까지 **Tab 을 9~11번** 눌러야 했다(D-04, WCAG 2.4.1
 *      Bypass Blocks). 셸이 매 화면에 같은 줄(브랜드 + 메뉴 6 + 계정)을 반복하므로 화면을
 *      옮길 때마다 그 줄을 처음부터 다시 지난다.
 *    - 본문 컨테이너가 `<div>` 라 `<main>` 랜드마크가 **어느 화면에도 없었다** — 스크린리더
 *      의 "본문으로" 이동이 불가능하고 건너뛰기 링크의 목적지도 없다(D-04, WCAG 1.3.1).
 *    - 매장 스위처가 `role="listbox"` + `role="option"` 을 선언해 놓고 화살표·Home·End 가
 *      **하나도 구현돼 있지 않았고**, 열린 목록에 **Esc 도 바깥 클릭도 없었다**(D-03·D-05).
 *      역할이 약속한 조작이 없으면 사용자는 자기가 잘못 눌렀다고 생각한다.
 *
 * 🔒 **역할은 동작에 맞춰 내렸다** — 목록상자가 아니라 펼침 버튼 + 버튼 목록이다. 그래서
 *    이 spec 은 `role=option` 을 찾지 않는다. 지키는 사실은 역할 이름이 아니라 **조작**이다:
 *    Esc 로 닫히고 포커스가 돌아오는가, 화살표로 항목 사이를 옮기는가, 바깥을 누르면 닫히는가.
 */
import { expect, test } from '../fixtures/seed-state';

/** 포커스가 지금 어디 있는지 — 셸 요소를 알아볼 수 있을 만큼만. */
async function focusInfo(page: import('@playwright/test').Page) {
  return page.evaluate(() => {
    const el = document.activeElement as HTMLElement | null;
    if (!el) return null;
    const r = el.getBoundingClientRect();
    return {
      tag: el.tagName,
      id: el.id,
      cls: el.className,
      text: (el.textContent ?? '').trim().slice(0, 30),
      top: Math.round(r.top),
      bottom: Math.round(r.bottom),
    };
  });
}

test('건너뛰기 링크가 첫 정거장이고, 누르면 본문으로 간다', async ({ page }) => {
  await page.goto('/today');
  await expect(page.locator('.pos-rail')).toBeVisible();

  // 🔒 양성 대조 — 링크가 DOM 에 없으면 아래 단언은 "Tab 이 딴 데 갔다" 로만 실패해
  //    원인을 안 가리킨다.
  await expect(page.locator('.pos-skip'), '건너뛰기 링크가 DOM 에 없다').toHaveCount(1);

  /* 🔒 평소에는 화면 밖에 있어야 한다. `display:none` 이면 포커스를 못 받아 링크가 아예
     없는 것과 같고, 그냥 보이면 매 화면 좌상단을 늘 차지한다. */
  const resting = await page.locator('.pos-skip').boundingBox();
  expect(resting!.y + resting!.height, '건너뛰기 링크가 포커스 전에 화면 안에 있다').toBeLessThan(0);

  await page.keyboard.press('Tab');
  const first = await focusInfo(page);
  expect(first?.cls, `첫 Tab 이 건너뛰기 링크가 아니다: ${JSON.stringify(first)}`).toContain('pos-skip');
  // 포커스를 받으면 화면 안으로 들어온다 — 안 그러면 사용자는 자기가 무엇을 눌렀는지 모른다.
  expect(first!.top, '포커스를 받았는데도 화면 밖이다').toBeGreaterThanOrEqual(0);

  await page.keyboard.press('Enter');
  const landed = await focusInfo(page);
  expect(landed?.id, `건너뛰기 후 포커스가 본문이 아니다: ${JSON.stringify(landed)}`).toBe('pos-content');
});

test('본문이 main 랜드마크다', async ({ page }) => {
  await page.goto('/today');
  const main = page.locator('main#pos-content.pos-content');
  await expect(main, '<main id="pos-content"> 가 없다 — 건너뛰기 목적지도 랜드마크도 사라진다').toHaveCount(1);
  // 셸이 소유하므로 화면마다 있어야 한다. 하나 더 있으면 랜드마크가 모호해진다.
  await expect(page.locator('main')).toHaveCount(1);
});

test.describe('매장 스위처 키보드', () => {
  test.beforeEach(async ({ page, seedTo }) => {
    /* 🔒 **다점포 갈래로 연다.** 매장이 하나면 목록에 항목이 하나뿐이라 화살표 이동이
       공허하게 통과한다(어디로 옮겨도 자기 자신). */
    await seedTo('onboarding:multi-store');
    await page.goto('/today');
  });

  test('Esc 로 닫히고 포커스가 트리거로 돌아온다', async ({ page }) => {
    const trigger = page.locator('.pos-storepick-current');
    await trigger.click();
    await expect(page.locator('.pos-storepick-list')).toBeVisible();

    await page.keyboard.press('Escape');
    await expect(page.locator('.pos-storepick-list'), 'Esc 를 눌렀는데 목록이 남아 있다').toHaveCount(0);

    const back = await focusInfo(page);
    expect(back?.cls, `Esc 후 포커스가 트리거로 안 돌아왔다: ${JSON.stringify(back)}`)
      .toContain('pos-storepick-current');
  });

  test('화살표·Home·End 로 항목 사이를 옮긴다', async ({ page }) => {
    await page.locator('.pos-storepick-current').click();
    const items = page.locator('.pos-storepick-list button');
    // 🔒 양성 대조 — 항목이 2개 미만이면 아래 이동 단언은 전부 공허하다.
    expect(await items.count(), '다점포 갈래인데 목록 항목이 2개 미만이다').toBeGreaterThanOrEqual(2);

    const nameAt = async (index: number) =>
      (await items.nth(index).locator('.pos-storepick-name').textContent())?.trim();
    const focusedName = async () =>
      (await focusInfo(page))?.text.replace(/\s+/g, ' ').trim() ?? '';

    await items.first().focus();
    await page.keyboard.press('ArrowDown');
    expect(await focusedName(), 'ArrowDown 이 둘째 항목으로 안 갔다').toContain((await nameAt(1))!);

    await page.keyboard.press('ArrowUp');
    expect(await focusedName(), 'ArrowUp 이 첫째 항목으로 안 돌아왔다').toContain((await nameAt(0))!);

    await page.keyboard.press('End');
    const last = (await items.count()) - 1;
    expect(await focusedName(), 'End 가 마지막 항목으로 안 갔다').toContain((await nameAt(last))!);

    await page.keyboard.press('Home');
    expect(await focusedName(), 'Home 이 첫 항목으로 안 갔다').toContain((await nameAt(0))!);
  });

  test('바깥을 누르면 닫힌다', async ({ page }) => {
    await page.locator('.pos-storepick-current').click();
    await expect(page.locator('.pos-storepick-list')).toBeVisible();

    // 헤더 제목은 스위처 바깥이면서 항상 있는 자리다.
    await page.locator('.pos-head-title h1').click();
    await expect(page.locator('.pos-storepick-list'), '바깥을 눌렀는데 목록이 남아 있다').toHaveCount(0);
  });

  test('지금 매장이 목록에서 표시된다', async ({ page }) => {
    /* 🔴 이 검사가 있는 이유: 역할을 내리며 `aria-selected` 가 사라졌고, 그 속성을 집던
       CSS 규칙이 **아무것도 안 칠하게** 됐다(`refactor-blinds-the-sensor`). 지키려던
       사실 — *"지금 어느 매장을 보고 있는지 목록에서 보인다"* — 을 속성 이름이 아니라
       사실로 적는다. */
    await page.locator('.pos-storepick-current').click();
    const current = page.locator('.pos-storepick-list button[aria-current]');
    await expect(current, '목록에 현재 매장 표시가 없거나 둘 이상이다').toHaveCount(1);

    const marked = (await current.locator('.pos-storepick-name').textContent())?.trim();
    const shown = (await page.locator('.pos-storepick-current .pos-storepick-name').textContent())?.trim();
    expect(marked, '표시된 항목이 트리거가 말하는 매장과 다르다').toBe(shown);
  });
});
