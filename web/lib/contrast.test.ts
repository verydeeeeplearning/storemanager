import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

import { describe, expect, it } from 'vitest';

import { AA_BODY, AA_LARGE } from './contrast';

/**
 * 대비 기준 상수의 **단일 출처** 센서 (PLAN_70 D-30).
 *
 * ## 무엇이 있었나
 *
 * 정본은 `web/lib/contrast.ts` 의 `AA_BODY`·`AA_LARGE` 다. 그런데 E2E 가독성 측정기
 * (`e2e/fixtures/readable.ts`)가 같은 두 숫자를 `AA_NORMAL`·`AA_LARGE` 라는 이름으로
 * 다시 선언해 쓰고 있었다. 기준을 AAA 로 올리는 순간 한쪽만 바뀌고, 단위 시험(정본)과
 * E2E 측정기(사본)가 서로 다른 답을 내면서 둘 다 맞아 보인다. `contrast.ts` 머리말이
 * 이 모듈을 만든 이유로 든 위험과 같다.
 *
 * ## 어떻게 막나
 *
 * 사본이 다시 생기지 못하게 `readable.ts` 의 **소스 글자**를 읽어 검사한다. 이름이
 * 아니라 모양을 본다 — 정본을 상대 경로로 import 해야 하고(`@/` 별칭은 `e2e/tsconfig.json`
 * 에 없다), 코드에 `4.5` 를 직접 적지 않아야 한다.
 */

const READABLE_URL = new URL('../../e2e/fixtures/readable.ts', import.meta.url);
const CONTRAST_URL = new URL('./contrast.ts', import.meta.url);

/** 주석만 있는 줄(`*`·`/*`·`//` 로 시작)을 뺀 소스. 주석 속 숫자는 사본이 아니다. */
function codeOnly(source: string): string {
  return source
    .split(/\r?\n/)
    .filter((line) => !/^\s*(\*|\/\*|\/\/)/.test(line))
    .join('\n');
}

describe('대비 기준 정본 (web/lib/contrast.ts)', () => {
  it('🔒 정본이 WCAG 2.1 AA 의 두 값을 갖는다', () => {
    expect(AA_BODY).toBe(4.5);
    expect(AA_LARGE).toBe(3);
  });

  it('🔒 양성 대조 — 아래 검사들이 읽는 파일이 실제로 이 두 상수를 선언한다', () => {
    // 경로가 틀려 빈 문자열을 읽으면 "사본 없음" 이 공허하게 통과한다. 먼저 그 경우를 막는다.
    const canonical = readFileSync(fileURLToPath(CONTRAST_URL), 'utf8');
    expect(canonical).toMatch(/export const AA_BODY\s*=\s*4\.5/);
    expect(canonical).toMatch(/export const AA_LARGE\s*=\s*3/);

    const readable = readFileSync(fileURLToPath(READABLE_URL), 'utf8');
    expect(readable).toContain('measureReadability');
  });
});

describe('E2E 가독성 측정기는 대비 기준을 복제하지 않는다 (e2e/fixtures/readable.ts)', () => {
  const source = readFileSync(fileURLToPath(READABLE_URL), 'utf8');
  const code = codeOnly(source);

  it('🔴 대비 기준 상수를 자기 파일에서 다시 선언하지 않는다', () => {
    // 걸린 줄만 실패 메시지에 보이게 한다(파일 전체를 찍지 않는다).
    expect(code.match(/^.*\bconst\s+AA_(NORMAL|LARGE|BODY)\b.*$/m)?.[0]).toBeUndefined();
  });

  it('🔴 정본을 상대 경로로 import 한다', () => {
    // `@/lib/contrast` 는 안 된다 — e2e/tsconfig.json 에 paths 가 없다.
    const imported = source.match(
      /import\s*\{([^}]*)\}\s*from\s*'\.\.\/\.\.\/web\/lib\/contrast'/,
    );
    expect(imported, "readable.ts 에 from '../../web/lib/contrast' import 가 없다").not.toBeNull();
    const names = (imported?.[1] ?? '').split(',').map((name) => name.trim());
    expect(names).toEqual(expect.arrayContaining(['AA_BODY', 'AA_LARGE']));
  });

  it('🔴 코드에 4.5 를 직접 적지 않는다 (상수 이름만 바꿔 숨긴 사본도 막는다)', () => {
    expect(code.match(/^.*(?<![\d.])4\.5(?!\d).*$/m)?.[0]).toBeUndefined();
  });
});
