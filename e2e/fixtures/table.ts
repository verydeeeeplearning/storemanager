import type { Locator } from '@playwright/test';

/**
 * 표 본문 행 (PLAN_55 Phase C).
 *
 * ## 🔴 왜 이 파일이 생겼나
 *
 * Phase C 가 카드 목록을 **표**로 바꿨다(정본 웹 16화면 중 12화면이 표다). 그래서
 * `getByRole('article')` 로 카드를 세던 spec 8건이 `0 elements` 로 실패했다 — 화면은
 * 멀쩡했고 **셀 수 있는 요소의 역할이 바뀐 것**이다.
 *
 * ⚠️ **`getByRole('row')` 로 바꾸면 안 된다.** `<thead>` 의 머리 행도 `role=row` 라
 *    개수가 하나씩 늘고, `toHaveCount(1)` 은 `2` 로 실패한다. 그 실패는 "행이 하나 더
 *    있다"처럼 보여서 원인을 데이터 쪽에서 찾게 만든다.
 *
 * 🔒 **한 곳에 둔다.** 같은 표현을 spec 마다 손으로 적으면 다음 재설계 때 절반만
 *    고쳐지고, 두 spec 이 서로 다른 것을 세면서 둘 다 맞아 보인다.
 *
 * 🔒 표가 아예 없을 때(빈 상태)는 `0` 이다 — `DataTable` 은 행이 0건이면 머리만 있는
 *    표를 만들지 않고 문장을 낸다. 그래서 `toHaveCount(0)` 단언이 그대로 성립한다.
 */
export function rows(scope: Locator): Locator {
  return scope.locator('tbody tr');
}

/**
 * 한 행의 **이름 칸** — 그 행이 무엇에 관한 것인지 말하는 첫 열.
 *
 * 🔴 원래 spec 이 `row.locator('b')` 로 잡았다. 이름을 굵게 쓰는 것은 **표기 관습**이지
 *    구조가 아니라서, 마진 표를 새로 만들며 그 관습만 빠뜨리자 *"파서가 이름 필드를 못
 *    읽는다"* 는 메시지로 빨개졌다 — 이름은 멀쩡히 그려져 있었다(실측 2026-08-25).
 *
 * 🔒 그래서 **위치**로 잡는다. 첫 열이 이름 칸인 것은 `DataTable` 을 쓰는 표 전부의
 *    구조이고, 굵기·링크·부제는 그 안에서 바뀔 수 있는 표기다.
 */
export function nameCell(row: Locator): Locator {
  return row.locator('td').first();
}

/**
 * 한 행의 **결정/이동 칸** (`DataTable` 의 `.tbl-act`).
 *
 * 🔴 이것을 따로 둔 이유: 카드 시절 `.briefing-state` 를 직접 적은 spec 이
 *    **6곳**이었고, 표로 바뀌자 여섯이 한꺼번에 빨개졌다. 다음 재설계 때
 *    절반만 고쳐지는 것을 막으려면 이름이 한 군데 있어야 한다.
 *
 * ⚠️ 행에 따라 안에 있는 것이 링크일 수도 버튼일 수도 있다 — 여기서는 칸까지만
 *    돌려주고 역할은 부르는 쪽이 고른다.
 */
export function actionCell(row: Locator): Locator {
  return row.locator('.tbl-act');
}
