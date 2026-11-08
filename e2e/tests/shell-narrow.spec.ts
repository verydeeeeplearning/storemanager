/**
 * shell-narrow — **좁은 폭에서 셸이 자리를 얼마나 먹고, 밖으로 나가지 않는가** (PLAN_59 Phase 2).
 *
 * 🔴 2026-08-26 리뷰 실측:
 *    - `--rail` 이 72px 로 접히는 프리셋(≤1199px, **PoS 4:3 1024×768 포함**)에서
 *      매장 스위처만 접힘 규칙을 못 받아 **97px** 로 렌더됐다. `x = -13..84` —
 *      **화면 왼쪽 밖으로 13px** 나갔다(C-02, P0).
 *    - 320px 에서 레일 72px + 본문 여백 40px = 고정 크롬 **112px(35%)**, 내용에 남는 폭
 *      **208px**. 이것이 등록 폼·알림 카드·지표 타일이 그 폭에서 터지는 공통 조건이다(C-12).
 *    - 1199px → 1200px 에서 카드가 **3열 → 2열**로 줄었다 — 창을 넓혔는데 열이 사라진다(C-10).
 *      원인은 그 지점에서 `--rail` 이 72 → 196px 로 **124px** 늘어 본문이 더 줄기 때문이다.
 *
 * 🔒 **문서 레벨 가로 스크롤은 이 결함을 못 본다.** `.pos-content` 가 `overflow-x: hidden`
 *    이라 `document.scrollWidth` 는 뷰포트와 같다 — 밖으로 나간 것은 **잘려서 사라진다**.
 *    그래서 요소의 `right`/`left` 를 뷰포트와 직접 대조한다.
 */
import { expect, test } from '../fixtures/seed-state';

/** 셸을 이루는 요소 — 이것들이 뷰포트를 벗어나면 이동 경로 자체가 도달 불가가 된다. */
const SHELL_PARTS = [
  '.pos-rail', '.pos-brand', '.pos-nav', '.pos-nav a',
  '.pos-storepick', '.pos-storepick-current',
  '.pos-head', '.pos-avatar',
] as const;

type Box = { sel: string; left: number; right: number; w: number };

async function shellBoxes(page: import('@playwright/test').Page) {
  return page.evaluate((selectors: string[]) => {
    const vw = document.documentElement.clientWidth;
    const out: { sel: string; left: number; right: number; w: number }[] = [];
    for (const sel of selectors) {
      for (const node of document.querySelectorAll(sel)) {
        const st = getComputedStyle(node);
        if (st.display === 'none' || st.visibility === 'hidden') continue;
        const r = node.getBoundingClientRect();
        if (r.width === 0 || r.height === 0) continue;
        out.push({ sel, left: Math.round(r.left), right: Math.round(r.right), w: Math.round(r.width) });
      }
    }
    return { vw, boxes: out };
  }, [...SHELL_PARTS]);
}

for (const width of [320, 375, 768, 1024, 1199]) {
  test(`${width}px 에서 셸이 화면 밖으로 나가지 않는다`, async ({ page }) => {
    await page.setViewportSize({ width, height: 812 });
    await page.goto('/today');

    const { vw, boxes } = await shellBoxes(page);
    // 🔒 양성 대조 — 셸 요소를 하나도 못 찾았으면 아래 단언은 공허하다.
    expect(boxes.length, `${width}px 에서 셸 요소를 못 찾았다`).toBeGreaterThan(4);

    const outside = (boxes as Box[]).filter((b) => b.left < -1 || b.right > vw + 1);
    expect(
      outside.map((b) => `${b.sel} x=${b.left}..${b.right} (뷰포트 ${vw})`),
      `${width}px 에서 셸 요소가 화면 밖으로 나간다`,
    ).toEqual([]);
  });
}

/**
 * 🔒 **가로 크롬 예산** — 이동 경로·여백이 좌우로 먹는 폭.
 *
 * ⚠️ 처음에는 `.pos-content` 의 `clientWidth` 를 뷰포트와 비교했는데, 그 값은 **패딩을
 *    포함**한다. 즉 "본문이 화면의 88% 를 쓴다" 가 통과해도 내용이 실제로 놓이는 폭은
 *    그보다 좁을 수 있다 — 폼·카드가 터지는지를 정하는 것은 후자다. 그래서 **content box**
 *    (`clientWidth - paddingLeft - paddingRight`)로 잰다.
 *
 * 실측(2026-08-26): 320px 에서 고치기 전 **112px**(레일 72 + 좌우 여백 40) → 고친 뒤 **40px**.
 *    본문 가용 폭은 208px → **280px**.
 */
const MAX_HORIZONTAL_CHROME = 40;

for (const width of [320, 375, 768]) {
  test(`${width}px 에서 가로 크롬이 ${MAX_HORIZONTAL_CHROME}px 를 넘지 않는다`, async ({ page }) => {
    await page.setViewportSize({ width, height: 812 });
    await page.goto('/today');

    const got = await page.evaluate(() => {
      const el = document.querySelector('.pos-content') as HTMLElement | null;
      if (!el) return null;
      const st = getComputedStyle(el);
      return {
        inner: el.clientWidth - parseFloat(st.paddingLeft) - parseFloat(st.paddingRight),
        vw: document.documentElement.clientWidth,
      };
    });
    expect(got, '.pos-content 를 못 찾았다').not.toBeNull();

    const chrome = got!.vw - got!.inner;
    /*
      ⚠️ 이 상한을 올리지 마라 — 올리는 것은 "고정 크롬이 내용 자리를 더 먹어도 된다" 와
         같은 말이고, 그것이 등록 폼(194px 잘림)·알림 카드(34px 잘림)·지표 타일(50px 붕괴)의
         **공통 원인**이었다(리뷰 C-12).
    */
    expect(chrome, `${width}px 에서 가로 크롬 ${chrome}px (본문 가용 ${got!.inner}px)`)
      .toBeLessThanOrEqual(MAX_HORIZONTAL_CHROME);
  });
}

for (const width of [320, 390, 768]) {
  test(`${width}px 에서 본문 스크롤 영역이 하단 메뉴 위에서 끝난다 (webapp-upgrade F10)`, async ({ page }) => {
    /* 🔴 탭바가 본문 위에 떠 있으면 첫 화면 끝 문장이 탭바 뒤로 들어간다 — 등록 진행 768px 에서
       결제 안내 문장이 탭바 글자와 겹쳤다(webapp-upgrade R1, 2026-10-31).
       🔒 문서 높이가 아니라 두 상자의 경계를 직접 대조한다. */
    await page.setViewportSize({ width, height: 812 });
    await page.goto('/today');
    const got = await page.evaluate(() => {
      const main = document.querySelector('#pos-content')?.getBoundingClientRect();
      const rail = document.querySelector('.pos-rail')?.getBoundingClientRect();
      return main && rail ? { mainBottom: main.bottom, railTop: rail.top, railHeight: rail.height, vh: innerHeight } : null;
    });
    expect(got, '본문 영역이나 하단 메뉴를 못 찾았다').not.toBeNull();
    // 양성 대조 — 하단 메뉴가 실제로 화면 아래에 있어야 이 비교가 뜻을 갖는다.
    expect(got!.railHeight).toBeGreaterThan(0);
    expect(Math.round(got!.railTop + got!.railHeight)).toBeLessThanOrEqual(got!.vh + 1);
    expect(got!.mainBottom, `본문 아래 끝 ${got!.mainBottom}, 메뉴 위 끝 ${got!.railTop}`)
      .toBeLessThanOrEqual(got!.railTop + 1);
  });
}

test('320px 에서 본문 가용 폭이 280px 이상이다', async ({ page }) => {
  /* 🔒 비율이 아니라 **절대 폭**으로도 못박는다. 비율만 두면 뷰포트가 좁아질 때 같은
     비율로 함께 좁아져 "통과" 하는데, 폼 한 줄이 들어가는지는 절대 폭이 정한다. */
  await page.setViewportSize({ width: 320, height: 812 });
  await page.goto('/today');
  const inner = await page.evaluate(() => {
    const el = document.querySelector('.pos-content') as HTMLElement;
    const st = getComputedStyle(el);
    return el.clientWidth - parseFloat(st.paddingLeft) - parseFloat(st.paddingRight);
  });
  expect(inner, `320px 에서 본문 가용 폭 ${inner}px — 고치기 전 208px`).toBeGreaterThanOrEqual(280);
});

test('창을 넓히면 카드 열이 줄지 않는다 — 프리셋 경계에서 역전 금지', async ({ page }) => {
  /*
    🔴 실측(2026-08-26): `/store` 허브 카드가 1199px 에서 **3열(354px)**, 1200px 에서
       **2열(476px)**, 1260px 에서 다시 3열이었다. 같은 내용이 1px 넓어졌다고 한 열
       사라졌다가 60px 뒤에 돌아온다.
    🔒 단조성으로 고정한다 — *"넓히면 최소한 줄지는 않는다"*. 정확한 열 수를 못박으면
       카드 최소 폭을 손볼 때마다 이 검사가 낡는다.
  */
  /*
    🔒 **`/settings` 로 잰다.** `/store` 의 허브 카드는 선택 매장과 entitlements 가 있어야
       그려져서 fixture 모드에서는 목록이 비고, 그때 이 검사는 "열 0개" 로 **공허하게
       통과**한다(실측: 양성 대조가 그것을 잡아 빨개졌다). `/settings` 의 카드는 정적
       레지스트리(`SETTINGS_ENTRIES`)라 자료 없이도 항상 그려진다 — 같은 `.hub-grid`
       규칙을 쓰므로 재는 대상은 동일하다.
  */
  const widths = [1024, 1100, 1199, 1200, 1260, 1280, 1440, 1599, 1600, 1920];
  const columns: { width: number; cols: number }[] = [];
  for (const width of widths) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto('/settings');
    const cols = await page.evaluate(() => {
      const grid = document.querySelector('.hub-grid');
      if (!grid) return 0;
      const xs = new Set([...grid.children].map((c) => Math.round(c.getBoundingClientRect().x)));
      return xs.size;
    });
    columns.push({ width, cols });
  }
  // 🔒 양성 대조 — 카드를 못 찾으면 전부 0 이고 단조성은 공허하게 통과한다.
  expect(Math.min(...columns.map((c) => c.cols)), '허브 카드를 못 찾았다').toBeGreaterThan(0);

  const drops = columns
    .map((cur, i) => (i > 0 && cur.cols < columns[i - 1].cols ? `${columns[i - 1].width}px ${columns[i - 1].cols}열 → ${cur.width}px ${cur.cols}열` : null))
    .filter(Boolean);
  expect(drops, `넓혔는데 열이 줄었다: ${JSON.stringify(columns)}`).toEqual([]);
});
