import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

/**
 * 브랜드 팔레트가 **한곳에만** 있는가 (PLAN_47 2.4 · D7 · `71` B10).
 *
 * D7은 시그니처 컬러를 확정했지만 정식 수치는 **B10 대기**다. `71` B10이 그동안
 * "스토리보드 v1.1 기준값으로 개발 진행"을 허용했으므로 그 값을 토큰으로 박아 두되,
 * **B10 확정 시 한 곳만 고치면 되도록** 리터럴 산포를 막는다.
 *
 * 🔒 그리고 D7의 다른 절반을 지킨다 — **"상태 의미색과 브랜드 컬러는 분리 유지"**
 * (`01` D7 · `22` §6-5). `--orange`(경고)에 브랜드 값이 들어가면 "경고"와 "우리 색"이
 * 같아져 **둘 다 의미를 잃는다.**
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

const BRAND = { '--brand': '#d97757', '--brand-deep': '#c15f3c', '--brand-tint': '#fbefe9' };
const STATUS_TOKENS = ['--orange', '--red'];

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

describe('brand palette tokens', () => {
  it('declares the three D7 brand tokens', () => {
    // 공허한 통과 방지 — 토큰이 없으면 아래 검사들이 전부 무의미해진다.
    for (const [name, value] of Object.entries(BRAND)) {
      expect(tokenValue(name), `${name} 미선언`).toBe(value);
    }
  });

  it('🔒 keeps brand hex literals inside :root so B10 is a one-place edit', () => {
    const root = rootBlock();
    for (const value of Object.values(BRAND)) {
      const occurrences = css.toLowerCase().split(value).length - 1;
      const inRoot = root.toLowerCase().split(value).length - 1;
      expect(occurrences, `${value} 가 :root 밖에도 있다 — B10 확정 시 놓친다`).toBe(inRoot);
    }
  });

  it('🔒 never assigns a brand value to a status token (D7 separation)', () => {
    // 경고색과 브랜드색이 같아지면 둘 다 의미를 잃는다.
    const brandValues = Object.values(BRAND);
    for (const name of STATUS_TOKENS) {
      const value = tokenValue(name);
      expect(value, `${name} 미선언`).not.toBeNull();
      expect(brandValues, `${name} 에 브랜드 값이 들어갔다`).not.toContain(value);
    }
  });

  it('uses the brand token for the logo mark rather than a status or accent color', () => {
    const mark = css.match(/\.brand-mark\s*\{[^}]*\}/);
    expect(mark, '.brand-mark 규칙을 찾지 못했다').not.toBeNull();
    expect(mark![0]).toContain('var(--brand)');
  });

  it('does not hardcode the brand hex anywhere in web source', () => {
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
          offenders.push(`${file}: ${value}`);
        }
      }
    }
    // 🔒 공허한 통과 방지 — 훑은 파일이 0개면 이 검사는 아무것도 보장하지 않는다.
    expect(scanned, '스캔한 파일이 0개다 — 경로가 틀렸다').toBeGreaterThan(20);
    expect(offenders, '브랜드 hex 가 globals.css 밖에 있다').toEqual([]);
  });
});
