import { readFileSync, statSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

/**
 * 서체가 **선언만 되어 있지 않고 실제로 실리는가** (`10_UIUX_진단_개선계획` Phase 3).
 *
 * 🔴 **원래 결함이 정확히 "선언은 있는데 싣는 곳이 없다" 였다.** `globals.css` 가
 *    `font-family: Pretendard, …` 라고 적어 두었는데 `public/` 도, `next/font` 도,
 *    `@font-face` 도 없었다. 그래서 조판이 **코드가 아니라 실행 기계**에 달려 있었고,
 *    이 기계에는 Pretendard 가 없어 `Noto Sans KR` 로 렌더되고 있었다.
 *
 *    이 실패는 **아무 신호도 내지 않는다** — 렌더는 성공하고, 빌드도 타입체크도 통과하고,
 *    스냅샷도 없고, 글자는 멀쩡히 보인다. 다른 기계로 옮겨야 비로소 달라진다.
 *    그래서 사람 눈이 아니라 여기서 잡는다.
 *
 * ⚠️ 이 파일은 **사실**을 검사한다 — 파일 존재·형식·두 파일의 이름 일치. 서체가 예쁜지는
 *    묻지 않는다.
 */

const FONT_PATH = join(process.cwd(), 'app/fonts/PretendardVariable.woff2');
const layout = readFileSync(join(process.cwd(), 'app/layout.tsx'), 'utf8');
const css = readFileSync(join(process.cwd(), 'app/globals.css'), 'utf8');

/** `next/font/local` 의 `variable:` 값 — CSS 가 이 이름으로 받아 쓴다. */
function declaredVariable(): string | null {
  return layout.match(/variable:\s*'([^']+)'/)?.[1] ?? null;
}

describe('웹폰트가 실제로 실린다', () => {
  it('폰트 파일이 레포에 있다', () => {
    // 🔒 CDN 참조가 아니라 **레포 안**이어야 한다 — 시연장 네트워크가 조판을 좌우하면
    //    지금 고치려는 문제(기계에 따라 글자가 달라진다)가 형태만 바꿔 되돌아온다.
    expect(() => statSync(FONT_PATH), 'app/fonts/PretendardVariable.woff2 가 없다').not.toThrow();
  });

  it('진짜 woff2 다 (LFS 포인터·HTML 오류 페이지가 아니다)', () => {
    // 🔒 크기만 보면 "받긴 받았다" 는 통과한다 — 404 HTML 이나 Git LFS 포인터도 파일이다.
    //    woff2 매직 바이트(`wOF2`)를 직접 확인한다.
    const head = readFileSync(FONT_PATH).subarray(0, 4).toString('latin1');
    expect(head, `woff2 시그니처가 아니다: ${JSON.stringify(head)}`).toBe('wOF2');
    // 변수형 한글 폰트는 1MB 를 훨씬 넘는다. 훨씬 작으면 라틴 서브셋을 잘못 받은 것이다.
    expect(statSync(FONT_PATH).size).toBeGreaterThan(1_000_000);
  });

  it('레이아웃이 그 파일을 `next/font/local` 로 싣는다', () => {
    expect(layout).toContain("from 'next/font/local'");
    expect(layout).toContain('PretendardVariable.woff2');
    // 🔒 `<html>` 에 붙이지 않으면 변수가 어디에도 정의되지 않는다.
    expect(layout, 'className 으로 변수를 붙이지 않았다').toMatch(/className=\{pretendard\.variable\}/);
  });

  it('🔒 변수형 축을 살린다 — 굵기가 반올림되지 않도록', () => {
    // `globals.css` 는 520·560·570·650·720·750 을 쓴다. 정적 굵기로는 전부 뭉개진다.
    const weight = layout.match(/weight:\s*'(\d+)\s+(\d+)'/);
    expect(weight, '가변 축 범위(`weight: "min max"`)가 없다').not.toBeNull();
    expect(Number(weight![1])).toBeLessThanOrEqual(100);
    expect(Number(weight![2])).toBeGreaterThanOrEqual(900);
  });

  it('🔴 CSS 가 부르는 변수명과 레이아웃이 내보내는 변수명이 같다', () => {
    // 이게 어긋나면 `var(--…)` 가 비어 **조용히 대체 서체**로 떨어진다 — 원래 결함과
    // 똑같은 무증상 실패다. 두 파일에 나뉘어 있어 눈으로는 대조가 잘 안 된다.
    const declared = declaredVariable();
    expect(declared, 'layout 에 variable 선언이 없다').not.toBeNull();
    expect(css, `globals.css 가 var(${declared}) 를 쓰지 않는다`).toContain(
      `font-family: var(${declared})`,
    );
  });

  it('🔒 대체 서체를 남겨 둔다 (폰트가 못 떠도 한글이 보이도록)', () => {
    expect(css).toMatch(/var\(--font-pretendard\),\s*"Noto Sans KR"/);
  });
});
