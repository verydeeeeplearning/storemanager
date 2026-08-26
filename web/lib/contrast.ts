/**
 * WCAG 2.1 대비비 — **의존 0 모듈**.
 *
 * 🔒 이 파일은 아무것도 import 하지 않는다. 센서와 런타임 양쪽에서 읽히므로, 여기에
 * 서버 전용 의존이 하나라도 들어오면 클라이언트 번들이 그것을 통째로 끌고 간다
 * (`import-pulls-the-whole-file` — tsc·vitest 는 통과하고 `next build` 만 잡는다).
 *
 * 원래 `brand-tokens.test.ts` 안에 있던 것을 꺼냈다. 두 번째 소비자
 * (`design-tokens.test.ts`)가 생기면서 복제할 자리가 됐기 때문이다 — 대비 계산이 두 벌이
 * 되면 한쪽만 고쳐지고 두 센서가 **다른 답**을 내면서 둘 다 맞아 보인다.
 */

/**
 * sRGB 상대 휘도. 입력은 `#rrggbb` · `rrggbb` · `#rgb` · `rgb`.
 *
 * 🔴 **3자리를 받지 않아 토큰 하나가 계산 밖에 있었다** (2026-08-26). `--panel: #fff` 는
 *    CSS 로는 완전히 정상인데 이 함수가 던져서, 그 면 위의 대비를 재려는 센서가 통째로
 *    실패했다. 색을 6자리로 고쳐 쓰는 것은 토큰 파일을 계산기 사정에 맞추는 일이므로
 *    **계산기 쪽을 넓혔다.**
 */
export function relativeLuminance(hex: string): number {
  const raw = hex.replace('#', '');
  // `#rgb` → `#rrggbb`. CSS 가 허용하는 축약형이므로 토큰에 그대로 있을 수 있다.
  const h = /^[0-9a-fA-F]{3}$/.test(raw)
    ? raw.split('').map((c) => c + c).join('')
    : raw;
  if (!/^[0-9a-fA-F]{6}$/.test(h)) {
    throw new Error(`3자리 또는 6자리 hex 가 아니다: ${hex}`);
  }
  const channels = [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16) / 255);
  const [r, g, b] = channels.map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

/**
 * 두 색의 대비비 (1 ~ 21).
 *
 * 🔒 대비비는 **대칭**이다 — 인자 순서가 결과를 바꾸지 않는다. 그래서 같은 값이 '면'과
 * '글자' 두 역할을 모두 통과하거나 모두 떨어진다. `--brand-dark` 가 버튼 배경이자
 * 텍스트 색을 겸할 수 있는 근거가 이것이다.
 */
export function contrast(a: string, b: string): number {
  const [hi, lo] = [relativeLuminance(a), relativeLuminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

/** WCAG AA 본문 기준. */
export const AA_BODY = 4.5;

/** WCAG AA 큰 글자(18.66px+ bold 또는 24px+) · UI 요소 기준. */
export const AA_LARGE = 3;
