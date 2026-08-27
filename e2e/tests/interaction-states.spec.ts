import { expect, test } from '../fixtures/seed-state';

/**
 * **눌렀는가 · 왜 못 누르는가** — 누름 피드백과 비활성 (PLAN_59 Phase 5).
 *
 * ## 🔴 무엇이 있었나 (리뷰 실측 2026-08-26)
 *
 * | | 실측 |
 * |---|---|
 * | `:active` 규칙 | 적용 규칙 823건 중 **0건**. 조작 요소 **92개**를 눌러도 변한 속성 0 (E-01) |
 * | 비활성 커서 | `.button:disabled { cursor: **wait** }` — 처리 중이 아니라 **입력이 덜 된** 자리다 (B-07) |
 * | 비활성 버튼의 라벨 대비 | `/support` **1.34:1** · `/store/margin` 1.53 · `/onboarding` 2.22 (B-08) |
 * | 왜 못 누르는지 말해 주는 비활성 컨트롤 | **6개 중 2개** (B-09 · A-12 · A-13) |
 * | hover 전환이 걸린 규칙 | 13건 중 **3건** — 카드는 튀고 버튼은 흐른다 (E-06) |
 *
 * 🔒 **주력 플랫폼이 터치 패널이라고 토큰이 선언한다**(`--touch-min` · `--touch-cta`).
 *    hover 가 없는 그 패널에서 `:active` 도 없으면, 버튼을 눌러도 다음 화면이 그려질
 *    때까지 **화면이 한 픽셀도 변하지 않는다** — "안 눌렸나?" 하고 다시 누르게 된다.
 */

/** 누름 피드백을 잴 화면 — 조작 요소가 실제로 있는 자리를 고른다. */
/*
  ⚠️ **`/store` 는 뺐다 — 시드 한계이지 제품 결함이 아니다.** 그 화면은 `loadEntitlements`
     가 상류를 타야 카드가 생기는데 fixture 세계에는 상류가 없어 조작 요소가 **0개**다.
     양성 대조가 그것을 잡아 줬고(빼지 않았으면 "누름 피드백 없음" 으로 오독했을 것이다),
     같은 자리는 실 데이터를 쓰는 데모 스위트가 이미 연다.
*/
const PRESS_SURFACES = ['/today', '/onboarding', '/settings', '/notifications/approvals'] as const;

/** 이 속성 중 **하나라도** 변하면 누름이 보인 것이다. */
const PRESS_PROPS = [
  'backgroundColor', 'color', 'borderColor', 'transform', 'opacity', 'boxShadow', 'filter',
] as const;

test.describe('누르면 화면이 반응한다', () => {
  for (const route of PRESS_SURFACES) {
    test(route, async ({ page, seedTo }) => {
      await seedTo('onboarding:active');
      await page.goto(route);
      await page.waitForLoadState('networkidle');

      /* 🔴 처음엔 `.button` 만 봤는데 `/store`·`/settings` 는 조작이 **카드 링크**라 대상이
         0이 됐다 — 양성 대조가 그것을 잡았다. 누름 피드백은 요소 종류의 문제가 아니다. */
      const targets = page.locator(
        '.pos-content button:not([disabled]), .pos-content a[href]',
      );
      const count = Math.min(await targets.count(), 6);
      // 🔒 양성 대조 — 누를 것이 없으면 아래 단언이 통째로 공허하다.
      expect(count, `${route}: 누를 조작 요소를 못 찾았다`).toBeGreaterThan(0);

      const dead: string[] = [];
      for (let i = 0; i < count; i += 1) {
        const node = targets.nth(i);
        if (!(await node.isVisible())) continue;
        /* 🔴 **스크롤을 먼저 한다** (실측 2026-08-27, PLAN_60 P0 Exit4).
              `isVisible()` 은 CSS 만 보고 **뷰포트를 안 본다** — 화면 아래 요소도 true 다.
              그러면 `boundingBox()` 의 y 가 뷰포트 높이보다 커서 `mouse.move` 가 창 밖에
              떨어지고, 요소는 `:active` 가 되지 않는다. 그 결과가 *"눌러도 안 변한다"* 로
              보고되는데 **실제로는 눌린 적이 없다.**

              🔒 `/onboarding` 의 "구독 해지" 가 정확히 그렇게 오탐으로 잡혔다(뷰포트 720,
                 버튼 y≈710). 그리고 그 반대편이 더 중요하다 — **스크롤하지 않는 동안
                 화면 아래 조작 요소는 "통과" 가 아니라 "검사된 적 없음" 이었다**
                 (`[[red-gate-hides-defects]]`).

           ⚠️ 스크롤 뒤에 `boundingBox()` 를 **다시 읽어야** 한다. 스크롤 전 좌표는
              뷰포트 기준이라 그대로 쓰면 엉뚱한 지점을 누른다. */
        await node.scrollIntoViewIfNeeded();
        const box = await node.boundingBox();
        if (!box) continue;
        const read = () =>
          node.evaluate((el, props) => {
            const style = getComputedStyle(el);
            return props.map((p) => style[p as keyof CSSStyleDeclaration] as string).join('|');
          }, PRESS_PROPS as unknown as string[]);

        await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
        const hovered = await read();
        await page.mouse.down();
        const pressed = await read();
        /* 🔴 **`down` 다음에 그 자리에서 `up` 하면 그것은 클릭이다.** 처음 판본이 그랬고,
           링크를 누르면 화면이 이동해 다음 반복이 **다른 화면**을 쟀다(그리고 그 오염이
           초록으로 보였다). 떼기 전에 멀리 옮겨 활성화를 취소한다. */
        await page.mouse.move(0, 0);
        await page.mouse.up();
        /* 🔒 **hover 와 비교한다.** rest 와 비교하면 hover 규칙이 만든 변화를 누름으로
           오독한다 — 리뷰가 스크린샷을 읽으며 경고한 바로 그 함정이다(레일의 옅은 배경은
           클릭 인지가 아니라 마우스가 얹혀 있어서 생긴 `:hover` 였다). */
        if (pressed === hovered) {
          dead.push((await node.innerText()).trim().slice(0, 20) || '(이름 없음)');
        }
      }
      expect(
        dead,
        `${route}: 눌러도 아무것도 변하지 않는 조작 요소 — 터치 패널에는 hover 가 없어서 `
          + '누른 표시가 이것뿐이다',
      ).toEqual([]);
    });
  }
});

test('비활성은 "처리 중"이 아니다', async ({ page, seedTo }) => {
  /*
    🔴 `.button:disabled { cursor: wait }` — 앱의 모든 버튼이 비활성일 때 커서가
       **"처리 중"** 이 된다. 그런데 잰 자리는 처리 중이 아니라 **입력이 덜 된** 상태였다
       (`/support` 문의 보내기 · `/settings/policy` 다시 적용). 페이지를 막 열었을 뿐인데
       커서는 "기다리세요" 라고 말한다.
    🔒 `wait` 는 **정말 보내는 중**일 때만 쓴다 — 그 구별은 `[data-busy]` 가 진다.
  */
  await seedTo('onboarding:active');
  const bad: string[] = [];
  for (const route of ['/support', '/settings/policy', '/onboarding', '/store/margin']) {
    await page.goto(route);
    await page.waitForLoadState('networkidle');
    const found = await page.evaluate(() =>
      Array.from(document.querySelectorAll('button:disabled, [aria-disabled="true"]'))
        .filter((el) => getComputedStyle(el).cursor === 'wait' && !el.hasAttribute('data-busy'))
        .map((el) => `${location.pathname} "${(el.textContent ?? '').trim().slice(0, 20)}"`),
    );
    bad.push(...found);
  }
  expect(
    bad,
    '보내는 중이 아닌데 커서가 wait 다 — 입력이 덜 된 것과 처리 중인 것은 다른 사실이다',
  ).toEqual([]);
});

test('못 누르는 컨트롤은 왜인지 말한다', async ({ page, seedTo }) => {
  /*
    🔴 잰 비활성 컨트롤 6개 중 **사유를 말해 주는 것은 2개**뿐이었다(B-09). 나머지는
       주변 텍스트에도 없고 `title`·`aria-describedby` 도 전부 `null` 이라, 사용자는
       무엇을 채워야 살아나는지 **눌러 보며** 추측해야 하는데 비활성이라 눌러도 반응이 없다.
    🔒 WCAG 2.2 AA 3.3.2 Labels or Instructions.
  */
  await seedTo('onboarding:active');
  const mute: string[] = [];
  for (const route of ['/support', '/settings/policy', '/onboarding', '/store/margin']) {
    await page.goto(route);
    await page.waitForLoadState('networkidle');
    const found = await page.evaluate(() =>
      Array.from(document.querySelectorAll('button:disabled'))
        .filter((el) => {
          const described = el.getAttribute('aria-describedby');
          const hasText = described
            ? Boolean(document.getElementById(described)?.textContent?.trim())
            : false;
          return !hasText && !el.getAttribute('title');
        })
        .map((el) => `${location.pathname} "${(el.textContent ?? '').trim().slice(0, 24)}"`),
    );
    mute.push(...found);
  }
  expect(
    mute,
    '비활성인데 왜 못 누르는지 화면이 말하지 않는다 — `aria-describedby` 로 사유를 잇는다',
  ).toEqual([]);
});

test('hover 로 색이 바뀌는 것은 모두 같은 속도로 바뀐다', async ({ page, seedTo }) => {
  /*
    🔴 `:hover` 규칙 13건 중 전환이 걸린 것은 **3건**뿐이라 카드는 튀고 버튼은 흐른다(E-06).
    🔒 규칙 **선언**을 센다 — 렌더된 요소만 세면 그 화면에 없는 규칙이 조용히 빠진다.
  */
  await seedTo('onboarding:active');
  /* 🔒 여러 화면에서 잰다 — 규칙의 **기본 상태 요소**가 그 화면에 없으면 건너뛰므로,
     한 화면만 열면 나머지 규칙이 조용히 빠진다. */
  const missing: string[] = [];
  for (const route of ['/today', '/store', '/settings', '/notifications/approvals']) {
    await page.goto(route);
    await page.waitForLoadState('networkidle');
    missing.push(...(await page.evaluate(() => {
    const out: string[] = [];
    for (const sheet of Array.from(document.styleSheets)) {
      let rules: CSSRuleList;
      try {
        rules = sheet.cssRules;
      } catch {
        continue;
      }
      for (const rule of Array.from(rules)) {
        if (!(rule instanceof CSSStyleRule) || !rule.selectorText.includes(':hover')) continue;
        const changesPaint = ['background', 'background-color', 'color', 'border-color']
          .some((prop) => rule.style.getPropertyValue(prop));
        if (!changesPaint) continue;
        /* 전환은 보통 기본 상태 규칙에 선언되므로, hover 규칙 자체에 없어도 된다.
           대신 그 선택자의 **기본 상태**에 transition 이 있는지 본다. */
        const base = rule.selectorText.replace(/:hover(:not\([^)]*\))?/g, '').trim();
        const el = base ? document.querySelector(base) : null;
        if (!el) continue;
        if (getComputedStyle(el).transitionDuration.split(',').every((d) => parseFloat(d) === 0)) {
          out.push(rule.selectorText);
        }
      }
    }
      return out;
    })));
  }
  expect(
    [...new Set(missing)].sort(),
    'hover 로 색이 바뀌는데 전환이 없다 — 같은 종류의 조작에 값이 둘이면 두 가지 물건으로 읽힌다',
  ).toEqual([]);
});
