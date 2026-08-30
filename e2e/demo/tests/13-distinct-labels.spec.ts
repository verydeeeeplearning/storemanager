import { expect, test } from '@playwright/test';

import { ROUTE_CONTENT_MARKER, ROUTES, selectDemoStore } from '../harness';

/**
 * **한 화면 안에서 조작 요소의 이름이 겹치지 않는다** (PLAN_59 Phase 8 · 리뷰 A-21).
 *
 * ## 🔴 무엇이 있었나 (실측 2026-08-26)
 *
 * | 화면 | 이름 | 개수 | 목적지 |
 * |---|---|---|---|
 * | `/settings/policy` | `자세히` | 10 | 서로 다른 기능 10개 |
 * | `/store/margin` | `펼치기` | 7 | 서로 다른 메뉴 7개 |
 * | `/today` · `/notifications` | `자세히 보기` | 4 | 서로 다른 케이스 4건 |
 * | `/store/grants` | `공고 원문 보기` | 3 | 서로 다른 외부 URL 3개 |
 * | `/notifications/approvals` | `제안 채택 (실행 없음)` | 2 | 서로 다른 승인 2건 |
 *
 * ⚠️ **표 안에서는 이것이 옳다.** 행의 맥락이 주어를 말해 주므로 WCAG 2.4.4 는 통과하고,
 *    짧은 라벨이 열 폭에도 맞다. 문제는 **요소 목록만 훑는 사용법**(스크린리더의 링크·버튼
 *    목록, 키보드 탐색)이다 — 거기서는 열 개가 같은 한 줄로 보인다. 그래서 P2 다.
 *
 * 🔒 그래서 이 센서는 **보이는 글자**가 아니라 **접근 이름**을 센다. 고친 방식이 정확히
 *    그것이다: 보이는 글자는 그대로 두고 `aria-label` 에 행의 주어를 붙였다.
 */

/** 셸은 화면마다 같은 이름을 되풀이한다(네비·헤더) — 본문만 센다. */
const BODY_ONLY = 'body :is(nav, header) *';

async function duplicateNames(page: import('@playwright/test').Page): Promise<string[]> {
  return page.evaluate((chromeSelector) => {
    const chrome = new Set(Array.from(document.querySelectorAll(chromeSelector)));
    const counts = new Map<string, number>();
    for (const el of Array.from(document.querySelectorAll('a[href], button'))) {
      if (chrome.has(el)) continue;
      const rect = el.getBoundingClientRect();
      if (rect.width === 0 && rect.height === 0) continue;
      const name = (el.getAttribute('aria-label') ?? el.textContent ?? '')
        .replace(/\s+/g, ' ')
        .trim();
      if (!name) continue;
      counts.set(name, (counts.get(name) ?? 0) + 1);
    }
    return Array.from(counts.entries())
      .filter(([, n]) => n > 1)
      .map(([name, n]) => `${name} ×${n}`);
  }, BODY_ONLY);
}

for (const [name, route] of Object.entries(ROUTES)) {
  test(`${name} 화면에서 조작 요소 이름이 겹치지 않는다`, async ({ page }) => {
    await page.goto(route);
    await selectDemoStore(page);
    await page.goto(route);

    // 🔒 부재를 묻기 **전에** 본문이 실재함을 세운다 — 빈 화면에는 중복도 없다.
    await expect(
      page
        .getByText(ROUTE_CONTENT_MARKER[name as keyof typeof ROUTES])
        .filter({ visible: true })
        .first(),
      `${route} 가 그려지지 않았다 — 렌더 실패를 "중복 없음" 으로 세지 마라`,
    ).toBeVisible();

    expect(await duplicateNames(page), `${route} 에 같은 이름의 조작 요소가 여럿이다`).toEqual([]);
  });
}

test('🔒 검사기가 실제로 중복을 잡는다 (양성·음성 대조)', async ({ page }) => {
  await page.goto(ROUTES.today);
  await page.evaluate(() => {
    const host = document.createElement('div');
    host.id = 'a21-probe';
    host.innerHTML =
      '<button>같은 이름</button><button>같은 이름</button>' +
      '<button aria-label="다른 이름 A">공통</button>' +
      '<button aria-label="다른 이름 B">공통</button>';
    document.body.append(host);
  });

  const found = await duplicateNames(page);
  // 양성 — 이름이 같은 둘은 잡힌다.
  expect(found).toContain('같은 이름 ×2');
  /*
    음성 — **보이는 글자가 같아도 접근 이름이 다르면 잡지 않는다.** 이 줄이 없으면
    센서가 "보이는 글자"를 세는 것과 구별되지 않고, 그러면 우리가 실제로 한 수정
    (보이는 글자는 그대로, `aria-label` 만 늘림)이 통과하는 이유를 증명하지 못한다.
  */
  expect(found).not.toContain('공통 ×2');

  await page.evaluate(() => document.getElementById('a21-probe')?.remove());
});
