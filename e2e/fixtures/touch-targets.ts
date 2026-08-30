import type { Page } from '@playwright/test';

/**
 * **조작 요소의 실제 히트 영역** (PLAN_59 Phase 4).
 *
 * ## 🔴 `getBoundingClientRect()` 는 히트 영역이 아니다
 *
 * 이 레포는 카드 전체를 누르게 하려고 `a::after { position: absolute; inset: 0 }` 관용구를
 * 쓴다. 그때 링크의 rect 는 **글자만큼**이지만 실제로 눌리는 것은 **카드 전체**다.
 * 리뷰 때 이것을 모르고 재서 92px 카드를 18px 링크로 셌고, `/store` 10건 + `/onboarding`
 * 12건 = **유령 지적 22건**이 될 뻔했다(보고서에 넣기 전에 잡았다).
 *
 * 🔒 그래서 오버레이가 있으면 **`elementFromPoint` 로 되읽어** 진짜 히트 영역을 구한다.
 *    "오버레이 선언이 있다" 가 아니라 "그 자리를 누르면 이 링크로 간다" 를 확인한다.
 *
 * ## 어떤 기준으로 재는가
 *
 * | 기준 | 값 | 적용 대상 |
 * |---|---|---|
 * | WCAG 2.2 AA **2.5.8** Target Size (Minimum) | 24×24 | 인라인 링크는 **예외** |
 * | 이 레포 자기 기준 `--touch-min` | 48×48 | 인라인이 아닌 조작 요소 |
 *
 * ⚠️ **인라인 링크를 48px 로 강제하지 않는다.** 문장 속 링크는 2.5.8 의 명시적 예외이고,
 *    거기에 높이를 주면 줄 간격이 벌어져 글이 읽히지 않는다. 대신 그 링크가 **행의 주된
 *    행동**이면 행 전체를 히트 영역으로 넓히는 것이 이 레포의 처방이다(`/store` 허브 카드).
 */

export type TouchTarget = {
  readonly selector: string;
  readonly text: string;
  /** 요소 자신의 크기 */
  readonly w: number;
  readonly h: number;
  /** 실제로 눌리는 영역 — 오버레이가 있으면 그 조상의 크기다 */
  readonly hitW: number;
  readonly hitH: number;
  readonly overlay: boolean;
  /** 문장 속 링크인가 — 2.5.8 예외 대상 */
  readonly inline: boolean;
};

/** 이 레포가 선언한 PoS 터치 하한 (`--touch-min`). */
export const TOUCH_MIN_PX = 48;
/** WCAG 2.2 AA 2.5.8 최소값. */
export const WCAG_MIN_PX = 24;

export async function touchTargets(
  page: Page,
): Promise<{ checked: number; targets: TouchTarget[] }> {
  return page.evaluate(() => {
    const SELECTOR = 'a[href], button, input[type="checkbox"], input[type="radio"], summary, [role="button"]';
    const out: {
      selector: string;
      text: string;
      w: number;
      h: number;
      hitW: number;
      hitH: number;
      overlay: boolean;
      inline: boolean;
    }[] = [];
    let checked = 0;

    function describe(node: Element): string {
      const tag = node.tagName.toLowerCase();
      const cls = typeof node.className === 'string' && node.className
        ? '.' + node.className.trim().split(' ').filter(Boolean).slice(0, 2).join('.')
        : '';
      return tag + cls;
    }

    for (const node of Array.from(document.querySelectorAll(SELECTOR))) {
      const style = getComputedStyle(node);
      if (style.display === 'none' || style.visibility === 'hidden') continue;
      if (style.clipPath && style.clipPath !== 'none') continue;
      const rect = node.getBoundingClientRect();
      if (rect.width === 0 || rect.height === 0) continue;
      checked += 1;

      /* 🔒 오버레이는 **되읽어서** 확인한다. `::after` 선언만 보고 넓다고 세면, 선언은
         있는데 조상이 `position: static` 이라 안 퍼지는 경우를 놓친다. */
      const after = getComputedStyle(node, '::after');
      const declaresOverlay = after.content !== 'none' && after.position === 'absolute';
      let hit = rect;
      let overlay = false;
      if (declaresOverlay) {
        let anchor: HTMLElement | null = node.parentElement;
        while (anchor && getComputedStyle(anchor).position === 'static') {
          anchor = anchor.parentElement;
        }
        if (anchor) {
          /* 🔴 **`elementFromPoint` 는 뷰포트 밖 좌표에 `null` 을 준다.** 그래서 접힌
             화면에서 아래쪽 카드는 오버레이가 있는데도 "없다" 로 잡혔다 — 375px `/store`
             에서 카드 링크 4개가 18px 로 보고됐는데 1024px 에서는 정상이었다(2026-08-26).
             원인이 증상을 안 닮는다: 좁은 폭의 결함처럼 보이지만 **폭과 무관**하다.
             🔒 그래서 재기 전에 화면 안으로 끌어온다. 스크롤은 위치만 바꾸고 **크기는
                바꾸지 않으므로** 판정에 영향이 없다. */
          let box = anchor.getBoundingClientRect();
          /* ⚠️ **완전히 밖일 때만 옮기면 부족했다.** 하단 탭바(고정, 61px)에 절반 걸친 행은
             `top < innerHeight` 라 "보인다" 로 판정돼 스크롤을 건너뛰었고, 그 뒤 찌른 점이
             전부 탭바 위였다 — 오버레이가 멀쩡한데 없다고 나왔다(`/onboarding` 12개 중
             2~4개만, 실행마다 다른 것이 걸렸다: 위치가 스크롤에 달렸기 때문이다).
             🔒 그래서 **고정 크롬이 앉는 아래쪽 여유**까지 확보되지 않으면 가운데로 옮긴다. */
          const BOTTOM_CHROME = 96;
          const clear = box.top >= 0 && box.bottom <= window.innerHeight - BOTTOM_CHROME
            && box.left >= 0 && box.right <= window.innerWidth;
          if (!clear) {
            anchor.scrollIntoView({ block: 'center', inline: 'center' });
            box = anchor.getBoundingClientRect();
          }
          /* 🔴 **기하 중심이 아니라 '보이는 부분의 중심'을 찌른다.** 페이지 맨 아래 요소는
             `scrollIntoView` 로도 가운데에 못 온다 — 더 스크롤할 곳이 없기 때문이다. 그때
             기하 중심은 뷰포트 밖이고 `elementFromPoint` 는 `null` 을 준다. 그러면 오버레이가
             멀쩡한데 "없다" 로 잡혀, 목록 맨 아래 항목만 결함처럼 보인다(실측: `/onboarding`
             12개 중 마지막 둘, `/settings` 마지막 하나 — 위치만 다르고 코드는 같다). */
          const vx0 = Math.max(box.left, 0);
          const vy0 = Math.max(box.top, 0);
          const vx1 = Math.min(box.right, window.innerWidth);
          const vy1 = Math.min(box.bottom, window.innerHeight);
          const inView = vx1 > vx0 && vy1 > vy0;

          /* 🔒 **한 점만 찌르면 가림과 부재를 구별할 수 없다.** 하단 탭바·대화 입구가
             고정으로 떠 있어서, 목록 맨 아래 항목은 가운데가 그 위에 놓인다 — 오버레이는
             멀쩡한데 "없다" 로 잡힌다. 오버레이는 `inset: 0` 이라 **안쪽 어느 점이든**
             그 링크로 가야 하므로, 세 점 중 하나만 통해도 오버레이가 있는 것이다.
             ⚠️ 가려진 것 자체는 별개 결함(리뷰 D-02)이고 이 계측기가 판정할 일이 아니다. */
          const probes: [number, number][] = inView
            ? [
                [(vx0 + vx1) / 2, vy0 + (vy1 - vy0) * 0.25],
                [(vx0 + vx1) / 2, (vy0 + vy1) / 2],
                [vx0 + (vx1 - vx0) * 0.25, vy0 + (vy1 - vy0) * 0.25],
              ]
            : [];
          for (const [px, py] of probes) {
            const top = document.elementFromPoint(px, py);
            if (top && (top === node || node.contains(top) || top.contains(node))) {
              hit = box;
              overlay = true;
              break;
            }
          }
        }
      }

      /* 문장 속 링크인가 — 형제 중에 글자를 가진 텍스트 노드가 있으면 인라인이다.
         `display: block/flex` 로 선언된 것은 문장이 아니다. */
      const parent = node.parentElement;
      const siblingText = parent
        ? Array.from(parent.childNodes)
            .filter((child) => child !== node && child.nodeType === Node.TEXT_NODE)
            .map((child) => (child.textContent ?? '').trim())
            .join('')
        : '';
      const inline = style.display.startsWith('inline') && siblingText.length > 0;

      out.push({
        selector: describe(node),
        text: (node.textContent ?? '').trim().slice(0, 24)
          || (node.getAttribute('aria-label') ?? '').slice(0, 24),
        w: Math.round(rect.width * 10) / 10,
        h: Math.round(rect.height * 10) / 10,
        hitW: Math.round(hit.width * 10) / 10,
        hitH: Math.round(hit.height * 10) / 10,
        overlay,
        inline,
      });
    }
    return { checked, targets: out };
  });
}

/**
 * 자기 기준(48px) 미달 — 인라인 링크는 뺀다(2.5.8 예외).
 *
 * 🔒 **WCAG 24px 용 함수를 따로 두지 않는다.** 48 미달을 전부 걸러 낸 뒤 소비자가
 *    `WCAG_MIN_PX` 로 면제를 판정하므로, 24px 판별기를 따로 export 하면 아무도 부르지
 *    않는 죽은 규칙이 하나 는다(실제로 한 번 그렇게 만들었다가 걷어냈다).
 */
export function belowTouchMin(targets: readonly TouchTarget[]): TouchTarget[] {
  return targets.filter((t) => !t.inline && (t.hitW < TOUCH_MIN_PX || t.hitH < TOUCH_MIN_PX));
}

export function describeTarget(t: TouchTarget): string {
  const hit = t.overlay ? ` (오버레이 히트 ${t.hitW}×${t.hitH})` : '';
  return `${t.selector} "${t.text}" ${t.w}×${t.h}${hit}`;
}
