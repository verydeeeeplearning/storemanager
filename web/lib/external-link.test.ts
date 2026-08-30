import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

/**
 * 새 창으로 열리는 링크는 **그렇다고 말한다** (PLAN_59 Phase 9 · 리뷰 A-25).
 *
 * 🔴 `/store/grants` 의 `공고 원문 보기` 3개가 `target="_blank"` 인데 아이콘도, `aria-label`
 *    도, *"새 창"* 문구도 없었다. 돌아올 곳을 잃었다고 느끼는 자리다.
 *
 * 🔴 **그리고 리뷰가 못 본 것이 하나 더 있었다** — 케이스 상세의 `접수처` 링크다. 리뷰는
 *    `/store/grants` 만 쟀고, 같은 클래스(`feature-item-source`)를 쓰는 다른 화면은 세지
 *    않았다. 지적을 그 화면에만 적용했으면 **절반만 고치고 끝났을 것**이다
 *    ([[readers-without-a-writer]] — 소비자 쪽에서 전수로 세라).
 *
 * 🔒 그래서 이 센서는 화면이 아니라 **`target="_blank"` 자체**를 센다. 새로 하나 생기면
 *    그때 빨개진다.
 */

function tsxFiles(): string[] {
  const out: string[] = [];
  const stack = ['app', 'components'];
  while (stack.length > 0) {
    const dir = stack.pop() as string;
    for (const entry of readdirSync(join(process.cwd(), dir), { withFileTypes: true })) {
      const rel = `${dir}/${entry.name}`;
      if (entry.isDirectory()) {
        stack.push(rel);
        continue;
      }
      if (rel.endsWith('.tsx') && !rel.includes('.test.')) out.push(rel);
    }
  }
  return out.sort();
}

/** 여는 `<a …>` 태그들. 속성만 본다 — 주석·본문은 대상이 아니다. */
function anchorTags(source: string): string[] {
  return [...source.matchAll(/<a\s[^>]*>/g)].map((m) => m[0]);
}

describe('새 창 링크', () => {
  const external = tsxFiles().flatMap((file) =>
    anchorTags(readFileSync(join(process.cwd(), file), 'utf8'))
      .filter((tag) => tag.includes('target="_blank"'))
      .map((tag) => ({ file, tag })),
  );

  it('🔒 셀 수 있는 대상이 있다 (공허한 통과 방지)', () => {
    // 열거가 0건이면 아래 단언 둘이 전부 공허하다.
    expect(external.length, '`target="_blank"` 링크를 하나도 못 찾았다').toBeGreaterThan(0);
  });

  it('🔴 전부 새 창이라고 말한다', () => {
    const silent = external.filter(({ tag }) => !tag.includes('(새 창)'));
    expect(
      silent.map(({ file }) => file),
      '새 창으로 열리는데 그 말이 없다 — `aria-label` 과 `.sr-only` 둘 다 단다',
    ).toEqual([]);
  });

  it('🔒 새 창은 `rel="noopener noreferrer"` 를 함께 단다', () => {
    // 없으면 새 탭이 `window.opener` 로 이 페이지를 조작할 수 있다.
    const unsafe = external.filter(({ tag }) => !tag.includes('noopener'));
    expect(unsafe.map(({ file }) => file), 'noopener 없는 새 창 링크').toEqual([]);
  });

  it('🔒 탐지기가 아무 링크나 잡지 않는다 (음성 대조)', () => {
    // 양성 대조만 달면 반대쪽으로 넘어간다 — 같은 화면의 내부 링크까지 잡으면
    // 모든 링크에 "(새 창)" 이 붙는다.
    expect(anchorTags('<a href="/today">오늘</a>')).toHaveLength(1);
    expect(
      anchorTags('<a href="/today">오늘</a>').filter((tag) => tag.includes('target="_blank"')),
    ).toEqual([]);
    // 그리고 진짜 새 창은 잡는다.
    expect(
      anchorTags('<a href="https://x" target="_blank">원문</a>').filter((tag) =>
        tag.includes('target="_blank"'),
      ),
    ).toHaveLength(1);
  });
});
