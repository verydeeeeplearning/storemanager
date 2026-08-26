import { execFileSync } from 'node:child_process';
import { readFileSync, statSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

/**
 * 폰트 **조각**이 소스와 맞는가 (PLAN_59 Phase 9 · 리뷰 E-08).
 *
 * 🔴 그전에는 웹폰트가 **2,057,688 바이트 단일 woff2** 였고 서브셋이 없었다. 3G 로 묶으면
 *    `document.fonts.status` 가 **35초까지 `loading`** 이었고, 도착하는 순간 상단 `h1` 폭이
 *    `181.5px → 197.2px(+8.7%)` 로 튀었다 — 사용자 눈앞에서의 재조판이다.
 *
 * 🔒 `kr-core` 는 **제품 소스에 실제로 나오는 한글 음절**로 만든다. 그래서 이 파일이
 *    필요하다: 문구를 바꾸면 조각이 낡는데, **낡은 조각은 실패하지 않는다** — 그 글자만
 *    조용히 `kr-rest`(1.58MB)를 끌어오고 화면은 멀쩡해 보인다.
 *
 * ⚠️ 생성기를 `--check` 로 돌린다. 검사 로직을 여기 베껴 쓰면 파서가 둘이 되고, 한쪽만
 *    고쳐지면 두 센서가 다른 답을 내면서 둘 다 맞아 보인다.
 */

const SUBSET_DIR = join(process.cwd(), 'app/fonts/subset');
const manifest: Array<{
  name: string;
  file: string;
  unicodeRange: string;
  preload: boolean;
  bytes: number;
}> = JSON.parse(readFileSync(join(SUBSET_DIR, 'ranges.json'), 'utf8'));

const layout = readFileSync(join(process.cwd(), 'app/layout.tsx'), 'utf8');

describe('폰트 서브셋', () => {
  it('세 조각이 실재하고 진짜 woff2 다', () => {
    expect(manifest.map((c) => c.name)).toEqual(['latin', 'kr-core', 'kr-rest']);
    for (const chunk of manifest) {
      const path = join(SUBSET_DIR, chunk.file);
      const head = readFileSync(path).subarray(0, 4).toString('latin1');
      expect(head, `${chunk.file} 이 woff2 가 아니다`).toBe('wOF2');
      expect(statSync(path).size, `${chunk.file} 크기가 매니페스트와 다르다`).toBe(chunk.bytes);
    }
  });

  it('🔴 첫 화면이 받는 바이트가 원본보다 확실히 작다', () => {
    /*
      🔒 이 검사가 E-08 의 **본론**이다. 조각을 나눠 놓고 셋 다 `preload` 하면 아무것도
         나아지지 않는데, 파일 목록만 보면 나아진 것처럼 보인다.
    */
    const source = statSync(join(process.cwd(), 'app/fonts/PretendardVariable.woff2')).size;
    const eager = manifest.filter((c) => c.preload).reduce((sum, c) => sum + c.bytes, 0);
    expect(eager, `미리 받는 바이트 ${eager} 가 원본 ${source} 의 25% 를 넘는다`).toBeLessThan(
      source * 0.25,
    );

    // 🔒 큰 조각은 **미리 받지 않는다** — 그게 이 설계의 전부다.
    const rest = manifest.find((c) => c.name === 'kr-rest');
    expect(rest?.preload, 'kr-rest 를 미리 받는다').toBe(false);
  });

  it('🔴 레이아웃이 세 조각을 모두 싣는다', () => {
    // ⚠️ 하나라도 빠지면 그 글자만 대체 서체로 떨어진다 — **화면은 멀쩡해 보인다.**
    for (const chunk of manifest) {
      expect(layout, `${chunk.file} 을 싣지 않는다`).toContain(`subset/${chunk.file}`);
    }
    expect(layout, '원본 2MB 를 아직 직접 싣는다').not.toContain(
      "src: './fonts/PretendardVariable.woff2'",
    );
  });

  it('🔒 대체 서체는 마지막 조각에만 붙는다', () => {
    /*
      🔴 앞 조각에 `fallback` 을 적으면 그 대체 서체가 스택에서 `kr-core` **앞**에 끼어들어
         한글이 통째로 `Noto Sans KR` 로 떨어진다. 조각을 나눈 의미가 사라지는데 화면은
         똑같이 잘 보이므로 **아무 신호도 없다.**
    */
    const calls = layout.split('localFont({').slice(1);
    expect(calls, 'localFont 호출을 못 찾았다').toHaveLength(3);
    expect(calls.filter((call) => call.slice(0, call.indexOf('});')).includes('fallback:'))).toHaveLength(
      1,
    );
    const last = calls[2].slice(0, calls[2].indexOf('});'));
    expect(last, '대체 서체가 마지막 조각에 없다').toContain('fallback:');
  });

  it('🔴 조각이 소스 문구와 맞는다 (생성기 --check)', () => {
    /*
      ⚠️ 이 검사가 빨개졌다면 **문구를 고치고 조각을 다시 안 만든 것**이다:

         node scripts/build-font-subsets.mjs

      🔒 낡음은 오류를 내지 않는다 — 새 글자만 `kr-rest` 를 끌어오고 화면은 정상이다.
         그래서 사람 눈이 아니라 여기서 잡는다.
    */
    expect(() =>
      execFileSync(process.execPath, ['scripts/build-font-subsets.mjs', '--check'], {
        cwd: process.cwd(),
        stdio: 'pipe',
      }),
    ).not.toThrow();
  }, 120_000);
});
