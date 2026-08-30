import { expect, test } from '@playwright/test';

import { clippedContent } from '../../fixtures/clipping';
import {
  MIN_READABLE_CELL_PX,
  squashedCells,
  unreachableActions,
} from '../../fixtures/table-geometry';
import { ROUTE_CONTENT_MARKER, ROUTES, selectDemoStore } from '../harness';

/**
 * **전 구간 — 그려진 것이 실제로 읽히는가** (PLAN_55 Phase 6.2 · 실측 2026-08-25).
 *
 * ## 🔴 왜 하필 여기인가 — 이 결함은 픽스처로는 재현되지 않는다
 *
 * `/store/margin` 의 메뉴별 마진 표가 **머리만 그려지고 본문 7행이 통째로 사라져** 있었다.
 * `.tbl-wrap` 의 `overflow-x: auto` 가 **양축**을 스크롤 컨테이너로 만들고(한 축만
 * non-visible 이면 다른 축이 `auto` 로 계산된다), 스크롤 컨테이너는 grid 항목일 때
 * 자동 최소 크기가 0 이라 `.pos-content` 가 그 칸에 **`0px` 트랙**을 줬다.
 *
 * 🔒 **`e2e/tests/readable-surfaces.spec.ts` 는 이것을 잡을 수 없다.** 그쪽은 `E2E_MOCK`
 *    세계이고 마진 화면에는 **성공 픽스처가 없다**(`feature-view-e2e.ts` 의 갈래는
 *    `error:*` 넷뿐) — 행이 0이면 트랙도 접히지 않는다. 실제로 확인했다: 감싸기를
 *    되돌리는 뮤테이션을 걸어도 그쪽 4건이 **전부 통과**한다(`MUT=0`).
 *    ⇒ **자료가 있어야 드러나는 결함은 자료가 있는 스위트가 지킨다.**
 *
 * ⚠️ 이 스위트는 CI 에 없다. 손으로 `pnpm run e2e:demo` 를 불러야 돈다 —
 *    시연 전 점검의 일부다([[redesign-goes-stale-in-three-suites]]).
 *
 * ## 무엇을 재는가
 *
 * | 검사 | 결함의 모양 |
 * |---|---|
 * | `clippedContent` | 그릇보다 내용이 커서 잘림 · 그릇이 0으로 접힘 |
 * | `squashedCells` | 폭을 못 받은 열이 한 글자 폭으로 눌려 세로로 흐름 |
 *
 * 🔒 둘 다 **기존 센서가 전부 통과하는** 결함이다. 행은 DOM 에 있고, `toBeVisible()` 을
 *    통과하고, 대비도 정상이다. 부모가 그리지 않을 뿐이다.
 */

/**
 * 표가 **차는** 화면 — 시연 시드 기준(실측 2026-08-25: 각각 행 3·2·7개).
 *
 * 🔴 **이 목록이 없으면 센서가 조용히 무력해진다.** 처음엔 *"본문 셀이 0이면 건너뛴다"*
 *    로 썼는데, 승인 검토함이 **클라이언트에서 받아 그리는** 화면이라 이동 직후에 재면
 *    늘 0이었다 — 짓눌림 결함이 처음 발견된 바로 그 화면이 **10건의 skip 속에 섞여**
 *    있었다. 건너뛴 초록은 코드가 아니라 타이밍에 대한 진술이다.
 *
 * 🔒 **양방향으로 고정한다.** 여기 있는데 표가 없으면 실패하고(표가 사라졌다),
 *    여기 없는데 표가 생겨도 실패한다(검사 밖에서 표가 자란다). 목록과 실제의
 *    차집합이 곧 단언이다.
 */
const TABLE_ROUTES = new Set<keyof typeof ROUTES>([
  'today',
  'approvals',
  'margin',
  // PLAN_56 Phase 4 — 자동 처리 권한 매트릭스가 생겼다. 등재하지 않으면 검사되지 않는다.
  'policies',
  // PLAN_56 Phase 7 — 근무표 매트릭스·차단 사유·공석이 전부 표다.
  'schedule',
  // PLAN_56 Phase 8 — 캡처는 하면서 검사는 안 받던 화면 둘. 등재하니 곧바로 발화했다.
  'checklist',
  'inventory',
  /* PLAN_59 Phase 4 — `/store/grants` 를 `ROUTES` 에 넣자마자 위 §🔒 의 **반대 방향**
     단언이 발화했다(*"여기 없는데 표가 생겼다"*). 표 안에 누를 것이 6개 있으므로
     `READ_ONLY_TABLE_ROUTES` 에는 넣지 않는다 — 제목 링크 3 · 공고 원문 3. */
  'grants',
  /* 🔴 **등재 없이 표가 자랐다** (실측 2026-08-30 `e2e:demo`). 위 §🔒 의 반대 방향
     단언이 그것을 잡았다 — 목록이 아니라 **차집합**이 단언이라 가능했다. */
  'campaigns',
]);

/**
 * 표는 있는데 **표 안에서는 아무것도 누르지 않는** 화면.
 *
 * 🔒 근무표는 *읽는* 표다 — 배정을 고치는 것은 초안을 다시 만드는 일이라 표 밖의
 *    행동이고, 확정 요청도 표 아래 버튼이다. 그러니 여기서는 "닿는가" 를 잴 대상이
 *    없는 것이 **정상**이다.
 * ⚠️ 그렇다고 그냥 건너뛰면 나중에 이 표에 버튼이 생겨도 조용하다. 그래서 부재를
 *    **단언으로 등재**한다(`[[register-gaps-as-sensors]]`) — 생기는 순간 빨개진다.
 */
const READ_ONLY_TABLE_ROUTES = new Set<keyof typeof ROUTES>([
  'schedule',
  // 🔒 점검 현황·재고는 **읽는 표**다. 행동(재고 적기·발주 규칙·발주안 만들기)은 전부
  //    표 **밖**에 있다 — 표 안에 버튼이 생기면 위 단언이 그것을 알려 준다.
  'checklist',
  'inventory',
  /* 🔒 발송안도 같다 — 표는 후보 세그먼트를 **읽는** 것이고 행동(발송안 만들기·보내기)은
     표 밖의 폼이다. 등재하자마자 위 `TABLE_ROUTES` 의 반대 방향 단언이 *"표에 누를 것이
     없다 — 이 검사가 공허하다"* 로 발화해 이 자리를 지목했다(실측 2026-08-30). */
  'campaigns',
]);

for (const [key, route] of Object.entries(ROUTES)) {
  const name = key as keyof typeof ROUTES;

  /** 화면이 실제로 그려졌다는 증거 — 안 그려진 화면의 "이상 없음" 은 빈 것에 대한 진술이다. */
  async function render(page: import('@playwright/test').Page) {
    await page.goto(route);
    // 🔒 **매장을 먼저 고정한다** (PLAN_56 Phase 7). 근무표 시드는 시연 매장 한 곳에
    //    붙어 있어서, 기본 매장으로 열면 표가 없고 `TABLE_ROUTES` 단언이 표가
    //    사라진 것처럼 빨개진다 — 원인이 증상을 안 닮는다.
    await selectDemoStore(page);
    await page.goto(route);
    // `.filter({ visible: true })` 는 아이콘 스프라이트의 hidden `<title>` 을 피한다.
    await expect(
      page.getByText(ROUTE_CONTENT_MARKER[name]).filter({ visible: true }).first(),
      `${route} 가 그려지지 않았다 — 렌더 실패를 "이상 없음" 으로 세지 마라`,
    ).toBeVisible();
    // 표가 있는 화면은 **행이 생긴 뒤에** 잰다(위 주석 참조).
    if (TABLE_ROUTES.has(name)) {
      await expect(page.locator('table.tbl tbody tr').first()).toBeVisible();
    }
  }

  test(`${name} 화면의 내용이 잘리거나 접히지 않는다`, async ({ page }) => {
    await render(page);

    const { checked, clipped } = await clippedContent(page);
    // 🔒 양성 대조 — 잰 그릇이 없으면 아래 단언은 공허하다.
    expect(checked, `${route} 에서 잰 그릇이 없다 — 셀렉터가 아무것도 못 골랐다`).toBeGreaterThan(2);
    expect(
      clipped,
      clipped
        .map(
          (box) =>
            `[${box.kind}] ${box.selector} ${box.clientHeight}px 안에 ` +
            `${box.scrollHeight}px — ${box.lost}px 이 도달 불가`,
        )
        .join(' | '),
    ).toEqual([]);
  });

  test(`${name} 화면의 표가 짓눌리지 않는다`, async ({ page }) => {
    await render(page);
    const { checked, squashed } = await squashedCells(page);

    if (!TABLE_ROUTES.has(name)) {
      // 🔒 공백을 단언으로 등재한다. 여기에 표가 생기면 이 줄이 빨개지고, 고치는 방법은
      //    `TABLE_ROUTES` 에 한 줄 더하는 것이다 — 그러면 자동으로 검사 대상이 된다.
      expect(
        await page.locator('table.tbl').count(),
        `${route} 에 표가 생겼다 — TABLE_ROUTES 에 '${name}' 을 더해라`,
      ).toBe(0);
      return;
    }

    expect(checked, `${route} 의 표가 비었다 — 시드가 행을 못 만들었다`).toBeGreaterThan(3);
    expect(
      squashed,
      squashed
        .map(
          (cell) =>
            `[${cell.table}] ${cell.column} = ${cell.width}x${cell.height}px ` +
            `(< ${MIN_READABLE_CELL_PX}px) "${cell.text}"`,
        )
        .join(' | '),
    ).toEqual([]);
  });

  test(`${name} 화면의 표에서 **누르는 것**에 가로 스크롤 없이 닿는다`, async ({ page }) => {
    /*
      🔴 `/store/margin` 의 `펼치기` 버튼이 가로 스크롤 **너머**에 있었다 (실측 2026-08-25,
         캡처를 눈으로 보다 찾았다). 12열의 최소 폭이 1,376px 인데 본문이 그보다 좁아
         마지막 열이 통째로 밀려난 것이다. 하필 그것이 메뉴별 **원가 구성(파이)** 을 여는
         유일한 입구라, 화면은 멀쩡한데 그 화면의 요점에 손이 닿지 않았다.

      🔒 위 두 검사는 **옳게** 통과한다 — 잘린 것도 짓눌린 것도 아니고, 표가 자기 안에서
         가로로 스크롤하는 것은 이 레포의 설계다(`_설계브리프` §3.1). 그래서 셋째 질문이
         따로 필요하다: *"넘쳤는가"* 가 아니라 **"손이 닿는가"**.
      🥇 숫자 열은 밀려도 된다. 누르는 것이 밀리면 안 된다.
    */
    await render(page);
    const { checked, unreachable } = await unreachableActions(page);

    if (!TABLE_ROUTES.has(name)) return;

    if (READ_ONLY_TABLE_ROUTES.has(name)) {
      // 🔒 **양방향으로 고정한다.** 여기 등재된 화면의 표에 누를 것이 생기면 이 줄이
      //    빨개지고, 고치는 방법은 이 목록에서 한 줄 빼는 것이다 — 그러면 그 순간부터
      //    닿는지를 재기 시작한다. 그냥 `return` 하면 새 버튼이 조용히 검사 밖에 선다.
      expect(
        checked,
        `${route} 의 표에 누를 것이 생겼다 — READ_ONLY_TABLE_ROUTES 에서 '${name}' 을 빼라`,
      ).toBe(0);
      return;
    }

    // 🔒 양성 대조 — 표 안에 누를 것이 하나도 없으면 아래 단언이 공허하다.
    expect(checked, `${route} 의 표에 누를 것이 없다 — 이 검사가 공허하다`).toBeGreaterThan(0);
    expect(
      unreachable,
      unreachable
        .map(
          (hit) =>
            `[${hit.table}] ${hit.column} 의 "${hit.control}" 이 ` +
            `${hit.controlRight}px 에 있는데 보이는 끝은 ${hit.visibleRight}px ` +
            `— ${hit.controlRight - hit.visibleRight}px 만큼 밀어야 닿는다`,
        )
        .join(' | '),
    ).toEqual([]);
  });
}
