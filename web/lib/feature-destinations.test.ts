import { existsSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

import { FEATURE_CODES } from '@/lib/entitlements';
import { featureDestination } from '@/lib/feature-destinations';

/**
 * 기능 카드가 **실재하는 화면**으로 데려가는가 (2026-08-26).
 *
 * 🔒 존재 검사만으로는 부족하다 — `href` 문자열이 있다고 그 화면이 있는 것은 아니다.
 *    `settings-nav.test.ts` 와 같은 규칙으로 `app/**\/page.tsx` 실재를 함께 묻는다.
 *
 * 🔒 **갈 곳이 없는 기능은 목록으로 등재한다.** `null` 을 그냥 허용하면 새 기능이 조용히
 *    "이름만 있는 칸"으로 남는다 — 그 침묵이 `§7.5 D-2`(게이트만 열리고 갈 곳 없음)였다.
 *    여기에 남아 있는 코드는 *아직 웹 화면이 없다*는 뜻이고, 생기면 이 목록이 빨개진다.
 */

const APP = join(process.cwd(), 'app');

/**
 * 웹 정본 화면이 아직 없는 기능. **늘리지 말고 줄여라.**
 *
 * 🔒 지금은 비어 있다 — 열 개 전부 갈 곳이 있다. 비어 있다고 이 검사를 지우면, 기능을
 *    하나 더했을 때 그 카드가 조용히 "이름만 있는 칸"이 되는 것을 아무도 모른다.
 *    (공허하지 않다는 증명은 아래 `existsSync` 양성 대조가 맡는다.)
 */
const NO_WEB_SCREEN_YET: readonly string[] = [];

function pageOf(href: string): string {
  return join(APP, ...href.replace(/^\//, '').split('/'), 'page.tsx');
}

describe('기능 목적지', () => {
  it('열거가 비어 있지 않다 — 아래 전부가 공허하게 통과하지 않도록', () => {
    expect(FEATURE_CODES.length).toBeGreaterThanOrEqual(10);
  });

  it('갈 곳이 없는 기능은 **등재된 것뿐**이다', () => {
    const orphans = FEATURE_CODES.filter((code) => featureDestination(code) === null);
    expect(orphans.sort()).toEqual([...NO_WEB_SCREEN_YET].sort());
  });

  it('목적지 화면이 실재한다', () => {
    for (const code of FEATURE_CODES) {
      const destination = featureDestination(code);
      if (!destination) continue;
      expect(existsSync(pageOf(destination.href)), `${code}: ${destination.href} 화면이 없다`).toBe(
        true,
      );
    }
  });

  it('🔒 위 검사가 공허하지 않다 — 없는 경로는 실패한다 (양성 대조)', () => {
    expect(existsSync(pageOf('/store/no-such-screen'))).toBe(false);
  });

  it('🔒 안내 문구가 비어 있지 않다 — 카드 둘째 줄이 빈 칸이 되면 안 된다', () => {
    for (const code of FEATURE_CODES) {
      const destination = featureDestination(code);
      if (!destination) continue;
      expect(destination.where.trim().length, `${code}: 안내 문구가 비었다`).toBeGreaterThan(3);
    }
  });

  it('🔒 서로 다른 탭을 가리킨다 — 전부 한 곳이면 안내가 정보를 주지 않는다', () => {
    const wheres = new Set(
      FEATURE_CODES.map((code) => featureDestination(code)?.where).filter(Boolean),
    );
    expect(wheres.size).toBeGreaterThanOrEqual(3);
  });
});
