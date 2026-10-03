import { readFileSync, statSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

/**
 * 서체가 **선언만 되어 있지 않고 실제로 실리는가** (`10_UIUX_진단_개선계획` Phase 3, 2026-09-15 삭제 · 커밋 `4a171237`).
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

/**
 * `next/font/local` 의 `variable:` 값들 — CSS 가 이 이름으로 받아 쓴다.
 *
 * 🔴 **조각이 셋이 되면서 이것도 셋이 됐다** (리뷰 E-08). 첫 번째만 보면 나머지 둘이 CSS 에서
 *    빠져도 조용하다 — 그러면 그 조각의 글자만 대체 서체로 떨어지는데 **화면은 멀쩡해 보인다.**
 */
function declaredVariables(): string[] {
  return [...layout.matchAll(/variable:\s*'([^']+)'/g)].map((m) => m[1]);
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

  it('레이아웃이 그 파일에서 만든 조각을 `next/font/local` 로 싣는다', () => {
    /*
      🔴 **원본을 직접 싣지 않는다** (PLAN_59 Phase 9 · 리뷰 E-08). 2.06MB 한 덩어리를
         첫 화면이 통째로 기다리던 것이 defect 였다. 원본은 이제 **생성기의 입력**이고
         브라우저가 받는 것은 조각이다 — `lib/font-subset.test.ts` 가 그 대응을 센다.
    */
    expect(layout).toContain("from 'next/font/local'");
    expect(layout, '조각을 싣지 않는다').toContain('./fonts/subset/');
    // 🔒 `<html>` 에 붙이지 않으면 변수가 어디에도 정의되지 않는다.
    const attached = layout.match(/className=\{`([^`]*)`\}/)?.[1] ?? '';
    for (const name of ['pretendardLatin', 'pretendardCore', 'pretendardRest']) {
      expect(attached, `${name}.variable 을 <html> 에 안 붙였다`).toContain(`${name}.variable`);
    }
  });

  it('🔒 변수형 축을 살린다 — 굵기가 반올림되지 않도록', () => {
    // `globals.css` 는 520·560·570·650·720·750 을 쓴다. 정적 굵기로는 전부 뭉개진다.
    const weight = layout.match(/weight:\s*'(\d+)\s+(\d+)'/);
    expect(weight, '가변 축 범위(`weight: "min max"`)가 없다').not.toBeNull();
    expect(Number(weight![1])).toBeLessThanOrEqual(100);
    expect(Number(weight![2])).toBeGreaterThanOrEqual(900);

    /*
      🔴 **축을 상수로 묶어 spread 할 수 없다.** `next/font` 로더는 인자를 정적으로 읽어
         `...SUBSET` 을 `Unexpected spread` 로 거부한다 — 그리고 그 실패는 **타입체커에 안
         걸리고 브라우저에서 500** 이 된다. 그래서 조각마다 따로 적을 수밖에 없다.

      🔒 단일 출처가 불가능하면 **일치를 검사**한다. 한 조각만 다른 축으로 실리면 그 글자만
         굵기가 미묘하게 달라지는데, 그건 아무 신호도 내지 않는다.
    */
    const axes = [...layout.matchAll(/weight:\s*'(\d+\s+\d+)'/g)].map((m) => m[1]);
    expect(axes.length, '조각 수와 축 선언 수가 다르다').toBe(declaredVariables().length);
    expect(new Set(axes).size, `조각마다 축이 다르다: ${axes.join(' · ')}`).toBe(1);
  });

  it('🔴 CSS 가 부르는 변수명과 레이아웃이 내보내는 변수명이 같다', () => {
    // 이게 어긋나면 `var(--…)` 가 비어 **조용히 대체 서체**로 떨어진다 — 원래 결함과
    // 똑같은 무증상 실패다. 두 파일에 나뉘어 있어 눈으로는 대조가 잘 안 된다.
    const declared = declaredVariables();
    expect(declared.length, 'layout 에 variable 선언이 없다').toBeGreaterThan(0);
    // ⚠️ 닫는 괄호까지 붙여 세지 않는다 — 이제 `var()` 에 **대체값**이 들어 있어
    //    `var(--font-pretendard-…, …)` 형태다(E-09).
    for (const name of declared) {
      expect(css, `globals.css 가 var(${name}) 를 쓰지 않는다 — 그 조각은 실려도 안 쓰인다`).toContain(
        `var(${name},`,
      );
    }
    // 🔒 반대 방향 — CSS 가 **없는 조각**을 부르지 않는다(오타·삭제 후 잔여).
    const used = [...css.matchAll(/var\((--font-pretendard[a-z0-9-]*)/g)].map((m) => m[1]);
    expect([...new Set(used)].sort(), 'CSS 가 부르는 조각과 layout 이 내보내는 조각이 다르다').toEqual(
      [...declared].sort(),
    );
  });

  it('🔒 대체 서체를 남겨 둔다 (폰트가 못 떠도 한글이 보이도록)', () => {
    /*
      🔴 **두 실패는 다르다.**
         ① 폰트 *파일*이 못 뜬다 → **마지막 조각**의 `fallback:` 이 받는다.
         ② 변수가 *정의조차 안 된다*(`<html>` 에 클래스 미부착) → 선언 자체가 무효가
            되므로 각 `var()` 의 **대체값**이 받아야 한다.
         E-09 가 잡은 것은 ①의 꼬리를 CSS 에 한 번 더 적어 둔 형태였다 — 스택 10항목 중
         뒤 4개가 도달 불가였다. 이제 CSS 에는 ②만 있다.
    */
    const declaration = css.match(/font-family:\s*var\(--font-pretendard[^;]*;/)?.[0] ?? '';
    expect(declaration, '본문 font-family 선언을 못 찾았다').not.toBe('');

    const slots = [...declaration.matchAll(/var\((--[a-z0-9-]+)\s*,([^)]*)\)/g)];
    expect(slots.length, '대체값 없는 var() 가 있다 — 변수가 비면 조판이 UA 기본으로').toBe(
      [...declaration.matchAll(/var\(/g)].length,
    );
    for (const slot of slots) {
      expect(slot[2].trim(), `${slot[1]} 의 대체값이 비었다`).not.toBe('');
    }
    const last = slots[slots.length - 1];
    expect(last[2], '마지막 대체값에 한글 서체가 없다').toMatch(
      /Noto Sans KR|Malgun Gothic|Apple SD Gothic Neo/,
    );
    expect(last[2], '마지막 대체값이 제네릭으로 끝나지 않는다').toMatch(/sans-serif\s*$/);
  });

  it('🔴 var() 사슬 뒤에 서체를 더 붙이지 않는다 — 붙이면 영원히 안 쓰인다', () => {
    /*
      🔴 실측(리뷰 E-09): 계산된 스택이 **10항목**이고 뒤 4개가 도달 불가였다.
         `--font-pretendard` 가 이미 대체 4종 + `sans-serif` 로 끝나는데 CSS 가 그 **뒤에**
         같은 것을 한 번 더 붙였다. 6번째 `sans-serif` 에서 항상 해소되므로 7~10번째는
         어떤 경우에도 도달하지 않는다.

      🔒 조각이 셋이 된 지금도 사실은 같다 — **마지막 `var()` 뒤에는 아무것도 오지 않는다.**
         꼬리는 그 `var()` 의 대체값 자리로 들어가야 한다.
    */
    const declaration = css.match(/font-family:\s*var\(--font-pretendard[^;]*;/)?.[0] ?? '';
    const tail = declaration.slice(declaration.lastIndexOf(')') + 1).replace(/;$/, '').trim();
    expect(tail, `var() 사슬 뒤에 도달 불가 서체가 붙어 있다: ${tail}`).toBe('');

    // 🔒 같은 변수를 두 번 쓰지 않는다 — 두 번째는 어떤 경우에도 안 쓰인다.
    const names = [...declaration.matchAll(/var\((--[a-z0-9-]+)/g)].map((m) => m[1]);
    expect(names.length, `중복된 변수: ${names.join(', ')}`).toBe(new Set(names).size);

    // 🔒 양성 대조 — 같은 계산기로 종전 형태를 재면 꼬리가 잡혀야 한다.
    const before = 'font-family: var(--font-pretendard), "Noto Sans KR", sans-serif;';
    expect(before.slice(before.lastIndexOf(')') + 1).replace(/;$/, '').trim()).not.toBe('');
  });
});
