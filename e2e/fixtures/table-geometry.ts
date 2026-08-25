import type { Page } from '@playwright/test';

/**
 * 표의 **읽을 수 있는 폭** (PLAN_55 Phase 6.2).
 *
 * ## 🔴 왜 필요한가
 *
 * 승인 검토함의 `항목` 열이 **한 글자 폭**으로 짓눌려, 제목이 세로로 800px 넘게 흘렀다
 * (실측 2026-08-25). 고정 폭 6개의 합이 표 컨테이너를 거의 다 먹었고 남은 열이 최소
 * 내용 폭까지 눌린 것이다 — 한글은 아무 데서나 줄바꿈되므로 그 최소가 한 글자다.
 *
 * 🔒 **기존 센서 전부가 이것을 통과한다.** 요소도 있고(`toBeVisible`) 텍스트도 있고
 *    대비도 정상이고 가로 넘침도 없다(`scrollWidth`). Playwright 는 클릭까지 한다 —
 *    **사람만 못 읽는다**. 그래서 존재가 아니라 **기하**를 잰다.
 *
 * ⚠️ 잘림(`clip`)과 달리 이건 *짓눌림*이라 `scrollWidth - clientWidth` 로도 안 잡힌다.
 *    셀은 좁아진 만큼 **세로로 길어질 뿐** 넘치지 않는다.
 */

export type SquashedCell = {
  readonly table: string;
  readonly column: string;
  readonly width: number;
  readonly height: number;
  readonly text: string;
};

/** 이보다 좁은 본문 셀에 여러 줄 텍스트가 들어가면 사람이 읽지 못한다. */
export const MIN_READABLE_CELL_PX = 60;

/**
 * 열려 있는 화면의 모든 표를 훑어 **짓눌린 셀**을 돌려준다.
 *
 * 판정: 폭이 `MIN_READABLE_CELL_PX` 미만이면서 **높이가 폭보다 크다**. 두 번째 조건이
 * 없으면 `—` 한 글자짜리 좁은 칸이 전부 걸린다 — 그건 정상이다.
 */
export async function squashedCells(
  page: Page,
): Promise<{ checked: number; squashed: SquashedCell[] }> {
  return page.evaluate((minWidth) => {
    const found: {
      table: string;
      column: string;
      width: number;
      height: number;
      text: string;
    }[] = [];
    // 🔒 양성 대조용 — 0건을 검사하고 "짓눌림 없음" 이라 말하지 않는다.
    let checked = 0;
    for (const table of Array.from(document.querySelectorAll('table.tbl'))) {
      const name = table.querySelector('caption')?.textContent?.trim() ?? '(이름 없는 표)';
      const headers = Array.from(table.querySelectorAll('thead th')).map(
        (th) => th.textContent?.trim() ?? '',
      );
      for (const row of Array.from(table.querySelectorAll('tbody tr'))) {
        const cells = Array.from(row.children);
        cells.forEach((cell, index) => {
          const box = cell.getBoundingClientRect();
          const text = (cell.textContent ?? '').trim();
          if (text.length === 0) return;
          checked += 1;
          if (box.width >= minWidth) return;
          // 폭보다 높이가 크면 글자가 세로로 흐르고 있다는 뜻이다.
          if (box.height <= box.width) return;
          found.push({
            table: name,
            column: headers[index] ?? `#${index}`,
            width: Math.round(box.width),
            height: Math.round(box.height),
            text: text.slice(0, 30),
          });
        });
      }
    }
    return { checked, squashed: found };
  }, MIN_READABLE_CELL_PX);
}

export type UnreachableAction = {
  readonly table: string;
  readonly column: string;
  readonly control: string;
  /** 컨테이너의 보이는 오른쪽 끝 */
  readonly visibleRight: number;
  /** 그 컨트롤의 오른쪽 끝 — 이것이 더 크면 가로로 밀어야 닿는다 */
  readonly controlRight: number;
};

/**
 * 표의 **주된 행동에 가로 스크롤 없이 닿는가** (PLAN_56 Phase 8).
 *
 * ## 🔴 잘림이 아니라서 아무 센서도 말하지 않았다
 *
 * `/store/margin` 의 12열 표는 최소 폭이 **1,376px** 인데 1440 화면에서 본문에 주어지는
 * 폭은 그보다 좁다. `.tbl-wrap` 이 `overflow-x: auto` 라 표는 **자기 안에서 가로로
 * 스크롤**한다 — 설계대로다(`_설계브리프` §3.1: 페이지가 가로로 밀리면 결함).
 *
 * 그래서 `clippedContent` 도 `squashedCells` 도 옳게 통과한다. 그런데 그 스크롤 너머로
 * 밀려난 것이 하필 **`펼치기` 버튼**이었다 — 메뉴별 원가 구성(파이)을 여는 유일한 입구다.
 * 곧 화면은 멀쩡한데 **그 화면의 요점에 닿을 수 없었다.**
 *
 * 🥇 그래서 "넘쳤는가" 가 아니라 **"손이 닿는가"** 를 잰다. 숫자 열은 밀려도 된다.
 *    누르는 것이 밀리면 안 된다.
 *
 * ⚠️ 스크롤 위치를 0 으로 두고 잰다. 이미 밀어 놓은 상태에서 재면 *"닿는다"* 가
 *    **사람이 이미 민 덕분**이라는 뜻이 되어 판정이 뒤집힌다.
 */
export async function unreachableActions(
  page: Page,
): Promise<{ checked: number; unreachable: UnreachableAction[] }> {
  return page.evaluate(() => {
    const found: {
      table: string;
      column: string;
      control: string;
      visibleRight: number;
      controlRight: number;
    }[] = [];
    let checked = 0;
    for (const table of Array.from(document.querySelectorAll('table.tbl'))) {
      const name = table.querySelector('caption')?.textContent?.trim() ?? '(이름 없는 표)';
      const wrap = table.closest('.tbl-wrap');
      if (!(wrap instanceof HTMLElement)) continue;
      // 🔒 민 상태에서 재면 판정이 사람의 손동작에 대한 진술이 된다.
      wrap.scrollLeft = 0;
      const visibleRight = wrap.getBoundingClientRect().right;
      const headers = Array.from(table.querySelectorAll('thead th')).map(
        (th) => th.textContent?.trim() ?? '',
      );
      for (const row of Array.from(table.querySelectorAll('tbody tr'))) {
        const cells = Array.from(row.children);
        cells.forEach((cell, index) => {
          for (const control of Array.from(cell.querySelectorAll('button, a[href]'))) {
            checked += 1;
            const box = control.getBoundingClientRect();
            // 🔒 `sticky` 로 고정된 열은 스크롤과 무관하게 제자리다 — 그것은 닿는다.
            if (box.right <= visibleRight + 1) continue;
            found.push({
              table: name,
              column: headers[index] ?? `#${index}`,
              control: (control.textContent ?? '').trim().slice(0, 20),
              visibleRight: Math.round(visibleRight),
              controlRight: Math.round(box.right),
            });
          }
        });
      }
    }
    return { checked, unreachable: found };
  });
}
