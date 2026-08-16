import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

/**
 * 마이파이소 브랜드 팔레트가 **한곳에만** 있는가 (PLAN_49 M0 · `22` §6-5 · `_설계브리프` §1).
 *
 * 🔴 2026-08-16 토큰명 정정 — `--brand-deep`/`--brand-tint` 는 이 레포가 임의로 붙인
 * 이름이었다. 정본은 **`--brand-dark`/`--brand-bg`** 다(`22` §6-5 승계 · 불변).
 * 이름이 다르면 설계 문서를 보고 온 사람이 토큰을 못 찾아 **또 하나를 만든다.**
 *
 * 🔒 그리고 D7의 다른 절반을 지킨다 — **"상태 의미색과 브랜드 컬러는 분리 유지"**.
 * `_설계브리프` §1: *"주황 CTA와 '대기(amber)' 배지가 같은 화면에 놓일 때 색이 붙어
 * 보이지 않도록"*. 상태색에 브랜드 값이 들어가면 "경고"와 "우리 색"이 같아져 둘 다
 * 의미를 잃는다.
 */

function walk(dir: string): string[] {
  let entries: string[];
  try {
    entries = readdirSync(dir);
  } catch {
    return [];
  }
  const files: string[] = [];
  for (const entry of entries) {
    if (entry === 'node_modules' || entry.startsWith('.')) continue;
    const full = join(dir, entry);
    if (statSync(full).isDirectory()) files.push(...walk(full));
    else if (/\.(tsx?|css)$/.test(entry)) files.push(full);
  }
  return files;
}

const CSS_PATH = join(process.cwd(), 'app/globals.css');
const css = readFileSync(CSS_PATH, 'utf8');

/** `_설계브리프` §1 — 이름과 값 모두 정본이다. */
const BRAND = {
  '--brand': '#d97757',
  '--brand-dark': '#c15f3c',
  '--brand-bg': '#fbefe9',
};

/** `_설계브리프` §1 상태 의미색 6종 — fg/bg 쌍. */
const STATE = {
  '--st-user-fg': '#1d4ed8',
  '--st-user-bg': '#dbeafe',
  '--st-sys-fg': '#374151',
  '--st-sys-bg': '#f3f4f6',
  '--st-wait-fg': '#b45309',
  '--st-wait-bg': '#fef3c7',
  '--st-done-fg': '#15803d',
  '--st-done-bg': '#dcfce7',
  '--st-error-fg': '#b91c1c',
  '--st-error-bg': '#fee2e2',
  '--st-policy-fg': '#6d28d9',
  '--st-policy-bg': '#ede9fe',
};

function tokenValue(name: string): string | null {
  const match = css.match(new RegExp(`${name}\\s*:\\s*([^;]+);`));
  return match ? match[1].trim().toLowerCase() : null;
}

/** `:root { … }` 블록. 리터럴이 허용되는 유일한 구역. */
function rootBlock(): string {
  const start = css.indexOf(':root');
  const end = css.indexOf('}', start);
  return css.slice(start, end);
}

describe('마이파이소 브랜드 토큰', () => {
  it('정본 이름으로 세 브랜드 토큰을 선언한다', () => {
    // 공허한 통과 방지 — 토큰이 없으면 아래 검사들이 전부 무의미해진다.
    for (const [name, value] of Object.entries(BRAND)) {
      expect(tokenValue(name), `${name} 미선언`).toBe(value);
    }
  });

  it('🔴 폐기된 토큰명을 남겨 두지 않는다', () => {
    // 둘 다 살아 있으면 어느 쪽이 정본인지 다음 사람이 알 수 없다.
    for (const dead of ['--brand-deep', '--brand-tint']) {
      expect(tokenValue(dead), `${dead} 는 폐기된 이름이다`).toBeNull();
    }
  });

  it('상태 의미색 12개를 선언한다 (fg/bg 6쌍)', () => {
    for (const [name, value] of Object.entries(STATE)) {
      expect(tokenValue(name), `${name} 미선언`).toBe(value);
    }
  });

  it('🔒 상태 의미색에 브랜드 값을 넣지 않는다 (D7 분리)', () => {
    const brandValues = Object.values(BRAND);
    for (const name of Object.keys(STATE)) {
      expect(brandValues, `${name} 에 브랜드 값이 들어갔다`).not.toContain(tokenValue(name));
    }
  });

  it('🔒 브랜드 hex 리터럴을 :root 안에만 둔다 (B10 확정을 한 곳 수정으로)', () => {
    const root = rootBlock();
    for (const value of Object.values(BRAND)) {
      const occurrences = css.toLowerCase().split(value).length - 1;
      const inRoot = root.toLowerCase().split(value).length - 1;
      expect(occurrences, `${value} 가 :root 밖에도 있다 — B10 확정 시 놓친다`).toBe(inRoot);
    }
  });

  it('웹 소스 어디에도 브랜드 hex 를 하드코딩하지 않는다', () => {
    // 이 테스트가 없으면 다음 사람이 컴포넌트에 직접 `#d97757` 을 적고, B10 때 놓친다.
    const roots = ['app', 'components', 'lib'];
    const offenders: string[] = [];
    let scanned = 0;
    for (const root of roots) {
      for (const file of walk(join(process.cwd(), root))) {
        if (file.endsWith('brand-tokens.test.ts')) continue;
        scanned += 1;
        const text = readFileSync(file, 'utf8').toLowerCase();
        for (const value of Object.values(BRAND)) {
          if (!text.includes(value)) continue;
          if (file.endsWith(join('app', 'globals.css'))) continue;
          // 🔒 스프라이트는 **생성물**이고 색의 소유자는 `design/캐릭터/svg/` 다.
          //    B10 은 원본 SVG → 재생성으로 흐르지 이 파일을 손으로 고쳐서 흐르지 않는다.
          //    원본과의 drift 는 `brand-sprite.test.ts` 가 따로 잡는다.
          if (file.endsWith(join('components', 'BrandSprite.tsx'))) continue;
          offenders.push(`${file}: ${value}`);
        }
      }
    }
    // 🔒 공허한 통과 방지 — 훑은 파일이 0개면 이 검사는 아무것도 보장하지 않는다.
    expect(scanned, '스캔한 파일이 0개다 — 경로가 틀렸다').toBeGreaterThan(20);
    expect(offenders, '브랜드 hex 가 globals.css 밖에 있다').toEqual([]);
  });
});
