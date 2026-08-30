import { expect, test } from '@playwright/test';

import { unreachableActions } from '../../fixtures/table-geometry';
import {
  belowTouchMin,
  describeTarget,
  touchTargets,
  TOUCH_MIN_PX,
  WCAG_MIN_PX,
  type TouchTarget,
} from '../../fixtures/touch-targets';
import { ROUTE_CONTENT_MARKER, ROUTES, selectDemoStore } from '../harness';

/**
 * **손이 닿는가** — 표의 행동과 조작 요소의 크기 (PLAN_59 Phase 4).
 *
 * ## 🔴 무엇이 있었나 (실측 2026-08-26)
 *
 * | | 실측 | 원인 |
 * |---|---|---|
 * | `/today` 결정 표 `자세히 보기` 4개 | 보이는 끝 336 vs 링크 959 | `act` 열에 `sticky` 누락 |
 * | `/settings/policy` `자세히` 10개 | 355 vs 920 | 같음 |
 * | 아이콘 전용 레일 내비 6개 × 14화면 | **26×48** | `align-items: center` 가 폭을 내용으로 줄임 |
 * | `<a class="button">` | **40px** | `.button` 이 `display` 를 안 정해 `min-height` 무시 |
 * | `.button` 전반 | 46px | 기본이 `--touch-min`(48) 아래 |
 * | 되돌아가기 `← 매장` | 34.7×**14** | 하한 없음 |
 * | `/onboarding` 매장 링크 12개 | 104×**22.5** | `/store` 와 달리 오버레이 없음 |
 * | 표의 행 대표 링크 | 176×**15** | 같은 표의 `.tbl-act .button` 만 48 을 받고 있었다 |
 *
 * ## 🔒 왜 데모 스위트인가
 *
 * `unreachableActions` 는 표가 **행을 실제로 그려야** 셀 것이 생긴다. fixture 세계에서는
 * 표가 비어 `checked = 0` 이 되고, 그때의 "도달 불가 없음" 은 빈 표에 대한 진술이다.
 */

/**
 * 프리셋 경계를 걸치도록 고른다 — 레일이 탭바/아이콘/라벨로 바뀌는 세 구간을 다 지난다.
 *
 * 🔴 **320 이 빠져 있었다.** C-04 는 `320 · 360 · 375 · 520 · 768 · 920 · 1024 · 1200px`
 *    여덟 폭을 지목하고 C-07 은 **320px 에서만** 나타난다(*"360px 이상에서는 해소된다"*).
 *    375 부터 재면 C-04 는 우연히 잡히지만 C-07 은 구조적으로 통과한다 —
 *    지적이 이름을 댄 폭을 안 재면서 그 지적을 닫는 셈이었다.
 * 🔒 WCAG 2.2 AA **1.4.10 Reflow** 의 기준 폭이기도 하다.
 */
const WIDTHS = [320, 375, 768, 1024, 1200, 1440] as const;

/**
 * 🔒 **등재된 면제 — 라벨 없이 홀로 선 체크박스.**
 *
 * 체크박스는 `width`/`height` 가 곧 히트 영역이라 48px 로 키우면 화면에서 기괴해진다.
 * 그래서 이 레포는 **라벨을 목표로** 삼는다(`.field label:has(input[type=checkbox])` 가
 * 48px 을 받는다). 표의 선택 열처럼 라벨이 없는 자리는 그 처방이 닿지 않는다.
 *
 * ⚠️ 면제는 **24px(WCAG 2.2 AA 2.5.8)을 넘길 때만** 유효하다. 그 아래로 내려가면 이 함수가
 *    더는 면제하지 않으므로 검사가 발화한다 — 면제를 뚫고 나빠지는 것은 막힌다.
 */
function isRegisteredExemption(target: TouchTarget): boolean {
  return (
    target.selector.startsWith('input')
    && target.hitW >= WCAG_MIN_PX
    && target.hitH >= WCAG_MIN_PX
    // 🔴 **위쪽 경계가 없어서 면제가 제 문구 밖까지 덮었다** (실측 2026-08-26).
    //    텍스트 칸용 `width: 100%` 가 체크박스에 걸려 **232×24** 로 렌더된 적이 있는데,
    //    "24 이상이면 면제" 라 이 검사가 조용히 통과시켰다 — 잡은 것은 잘림 센서였다.
    //    면제의 근거는 *"48px 로 키우면 기괴해진다"* 이므로 **48 을 넘는 순간 그 근거가
    //    사라진다.** 넘었으면 그것은 체크박스 모양이 아니고, 면제할 이유도 없다.
    && target.hitW <= TOUCH_MIN_PX
    && target.hitH <= TOUCH_MIN_PX
  );
}

async function open(page: import('@playwright/test').Page, name: string, route: string) {
  await page.goto(route);
  const marker = ROUTE_CONTENT_MARKER[name as keyof typeof ROUTES];
  await expect(
    page.getByText(marker).filter({ visible: true }).first(),
    `${route} 가 그려지지 않았다 — 렌더 실패를 "이상 없음" 으로 세지 마라`,
  ).toBeVisible({ timeout: 30_000 });
}

test.describe('표의 행동에 가로 스크롤 없이 닿는다', () => {
  for (const width of WIDTHS) {
    test(`${width}px`, async ({ page }) => {
      test.setTimeout(300_000);
      await page.goto(ROUTES.today);
      await selectDemoStore(page);
      await page.setViewportSize({ width, height: 900 });

      const found: string[] = [];
      let checked = 0;
      for (const [name, route] of Object.entries(ROUTES)) {
        await open(page, name, route);
        const { checked: n, unreachable } = await unreachableActions(page);
        checked += n;
        for (const a of unreachable) {
          found.push(`${route} ${a.table}/${a.column} "${a.control}" 보이는끝 ${a.visibleRight} < ${a.controlRight}`);
        }
      }
      // 🔒 양성 대조 — 표 안 컨트롤을 하나도 못 찾았으면 "도달 불가 0건" 은 공허하다.
      expect(checked, `${width}px: 표 안에서 검사할 컨트롤을 못 찾았다`).toBeGreaterThan(5);
      expect(
        found,
        `${width}px: 표의 행동이 가로 스크롤 너머에 있다 — 숫자 열은 밀려도 되지만 누르는 것은 안 된다`,
      ).toEqual([]);
    });
  }
});

test.describe(`조작 요소가 ${TOUCH_MIN_PX}px 하한을 지킨다`, () => {
  for (const width of WIDTHS) {
    test(`${width}px`, async ({ page }) => {
      test.setTimeout(300_000);
      await page.goto(ROUTES.today);
      await selectDemoStore(page);
      await page.setViewportSize({ width, height: 900 });

      const violations: string[] = [];
      let checked = 0;
      let exempted = 0;
      for (const [name, route] of Object.entries(ROUTES)) {
        await open(page, name, route);
        const result = await touchTargets(page);
        checked += result.checked;
        for (const target of belowTouchMin(result.targets)) {
          if (isRegisteredExemption(target)) {
            exempted += 1;
            continue;
          }
          violations.push(`${route} ${describeTarget(target)}`);
        }
      }
      expect(checked, `${width}px: 조작 요소를 못 찾았다`).toBeGreaterThan(50);
      /* 🔒 **면제가 살아 있는지도 센다.** 0 이면 그 예외는 죽은 규칙이고, 죽은 예외는
         다음 사람에게 "여기는 원래 안 잰다" 는 거짓 신호를 준다. */
      expect(exempted, `${width}px: 등재된 면제가 한 번도 안 쓰였다 — 규칙이 죽었는지 확인하라`)
        .toBeGreaterThan(0);
      expect(
        violations,
        `${width}px: --touch-min(${TOUCH_MIN_PX}px) 미만인 조작 요소`,
      ).toEqual([]);
    });
  }
});

test('🔒 면제는 WCAG 24px 아래로는 내려가지 않는다', async ({ page }) => {
  /*
    면제 대상(라벨 없는 체크박스)이 24px 밑으로 작아지면 그때는 WCAG 2.5.8 위반이고
    더는 면제되지 않는다. 그 경계가 실제로 동작하는지 **직접** 확인한다 — 규칙을 글로만
    적어 두면 다음 사람이 18px 로 줄여도 아무 일이 안 일어난다.
  */
  await page.goto(ROUTES.approvals);
  await page.waitForTimeout(2000);
  const shrunk = await page.evaluate(() => {
    const box = document.querySelector('.tbl input[type="checkbox"]') as HTMLElement | null;
    if (!box) return null;
    box.style.width = '18px';
    box.style.height = '18px';
    box.style.minWidth = '18px';
    box.style.minHeight = '18px';
    return true;
  });
  expect(shrunk, '검토함에 체크박스가 없다 — 이 대조가 공허하다').toBe(true);

  const { targets } = await touchTargets(page);
  const shrunkTarget = targets.find((t) => t.selector.startsWith('input') && t.hitH < WCAG_MIN_PX);
  expect(shrunkTarget, '18px 로 줄인 체크박스를 계측기가 못 봤다').toBeTruthy();
  expect(
    isRegisteredExemption(shrunkTarget!),
    '24px 아래인데도 면제됐다 — 면제가 하한을 뚫고 있다',
  ).toBe(false);
});

test('🔒 면제는 체크박스 모양이 아닌 것까지 덮지 않는다', async ({ page }) => {
  /*
    🔴 이 대조가 없어서 실제 회귀를 놓쳤다(2026-08-26). 텍스트 칸용 `width: 100%` 가
       체크박스에 걸려 **232×24** 가 됐는데 *"24 이상이면 면제"* 라 이 검사가 통과했다.
    🔒 그래서 **위쪽 경계도** 대조한다 — 아래쪽만 재면 반대 방향으로 새어 나간다
       ([[mutation-instrument-lies]]: 고친 계측기는 음성 대조 없이 조용히 무력해진다).
  */
  await page.goto(ROUTES.approvals);
  await page.waitForTimeout(2000);
  const stretched = await page.evaluate(() => {
    const box = document.querySelector('.tbl input[type="checkbox"]') as HTMLElement | null;
    if (!box) return null;
    box.style.width = '232px';
    box.style.minWidth = '232px';
    return true;
  });
  expect(stretched, '검토함에 체크박스가 없다 — 이 대조가 공허하다').toBe(true);

  const { targets } = await touchTargets(page);
  const wide = targets.find((t) => t.selector.startsWith('input') && t.hitW > TOUCH_MIN_PX);
  expect(wide, '232px 로 늘린 체크박스를 계측기가 못 봤다').toBeTruthy();
  expect(
    isRegisteredExemption(wide!),
    `${TOUCH_MIN_PX}px 을 넘는데도 면제됐다 — 면제가 제 근거("키우면 기괴해진다") 밖을 덮는다`,
  ).toBe(false);
});
