import type { Page } from '@playwright/test';

/**
 * **잘려서 도달할 수 없는 내용** (PLAN_55 Phase 6.2).
 *
 * ## 🔴 왜 필요한가
 *
 * `/today` 의 브리핑 보드가 `overflow: hidden` 인 채 그리드 트랙(461px)에 눌려,
 * 내용 777px 중 **352px 이 잘린 채 스크롤바도 없었다**(실측 2026-08-25 · 1280×720).
 * 잘린 것이 하필 그 화면의 요점 — *"내 결정이 필요한 일"* 표 세 줄 전부였다.
 *
 * 🔒 **기존 센서 어느 것도 이것을 못 본다.** 행은 DOM 에 있고, `toBeVisible()` 을
 *    통과하고, `getBoundingClientRect()` 로 재도 73px 짜리 멀쩡한 행이며, 대비도
 *    정상이다. 부모가 그리지 않을 뿐이다. 그래서 **부모 쪽에서** 잰다.
 *
 * ⚠️ 가로 넘침(`scrollWidth > innerWidth`) 검사와 다른 결함이다. 그쪽은 *넘쳐서 보이는*
 *    것이고 이쪽은 *잘려서 안 보이는* 것이라, 한쪽이 통과해도 다른 쪽은 열려 있다.
 *
 * 🔒 **`clip-path` 로 숨긴 접근성 텍스트는 뺀다.** `.tbl-caption` 처럼 1px 로 접어 두고
 *    스크린리더에만 남기는 관용구는 의도된 잘림이다 — 그것까지 세면 센서가 늘 빨갛고,
 *    늘 빨간 센서는 곧 꺼진다.
 */

export type ClippedBox = {
  readonly selector: string;
  readonly clientHeight: number;
  readonly scrollHeight: number;
  readonly lost: number;
  /**
   * `clipped` — 그릇보다 내용이 커서 잘렸다(`overflow: hidden`).
   * `collapsed` — 그릇이 **0으로 접혔다**. 스크롤 컨테이너는 flex·grid 항목일 때
   * 자동 최소 크기가 0 이라 트랙이 통째로 사라진다 — 내용은 밖으로 새어 나와
   * **머리 한 줄만** 보이는 모양이 된다(`/store/margin` 실측 2026-08-25).
   */
  readonly kind: 'clipped' | 'collapsed';
};

/** 이보다 적게 잘린 것은 반올림·경계 오차로 본다. */
export const CLIP_TOLERANCE_PX = 4;

export async function clippedContent(
  page: Page,
): Promise<{ checked: number; clipped: ClippedBox[] }> {
  return page.evaluate((tolerance) => {
    const clipped: {
      selector: string;
      clientHeight: number;
      scrollHeight: number;
      lost: number;
      kind: 'clipped' | 'collapsed';
    }[] = [];
    let checked = 0;

    for (const element of Array.from(document.querySelectorAll('body *'))) {
      const style = getComputedStyle(element);
      // 블록 축이 `visible` 이면 내용이 넘쳐도 그려진다 — 검사 대상이 아니다.
      if (style.overflowY === 'visible') continue;
      // 접근성 관용구(1px + clip-path)는 의도된 잘림이다.
      if (style.clipPath && style.clipPath !== 'none') continue;
      checked += 1;

      /*
        🔴 **접힌 스크롤 컨테이너.** `overflow-x: auto` 한 줄이 **양축**을 스크롤
           컨테이너로 만들고(한 축만 non-visible 이면 다른 축이 `auto` 가 된다),
           그러면 grid·flex 항목으로서 자동 최소 크기가 0 이라 트랙이 사라진다.
           `hidden` 이 아니므로 아래 잘림 검사에는 걸리지 않는다 — 따로 본다.
      */
      const collapsed = element.clientHeight <= 8 && element.scrollHeight > 24;
      // 스크롤이 되는 그릇은 내용이 커도 정상이다. 접힌 것만 결함이다.
      const scrolls = style.overflowY === 'auto' || style.overflowY === 'scroll';
      if (scrolls && !collapsed) continue;
      if (!collapsed && element.clientHeight <= 2) continue;

      const lost = element.scrollHeight - element.clientHeight;
      if (lost <= tolerance) continue;

      const tag = element.tagName.toLowerCase();
      const cls = String((element as HTMLElement).className ?? '')
        .split(/\s+/)
        .filter(Boolean)
        .slice(0, 2)
        .join('.');
      clipped.push({
        selector: cls ? `${tag}.${cls}` : tag,
        clientHeight: element.clientHeight,
        scrollHeight: element.scrollHeight,
        lost,
        kind: collapsed ? 'collapsed' : 'clipped',
      });
    }
    return { checked, clipped };
  }, CLIP_TOLERANCE_PX);
}
