import { expect, test } from '@playwright/test';

import { describeOffscreen, offscreenContent } from '../../fixtures/offscreen';
import { ROUTE_CONTENT_MARKER, ROUTES, selectDemoStore } from '../harness';

/**
 * **좁은 폭에서 잘려 도달할 수 없는 내용** (PLAN_59 Phase 3).
 *
 * ## 🔴 무엇이 있었나 (실측 2026-08-26)
 *
 * | 화면 | 320px 에서 |
 * |---|---|
 * | `/onboarding` | 그릇 280px 안에 트랙 **494px** — 상호·주소 입력칸이 177px 밖 |
 * | `/login` | 그릇 320px 안에 트랙 **432px** — `매직링크 받기` 가 잘림 |
 * | `/ops/schedule` | 그릇 280px 안에 트랙 **534px** — 지표 3개 중 둘이 화면 밖 |
 *
 * 셋 다 원인이 같다: 그리드에 `grid-template-columns` 를 안 적으면 암시적 컬럼이 `auto` 로
 * 잡히고 **`auto` 의 최솟값은 min-content** 다. 안쪽이 못 줄면 트랙이 그만큼 커진다.
 *
 * 🔒 **`.pos-content` 가 `overflow-x: hidden` 이라 넘친 것은 잘려서 사라진다.** 스크롤바가
 *    없으니 사용자에게 신호가 없고, `document.scrollWidth` 도 뷰포트와 같아 문서 레벨
 *    가로 스크롤 검사가 아무 말도 하지 않는다. 그래서 요소의 좌표를 뷰포트와 직접 댄다.
 *
 * ## ⚠️ 왜 fixture 스위트가 아니라 여기인가
 *
 * 트랙 크기는 **내용이 정한다.** 매장을 안 고르면 근무표가 비어 있어 트랙이 작고, 그때의
 * "이상 없음" 은 화면이 아니라 **빈 것**에 대한 진술이다 — 실제로 그렇게 한 번 놓쳤다
 * (`/ops/schedule` 이 첫 조사에서 `out=0` 이었다). 그래서 매 화면에서 매장을 먼저 고정하고
 * 렌더 증거를 세운 뒤에 잰다.
 */

/** WCAG 2.2 AA 1.4.10 Reflow 의 기준 폭과, 그 위의 흔한 두 단. */
const WIDTHS = [320, 375, 768] as const;

/**
 * 🔒 렌더 증거가 없는 화면은 **건너뛰지 않고 실패**시킨다. 못 그린 화면의 "잘림 없음" 은
 *    빈 것에 대한 진술이고, 그것을 초록으로 세면 이 스위트가 조용히 무력해진다.
 */
const NEEDS_STORE_DATA = new Set(['schedule', 'checklist', 'margin', 'inventory', 'grants']);

test.describe('좁은 폭 — 잘려서 못 보는 것이 없다', () => {
  for (const width of WIDTHS) {
    for (const [name, route] of Object.entries(ROUTES)) {
      test(`${width}px ${route}`, async ({ page }) => {
        test.setTimeout(120_000);
        if (NEEDS_STORE_DATA.has(name)) {
          await page.goto(ROUTES.today);
          await selectDemoStore(page);
        }
        await page.setViewportSize({ width, height: 812 });
        await page.goto(route);

        const marker = ROUTE_CONTENT_MARKER[name as keyof typeof ROUTES];
        await expect(
          page.getByText(marker).filter({ visible: true }).first(),
          `${route} 가 그려지지 않았다 — 렌더 실패를 "잘림 없음" 으로 세지 마라`,
        ).toBeVisible({ timeout: 30_000 });

        const { checked, unreachable } = await offscreenContent(page);
        // 🔒 양성 대조 — 잰 요소가 거의 없으면 아래 단언은 공허하다.
        expect(checked, `${route} 에서 검사할 요소를 못 찾았다`).toBeGreaterThan(15);

        /* 감싸개까지 세면 목록이 원인 대신 사슬을 보여 준다. 사람이 직접 쓰는 것 —
           조작 요소이거나 자기 글자를 가진 요소 — 만 단언한다. */
        const matters = unreachable.filter((box) => box.matters);
        expect(
          matters.map(describeOffscreen),
          `${width}px ${route}: 밀 수도 누를 수도 없는 자리에 내용이 ${matters.length}개 있다`,
        ).toEqual([]);
      });
    }
  }
});

test('🔒 그리드 트랙이 제 그릇보다 크지 않다 — 잘림의 공통 원인', async ({ page }) => {
  /*
    🔴 위 세 화면의 원인이 전부 이것이었다. 좌표만 재면 **증상**을 잡고, 여기서는 **원인**을
       잡는다 — 트랙이 그릇을 넘는 순간 그 안의 무엇이든 잘릴 후보가 된다.
    🔒 새 화면이 같은 실수를 하면 그 화면이 목록에 없어도 여기서 걸린다.
  */
  test.setTimeout(900_000);
  await page.goto(ROUTES.today);
  await selectDemoStore(page);
  await page.setViewportSize({ width: 320, height: 812 });

  const offenders = new Map<string, string>();
  for (const route of Object.values(ROUTES)) {
    await page.goto(route);
    await page.waitForTimeout(1500);
    const rows = await page.evaluate(() => {
      const out: { sel: string; client: number; tracks: number; cols: string }[] = [];
      for (const node of Array.from(document.querySelectorAll('body *'))) {
        const style = getComputedStyle(node);
        if (style.display !== 'grid' && style.display !== 'inline-grid') continue;
        const cols = style.gridTemplateColumns;
        if (!cols || cols === 'none') continue;
        const parts = cols.split(' ').map((v) => parseFloat(v)).filter((v) => !Number.isNaN(v));
        if (!parts.length) continue;
        const gap = parseFloat(style.columnGap) || 0;
        const tracks = parts.reduce((a, b) => a + b, 0) + gap * (parts.length - 1);
        const client = (node as HTMLElement).clientWidth;
        /* ⚠️ 스크롤 가능한 그릇은 제외한다 — 거기서는 트랙이 커도 **밀어서** 볼 수 있다.
           표(`.tbl-wrap`)가 그렇고, 그것은 다른 결함(행동 열이 멀다)이라 처방도 다르다. */
        if (style.overflowX === 'auto' || style.overflowX === 'scroll') continue;
        if (tracks <= client + 1) continue;
        const cls = typeof node.className === 'string' && node.className
          ? '.' + node.className.trim().split(' ').filter(Boolean).slice(0, 2).join('.')
          : '';
        out.push({ sel: node.tagName.toLowerCase() + cls, client: Math.round(client), tracks: Math.round(tracks), cols });
      }
      return out;
    });
    for (const row of rows) {
      if (!offenders.has(row.sel)) {
        offenders.set(row.sel, `${route} ${row.sel} 그릇 ${row.client}px < 트랙 ${row.tracks}px (cols=${row.cols})`);
      }
    }
  }

  expect(
    [...offenders.values()].sort(),
    '그리드 트랙이 그릇을 넘는다 — `grid-template-columns: minmax(0, 1fr)` 로 최솟값을 풀어라',
  ).toEqual([]);
});
