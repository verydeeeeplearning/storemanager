import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

import { BLOCKED, BOUNDARY, NEEDED } from '@/lib/hint-glyph';

/**
 * **한 그림 = 한 뜻** (PLAN_59 Phase 8 · 리뷰 A-15).
 *
 * 🔴 `🔒` 가 세 뜻으로 쓰였고 그중 둘은 **서로 반대**였다(안심 ↔ 차단).
 *
 * 🔒 이 센서가 지키는 사실은 *"세 상수가 있다"* 가 아니라 **"화면이 글리프를 직접 적지
 *    않는다"** 다. 앞엣것은 파일이 존재하기만 해도 참이고, 그렇게 참인 채로 열세 자리가
 *    각자 글리프를 적고 있었다([[existence-check-is-not-correctness]]).
 */

const ROOT = join(process.cwd(), '..');
const SCAN = ['web/lib', 'web/components', 'web/app'];
const SINGLE_SOURCE = 'lib/hint-glyph.ts';

/**
 * 주석을 걷어낸다 — 이 레포는 주석에서 `🔒` 를 강조 기호로 쓴다(수백 줄).
 *
 * 🔴 **정규식 한 방(`/\*[\s\S]*?\*\//g`)으로는 부족했다** (실측 2026-08-26). 두 가지를
 *    놓친다: ① 코드 뒤에 붙는 `return; // 🔒 …` ② 파일 어딘가에서 짝이 어긋나면
 *    **그 뒤의 모든 블록 주석이 밀린다** — `BrandSprite.tsx` 가 그 모양이었고, 주석
 *    한 줄이 실제 UI 문자열인 것처럼 보고됐다.
 *
 * 🔒 그래서 줄 단위 상태기로 판다. 블록 안/밖을 들고 다니므로 한 번 어긋나도 다음
 *    `*​/` 에서 복구된다. `://`(URL)는 주석이 아니다.
 */
function stripComments(source: string): string {
  const out: string[] = [];
  let inBlock = false;
  /*
    ⚠️ **HTML 주석이 먼저다.** `BrandSprite.tsx` 는 SVG 스프라이트 원문을 템플릿
       리터럴로 들고 있고 그 안의 설명은 `<!-- … -->` 다 — TS 주석 규칙으로는 코드로
       읽힌다. 중첩이 불가능한 문법이라 비탐욕 정규식으로 안전하게 걷어낼 수 있다.
  */
  for (const raw of source.replace(/<!--[\s\S]*?-->/g, '').split('\n')) {
    let line = raw;
    let kept = '';
    while (line.length > 0) {
      if (inBlock) {
        const end = line.indexOf('*/');
        if (end === -1) {
          line = '';
        } else {
          inBlock = false;
          line = line.slice(end + 2);
        }
        continue;
      }
      const block = line.indexOf('/*');
      const lineComment = line.search(/(^|[^:])\/\//);
      if (block !== -1 && (lineComment === -1 || block < lineComment)) {
        kept += line.slice(0, block);
        line = line.slice(block + 2);
        inBlock = true;
        continue;
      }
      if (lineComment !== -1) {
        kept += line.slice(0, line.indexOf('//', lineComment));
        line = '';
        continue;
      }
      kept += line;
      line = '';
    }
    out.push(kept);
  }
  return out.join('\n');
}

function sources(dir: string): string[] {
  const out: string[] = [];
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const full = join(dir, entry.name);
    if (entry.isDirectory()) {
      if (entry.name === 'node_modules' || entry.name.startsWith('.next')) continue;
      out.push(...sources(full));
    } else if (/\.tsx?$/.test(entry.name) && !/\.test\.tsx?$/.test(entry.name)) {
      out.push(full);
    }
  }
  return out;
}

const FILES = SCAN.flatMap((dir) => sources(join(ROOT, dir)));
const GLYPHS = [BOUNDARY, BLOCKED, NEEDED];

describe('상태 표시 글리프 단일 출처 (리뷰 A-15)', () => {
  it('전제 — 소스를 실제로 훑는다', () => {
    // 🔒 0건이면 아래가 전부 공허하다([[register-gaps-as-sensors]]).
    expect(FILES.length).toBeGreaterThan(100);
  });

  it('세 뜻이 서로 다른 그림을 쓴다', () => {
    expect(new Set(GLYPHS).size).toBe(GLYPHS.length);
  });

  it('글리프를 화면에 직접 적는 파일이 없다', () => {
    const owners = FILES.filter((file) => {
      const code = stripComments(readFileSync(file, 'utf8'));
      return GLYPHS.some((glyph) => code.includes(glyph));
    }).map((file) => file.split(/[\\/]/).slice(-2).join('/'));
    expect(owners.sort()).toEqual([SINGLE_SOURCE]);
  });

  it('🔒 검사기가 실제로 잡는다 (양성·음성 대조)', () => {
    // 양성 — 주석 밖의 글리프는 잡힌다.
    expect(stripComments(`const x = '${BOUNDARY} 승인 없이 …';`)).toContain(BOUNDARY);
    // 음성 — 주석 안의 강조 기호는 잡지 않는다. 이 구별이 없으면 센서가 수백 건에
    // 발화해 곧바로 죽는다.
    expect(stripComments(`// ${BOUNDARY} 승인 없이 …\nconst x = 1;`)).not.toContain(BOUNDARY);
    expect(stripComments(`/** ${BOUNDARY} 승인 없이 … */\nconst x = 1;`)).not.toContain(BOUNDARY);
    // 🔴 이 둘이 옛 정규식을 통과했다 — 그래서 주석 두 줄이 UI 문자열로 보고됐다.
    expect(stripComments(`return; // ${BOUNDARY} 입력은 그대로 둔다.`)).not.toContain(BOUNDARY);
    expect(stripComments(`/*\n * ${BOUNDARY} 여러 줄\n */\nconst x = 1;`)).not.toContain(BOUNDARY);
    // 🔒 URL 의 `//` 는 주석이 아니다 — 그것까지 자르면 뒤 코드가 통째로 사라진다.
    expect(stripComments(`const u = 'https://a.test'; const v = '${BLOCKED}';`)).toContain(BLOCKED);
    /*
      🔒 SVG 스프라이트의 HTML 주석도 주석이다 — 이것 때문에 `BrandSprite.tsx` 가 잡혔다.
      ⚠️ 양성 대조를 **짝으로** 둔다. 앞 줄만 두면 `stripComments` 가 입력을 통째로
         비워도 통과한다(부재를 묻는 단언은 빈 입력에서 늘 참이다).
    */
    const html = ['<' + '!--', BOUNDARY, '-->', `const v = '${BLOCKED}';`].join(' ');
    expect(stripComments(html)).not.toContain(BOUNDARY);
    expect(stripComments(html)).toContain(BLOCKED);
  });
});
