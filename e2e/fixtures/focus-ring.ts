import type { Page } from '@playwright/test';

/**
 * **키보드 포커스가 실제로 보이는가** (PLAN_59 Phase 1).
 *
 * ## 🔴 왜 필요한가
 *
 * 포커스 링 색이 `globals.css` 세 자리에 `#4e8af7` 로 **하드코딩**돼 있었고 두 자리는
 * `var(--brand)` 주황을 따로 썼다. `outline-offset` 때문에 링은 요소가 아니라 **조상의
 * 칠해진 면** 위에 그려지는데, 레일 면(`--rail-bg #efe7db`)에서 그 파랑은 **2.72:1** 이다.
 * 실측하면 표면 25장의 탭 정거장 **367개 중 204개(55.6%)** 가 WCAG 1.4.11 의 3:1 미만이었다.
 *
 * 🔒 **기존 센서 어느 것도 이것을 못 본다.** `readable-surfaces` 는 **글자**만 재고,
 *    포커스는 상호작용 뒤에만 생기므로 첫 페인트 검사에는 아예 나타나지 않는다.
 *
 * 🔒 **링이 놓이는 면을 계산하지 말고 되읽어라.** `outline-offset` 이 양수면 링은 요소
 *    밖이므로 배경은 요소 자신이 아니라 **가장 가까운 불투명 조상**이 칠한 색이다.
 *    음수면(`.step-i` 의 `-2px`) 요소 안이라 답이 달라진다 — 그래서 둘을 갈라 잰다.
 *
 * ⚠️ **전이 중에 재지 않는다.** 색에 transition 이 걸린 컨트롤은 중간 프레임을 잡으면
 *    정지 상태에 존재하지 않는 색이 나온다(`readable.ts` 가 같은 이유로 전이를 끈다).
 */

/** WCAG 2.2 AA 1.4.11 — 비텍스트 UI 요소의 대비 하한. */
export const MIN_FOCUS_CONTRAST = 3;

export type FocusStop = {
  readonly tag: string;
  readonly cls: string;
  readonly text: string;
  /** 링이 놓이는 면을 칠한 요소 (음수 offset 이면 요소 자신). */
  readonly surface: string;
  readonly surfaceRgb: string;
  readonly ringColor: string;
  readonly ringWidth: string;
  readonly ringOffset: string;
  /** 표시 자체가 없으면 `null` — 대비 이전의 문제다. */
  readonly ratio: number | null;
};

/**
 * 🔒 `checked` 를 함께 돌려준다 — **양성 대조**다. Tab 이 한 번도 안 먹었거나 화면이
 *    로그인으로 튕겼으면 검사 대상이 0건이고, 그때의 "위반 없음" 은 화면이 아니라
 *    **빈 것에 대한 진술**이다. 실제로 저장된 세션이 만료돼 25경로가 전부 `/login` 이었는데
 *    정거장 2개씩 잡히며 초록이 난 적이 있다(2026-08-26).
 */
export type FocusReport = {
  readonly checked: number;
  readonly stops: readonly FocusStop[];
  readonly invisible: readonly FocusStop[];
};

export async function measureFocusRings(page: Page, steps = 45): Promise<FocusReport> {
  await page.mouse.move(-1, -1);
  await page.addStyleTag({
    content: '*, *::before, *::after { transition: none !important; animation: none !important; }',
  });

  const stops: FocusStop[] = [];
  for (let i = 0; i < steps; i += 1) {
    await page.keyboard.press('Tab');
    const stop = await page.evaluate(() => {
      const el = document.activeElement as HTMLElement | null;
      if (!el || el === document.body) return null;
      const rect = el.getBoundingClientRect();
      if (rect.width === 0 || rect.height === 0) return { skip: true } as const;

      function parse(value: string): [number, number, number, number] | null {
        const nums = value.match(/[\d.]+/g);
        if (!nums || nums.length < 3) return null;
        return [Number(nums[0]), Number(nums[1]), Number(nums[2]), nums.length > 3 ? Number(nums[3]) : 1];
      }
      function srgb(channel: number): number {
        const v = channel / 255;
        return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
      }
      function luminance(c: [number, number, number]): number {
        return 0.2126 * srgb(c[0]) + 0.7152 * srgb(c[1]) + 0.0722 * srgb(c[2]);
      }
      function label(node: Element): string {
        const cls = node.className;
        return node.tagName.toLowerCase()
          + (typeof cls === 'string' && cls ? `.${cls.trim().split(/\s+/)[0]}` : '');
      }
      /** 이 요소부터(또는 부모부터) 올라가며 처음 만나는 불투명 배경. */
      function painted(from: Element | null): { who: string; rgb: [number, number, number] } {
        let cur: Element | null = from;
        while (cur) {
          const p = parse(getComputedStyle(cur).backgroundColor);
          if (p && p[3] >= 1) return { who: label(cur), rgb: [p[0], p[1], p[2]] };
          cur = cur.parentElement;
        }
        return { who: '(캔버스)', rgb: [255, 255, 255] };
      }

      const style = getComputedStyle(el);
      const width = Number.parseFloat(style.outlineWidth);
      const offset = Number.parseFloat(style.outlineOffset) || 0;
      const hasRing = style.outlineStyle !== 'none' && width > 0;
      // 🔒 offset 이 음수면 링은 요소 **안**에 그려진다 — 그때의 배경은 요소 자신이다.
      const bg = painted(offset < 0 ? el : el.parentElement);
      const ring = parse(style.outlineColor);

      let ratio: number | null = null;
      if (hasRing && ring) {
        const a = luminance([ring[0], ring[1], ring[2]]);
        const b = luminance(bg.rgb);
        ratio = Math.round(((Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05)) * 100) / 100;
      }
      return {
        tag: el.tagName.toLowerCase(),
        cls: typeof el.className === 'string' ? el.className.slice(0, 40) : '',
        text: (el.textContent || el.getAttribute('aria-label') || '').trim().slice(0, 30),
        surface: bg.who,
        surfaceRgb: `rgb(${bg.rgb.join(', ')})`,
        ringColor: style.outlineColor,
        ringWidth: style.outlineWidth,
        ringOffset: style.outlineOffset,
        ratio,
      };
    });
    if (!stop) break;
    if ('skip' in stop) continue;
    stops.push(stop);
  }

  return {
    checked: stops.length,
    stops,
    invisible: stops.filter((s) => s.ratio === null || s.ratio < MIN_FOCUS_CONTRAST),
  };
}

export function describeStop(stop: FocusStop): string {
  const where = `${stop.tag}${stop.cls ? `.${stop.cls.trim().split(/\s+/)[0]}` : ''} "${stop.text}"`;
  if (stop.ratio === null) return `${where} — 포커스 표시가 없다 (outline: none)`;
  return `${where} — ${stop.ringColor} on ${stop.surfaceRgb}(${stop.surface}) = ${stop.ratio}:1`;
}
