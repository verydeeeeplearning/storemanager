import type { Page } from '@playwright/test';

// 🔒 대비 기준(본문 4.5:1 · 큰 글자 3:1)은 정본을 가져다 쓴다. 이 파일에 숫자를 다시 적지 않는다
//    — 센서가 둘이면 기준을 올릴 때 한쪽만 바뀌고 둘 다 맞아 보인다(PLAN_70 D-30).
//    `@/` 별칭은 e2e/tsconfig.json 에 없어서 상대 경로로 가져온다.
import { AA_BODY, AA_LARGE } from '../../web/lib/contrast';

/**
 * **글자가 배경 위에서 실제로 읽히는가** (PLAN_54 C6 Phase 2).
 *
 * 🔴 왜 필요한가 (실측 2026-08-23). 이 레포는 어두운 프로토타입 셸에서 밝은 제품 셸로
 *    옮겨 왔는데, 그때 만든 규칙 몇 개가 **밝은 글자색을 그대로 들고 왔다**
 *    (`.guardrail { color: #f0d2bf }` · `.field small { color: rgba(255,255,255,.66) }`).
 *    밝은 배경 위의 밝은 글자는 **오류가 아니다** — 요소는 존재하고, DOM 에 텍스트도
 *    있고, `toBeVisible()` 도 통과하고, Playwright 는 그것을 클릭까지 한다.
 *    사람 눈으로만 "거기 아무것도 없다" 로 보인다.
 *
 * 🔒 **계산하지 말고 재라.** 어느 조상이 배경을 칠하는지는 CSS 규칙만 봐서는 알 수 없다.
 *    브라우저에게 `getComputedStyle` 로 묻고, 반투명이면 조상과 합성한다.
 *
 * ⚠️ 이 함수는 **보이는 글자만** 본다. 숨은 것·빈 것·자식이 있는 상자는 건너뛴다
 *    (부모의 색은 자식이 다시 검사한다).
 */
export type UnreadableText = {
  readonly selector: string;
  readonly text: string;
  readonly color: string;
  readonly background: string;
  readonly ratio: number;
};

/**
 * 🔒 `checked` 를 함께 돌려준다 — **양성 대조**다. 렌더가 실패했거나 선택자가 빗나가면
 *    검사 대상이 0건이 되고, 그러면 "위반 0건" 은 화면이 아니라 **빈 것에 대한 진술**이다.
 */
export type ReadabilityReport = {
  readonly checked: number;
  readonly unreadable: readonly UnreadableText[];
};

export async function measureReadability(
  page: Page,
  root = 'body',
): Promise<ReadabilityReport> {
  // 🔴 **전이 중에는 재지 않는다** (실측 2026-08-25). `.button` 은 색·배경에 140ms
  //    transition 이 걸려 있어서, 마우스가 우연히 버튼 위에 있으면 측정이 **중간 프레임**
  //    을 잡는다 — 실제로 `rgb(243,212,202) on rgb(212,106,70) = 2.54:1` 이 나왔고, 그
  //    두 색은 정지 상태에서는 **존재하지 않는다.** 같은 spec 을 3회 반복하면 통과한다.
  //
  //    🔒 flake 를 재시도로 덮지 않고 **원인을 없앤다** — 전이를 끄고, 마우스를 화면 밖으로
  //       치운다. 그러면 이 함수는 항상 *정지 상태의 색*을 잰다. 그것이 사람이 읽는 색이다.
  await page.mouse.move(-1, -1);
  await page.addStyleTag({
    content: '*, *::before, *::after { transition: none !important; animation: none !important; }',
  });
  return page.evaluate(
    ({ rootSelector, aaNormal, aaLarge }) => {
      type Row = {
        selector: string;
        text: string;
        color: string;
        background: string;
        ratio: number;
      };

      function parse(value: string): [number, number, number, number] | null {
        const nums = value.match(/[\d.]+/g);
        if (!nums || nums.length < 3) return null;
        return [
          Number(nums[0]),
          Number(nums[1]),
          Number(nums[2]),
          nums.length > 3 ? Number(nums[3]) : 1,
        ];
      }

      function over(
        top: [number, number, number, number],
        bottom: [number, number, number],
      ): [number, number, number] {
        const a = top[3];
        return [
          top[0] * a + bottom[0] * (1 - a),
          top[1] * a + bottom[1] * (1 - a),
          top[2] * a + bottom[2] * (1 - a),
        ];
      }

      /** 실제로 칠해지는 배경 — 반투명이면 조상 쪽으로 계속 합성한다. */
      function paintedBackground(node: Element): [number, number, number] {
        const stack: [number, number, number, number][] = [];
        let current: Element | null = node;
        while (current) {
          const parsed = parse(getComputedStyle(current).backgroundColor);
          if (parsed && parsed[3] > 0) {
            stack.push(parsed);
            if (parsed[3] >= 1) break;
          }
          current = current.parentElement;
        }
        // 바닥은 흰색이다 — 아무도 안 칠했으면 브라우저 기본 캔버스.
        let result: [number, number, number] = [255, 255, 255];
        for (let i = stack.length - 1; i >= 0; i -= 1) result = over(stack[i], result);
        return result;
      }

      function luminance([r, g, b]: [number, number, number]): number {
        const f = (channel: number) => {
          const c = channel / 255;
          return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
        };
        return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
      }

      function path(node: Element): string {
        const parts: string[] = [];
        let current: Element | null = node;
        for (let depth = 0; current && depth < 4; depth += 1) {
          const cls = current.className;
          parts.unshift(
            current.tagName.toLowerCase()
            + (typeof cls === 'string' && cls ? `.${cls.trim().split(/\s+/).join('.')}` : ''),
          );
          current = current.parentElement;
        }
        return parts.join(' > ');
      }

      const root = document.querySelector(rootSelector);
      if (!root) {
        return {
          checked: 0,
          unreadable: [{ selector: rootSelector, text: '(없음)', color: '', background: '', ratio: 0 }],
        };
      }

      let checked = 0;
      const found: Row[] = [];
      for (const node of root.querySelectorAll<HTMLElement>('*')) {
        // 🔒 **직접 가진 글자만** 본다. 상자는 자식이 다시 검사하므로 여기서 세면
        //    같은 실패가 조상 수만큼 중복 보고된다.
        const own = [...node.childNodes]
          .filter((child) => child.nodeType === Node.TEXT_NODE)
          .map((child) => child.textContent ?? '')
          .join('')
          .trim();
        if (!own) continue;
        const style = getComputedStyle(node);
        if (style.visibility === 'hidden' || style.display === 'none' || style.opacity === '0') continue;
        const rect = node.getBoundingClientRect();
        if (rect.width === 0 || rect.height === 0) continue;

        const fg = parse(style.color);
        if (!fg) continue;
        checked += 1;
        const bg = paintedBackground(node);
        const text = over(fg, bg);
        const [lighter, darker] = [luminance(text), luminance(bg)].sort((a, b) => b - a);
        const ratio = (lighter + 0.05) / (darker + 0.05);

        const size = Number.parseFloat(style.fontSize);
        const weight = Number.parseInt(style.fontWeight, 10) || 400;
        const large = size >= 24 || (size >= 18.66 && weight >= 700);
        if (ratio >= (large ? aaLarge : aaNormal)) continue;

        found.push({
          selector: path(node),
          text: own.slice(0, 40),
          color: style.color,
          background: `rgb(${bg.map((c) => Math.round(c)).join(', ')})`,
          ratio: Math.round(ratio * 100) / 100,
        });
      }
      return { checked, unreadable: found };
    },
    { rootSelector: root, aaNormal: AA_BODY, aaLarge: AA_LARGE },
  );
}
