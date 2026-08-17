import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

/**
 * JSX 가 쓰는 클래스가 `globals.css` 에 **실재하는가** (PLAN_49 M3).
 *
 * 🔴 왜 생겼나 (2026-08-17): 설정군을 짜면서 `ghost-button` 이라는 **없는 클래스**를 썼다.
 *    타입체크·렌더·유닛 전부 통과한다 — CSS 클래스는 문자열이라 아무도 대조하지 않기
 *    때문이다. 증상은 오류가 아니라 **스타일이 조용히 빠진 버튼**이고, 화면을 직접 눈으로
 *    보기 전에는 드러나지 않는다.
 *
 * 이 센서가 보는 것은 **정적 리터럴**뿐이다. `` `state-badge--${x}` `` 같은 템플릿은
 * 대상이 아니다 — 값을 정적으로 알 수 없다. 그 한계를 아래 테스트가 명시한다.
 */

const CSS = readFileSync(join(process.cwd(), 'app/globals.css'), 'utf8');
const DEFINED = new Set(CSS.match(/\.[A-Za-z][A-Za-z0-9_-]*/g)?.map((m) => m.slice(1)) ?? []);

/**
 * M3 이전부터 정의 없이 쓰이던 클래스 6종.
 *
 * ⚠️ **면제가 아니라 목록이다.** 새 코드가 여기 추가되지 못하게 막는 것이 목적이고,
 *    이 6종 자체는 후속 정리 대상이다. `deep-state--unavailable` 은 BEM modifier 만 없어
 *    "확인 불가" 상태가 스타일 없이 그려진다 — 내가 밟은 것과 같은 형태다.
 */
const KNOWN_UNDEFINED = new Set([
  'correction-detail',
  'decision-actions',
  'decision-controls',
  'deep-state--unavailable',
  'labor-corrections',
  'run-inspector',
]);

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
    else if (full.endsWith('.tsx') && !full.endsWith('.test.tsx')) files.push(full);
  }
  return files;
}

function staticClasses(): Map<string, Set<string>> {
  const used = new Map<string, Set<string>>();
  for (const file of [...walk(join(process.cwd(), 'app')), ...walk(join(process.cwd(), 'components'))]) {
    const source = readFileSync(file, 'utf8');
    for (const match of source.matchAll(/className="([^"{}]*)"/g)) {
      for (const token of match[1].split(/\s+/).filter(Boolean)) {
        const seen = used.get(token) ?? new Set<string>();
        seen.add(file.replace(process.cwd(), '').replace(/\\/g, '/'));
        used.set(token, seen);
      }
    }
  }
  return used;
}

describe('CSS 클래스 실재', () => {
  it('열거가 비어 있지 않다', () => {
    // 0건이면 아래가 공허하게 통과한다.
    expect(DEFINED.size).toBeGreaterThan(50);
    expect(staticClasses().size).toBeGreaterThan(100);
  });

  it('정적 className 이 전부 정의돼 있다 (알려진 부채 제외)', () => {
    const offenders = [...staticClasses()]
      .filter(([token]) => !DEFINED.has(token) && !KNOWN_UNDEFINED.has(token))
      .map(([token, files]) => `${token} ← ${[...files].sort().join(', ')}`)
      .sort();
    expect(offenders, 'globals.css 에 없는 클래스를 쓰고 있다').toEqual([]);
  });

  it('🔒 부채 목록이 낡지 않았다 — 고쳐진 항목은 목록에서 뺀다', () => {
    // 정의가 생겼는데 목록에 남아 있으면, 그 자리는 영구 면제로 굳는다.
    const stale = [...KNOWN_UNDEFINED].filter((token) => DEFINED.has(token)).sort();
    expect(stale, '이미 정의된 클래스가 부채 목록에 남아 있다').toEqual([]);
  });
});

/**
 * 🔴 CSS **변수**도 같은 병을 앓는다 (2026-08-17).
 *
 * 직원 셸을 짜면서 `background: var(--bg)` 를 썼는데 이 레포의 배경 토큰은 `--paper` 다.
 * 미정의 변수는 **오류가 아니라 빈 값**이라 배경이 조용히 투명해진다 — 위의 클래스
 * 센서는 클래스 이름만 보므로 통과하고, 타입체크·빌드·유닛 430건도 전부 통과했다.
 * 없는 클래스(`ghost-button`)와 정확히 같은 실패 방식인데 검사만 없었다.
 */
describe('CSS 변수 실재', () => {
  const DEFINED_VARS = new Set(
    [...CSS.matchAll(/(--[A-Za-z0-9-]+)\s*:/g)].map((match) => match[1]),
  );
  const USED_VARS = [...CSS.matchAll(/var\(\s*(--[A-Za-z0-9-]+)/g)].map((match) => match[1]);

  it('열거가 비어 있지 않다', () => {
    expect(DEFINED_VARS.size).toBeGreaterThan(20);
    expect(USED_VARS.length).toBeGreaterThan(50);
  });

  it('🔒 `var(--x)` 가 가리키는 토큰이 전부 정의돼 있다', () => {
    // 폴백이 있는 `var(--x, 12px)` 는 미정의여도 동작하지만, 이 레포는 폴백을 쓰지 않는다.
    const missing = [...new Set(USED_VARS.filter((name) => !DEFINED_VARS.has(name)))].sort();
    expect(missing, 'globals.css 에 정의가 없는 CSS 변수를 참조한다').toEqual([]);
  });
});
