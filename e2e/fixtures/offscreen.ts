import type { Page } from '@playwright/test';

/**
 * **가로로 화면 밖에 있고, 어떤 조작으로도 되찾을 수 없는 내용** (PLAN_59 Phase 3).
 *
 * ## 🔴 왜 따로 필요한가
 *
 * 이 레포에는 이미 잘림 센서가 둘 있는데 **둘 다 이것을 못 본다**:
 *
 * | 기존 센서 | 무엇을 재나 | 왜 못 보나 |
 * |---|---|---|
 * | `clipping.ts` `clippedContent` | `scrollHeight > clientHeight` | **세로 축만** 본다 |
 * | 문서 가로 스크롤 (`scrollWidth > innerWidth`) | 페이지가 넘치는가 | `.pos-content` 가 `overflow-x: hidden` 이라 **넘침이 잘림으로 바뀐다** — `document.scrollWidth` 는 뷰포트와 같다 |
 *
 * 실측(2026-08-26): 375px `/onboarding` 의 입력칸이 `x=109..569` 로 **오른쪽 194px(42%)이
 * 화면 밖**인데 스크롤바가 없다. `window.scrollTo(2000, 0)` 후에도 `scrollX = 0` 이고,
 * 보이는 부분을 눌러도 `.pos-content.scrollLeft` 는 0 그대로다 — **어떤 조작으로도 전체를
 * 볼 수 없다.** 그런데 요소는 존재하고, `toBeVisible()` 을 통과하고, Playwright 는 클릭까지
 * 한다(`clipped-layout-passes-every-sensor`).
 *
 * ## 🔒 "되찾을 수 없다" 를 어떻게 판정하나
 *
 * 밖에 있다는 것만으로는 결함이 아니다. 표가 `.tbl-wrap` 안에서 가로 스크롤되면 사용자는
 * **밀어서 볼 수 있다** — 그건 다른 결함이고(행동 열이 멀다 · Phase 4) 다른 처방을 받는다.
 * 그래서 조상 사슬을 걸어 올라가 **밀 수 있는 그릇이 하나라도 있으면 제외**한다.
 */

export type OffscreenBox = {
  readonly selector: string;
  readonly text: string;
  readonly left: number;
  readonly right: number;
  readonly viewport: number;
  /** 화면 밖으로 나간 픽셀 (좌 + 우). */
  readonly outside: number;
  /** 사람이 직접 쓰는 것인가 — 조작 요소이거나 제 글자를 가진 요소. */
  readonly matters: boolean;
};

/** 이보다 적게 나간 것은 반올림·서브픽셀 오차로 본다. */
export const OFFSCREEN_TOLERANCE_PX = 2;

export async function offscreenContent(
  page: Page,
): Promise<{ checked: number; unreachable: OffscreenBox[] }> {
  return page.evaluate((tolerance) => {
    const unreachable: {
      selector: string;
      text: string;
      left: number;
      right: number;
      viewport: number;
      outside: number;
      matters: boolean;
    }[] = [];
    let checked = 0;

    const root = document.documentElement;
    const viewport = root.clientWidth;
    /* 페이지 자체가 가로로 밀리면 전부 되찾을 수 있다 — 이 화면은 검사 대상이 아니다.
       (PoS 에서 가로 스크롤은 그 자체로 결함이지만, 그건 별도 센서가 이미 본다.) */
    const documentScrolls = root.scrollWidth > root.clientWidth + tolerance;

    const INTERACTIVE = 'a,button,input,select,textarea,summary,[role="button"],[tabindex]';

    function describe(node: Element): string {
      const tag = node.tagName.toLowerCase();
      const cls = typeof node.className === 'string' && node.className
        ? '.' + node.className.trim().split(/\s+/).slice(0, 2).join('.')
        : '';
      return tag + cls;
    }

    for (const node of Array.from(document.querySelectorAll('body *'))) {
      const style = getComputedStyle(node);
      if (style.display === 'none' || style.visibility === 'hidden') continue;
      // 접근성 관용구(1px + clip-path)는 의도된 화면 밖이다.
      if (style.clipPath && style.clipPath !== 'none') continue;
      // 포커스를 받아야 나타나는 것(건너뛰기 링크)은 정지 상태에서 밖에 있는 것이 정상이다.
      if (style.position === 'fixed' && node.matches('.pos-skip')) continue;

      const rect = node.getBoundingClientRect();
      if (rect.width === 0 || rect.height === 0) continue;
      checked += 1;

      const outside = Math.max(0, rect.right - viewport) + Math.max(0, -rect.left);
      if (outside <= tolerance) continue;
      if (documentScrolls) continue;

      // 밀 수 있는 그릇이 하나라도 있으면 되찾을 수 있다.
      let reachable = false;
      for (let parent = node.parentElement; parent; parent = parent.parentElement) {
        const ps = getComputedStyle(parent);
        const scrollable = ps.overflowX === 'auto' || ps.overflowX === 'scroll';
        if (scrollable && parent.scrollWidth > parent.clientWidth + tolerance) {
          reachable = true;
          break;
        }
      }
      if (reachable) continue;

      /* 🔒 **감싸개와 알맹이를 함께 세지 않는다.** 입력칸 하나가 넘치면 그 조상 대여섯이
         같이 잡혀 목록이 원인 대신 사슬을 보여 준다. 사람이 직접 쓰는 것 — 조작 요소이거나
         자기 글자를 가진 요소 — 만 `matters` 로 표시하고, 단언은 그것으로 한다. */
      const ownText = Array.from(node.childNodes)
        .filter((child) => child.nodeType === Node.TEXT_NODE)
        .map((child) => (child.textContent ?? '').trim())
        .join(' ')
        .trim();
      const matters = node.matches(INTERACTIVE) || ownText.length > 0;

      unreachable.push({
        selector: describe(node),
        text: (ownText || (node.textContent ?? '').trim()).slice(0, 40),
        left: Math.round(rect.left),
        right: Math.round(rect.right),
        viewport,
        outside: Math.round(outside),
        matters,
      });
    }

    return { checked, unreachable };
  }, OFFSCREEN_TOLERANCE_PX);
}

/** 실패 메시지 한 줄. */
export function describeOffscreen(box: OffscreenBox): string {
  const label = box.text ? ` "${box.text}"` : '';
  return `${box.selector}${label} x=${box.left}..${box.right} (뷰포트 ${box.viewport}, ${box.outside}px 밖)`;
}
