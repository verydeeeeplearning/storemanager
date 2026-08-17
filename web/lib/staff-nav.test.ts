import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

import { activeStaffTab, staffMoreLinks, staffNav, staffPending } from './staff-nav';
import { primaryNav } from './nav';
import { surfaces } from './surfaces';

/**
 * 직원 셸 항해 `F3a` 의 센서.
 *
 * 🔴 **존재 검사는 정확성 검사가 아니다.** 링크 무결성을 "목적지 파일이 있는가" 로만 물었다가
 *    `F02` 가 매출 대시보드를 가리킨 적이 있다 — 둘 다 렌더되니 눌러 봐도 404 가 안 난다.
 *    그래서 여기서는 ①파일이 실재하고 ②**그 파일이 그 화면인지**(제목 문자열)까지 본다.
 */

const appDir = join(process.cwd(), 'app');

function pageFor(href: string): string | null {
  const path = join(appDir, ...href.slice(1).split('/'), 'page.tsx');
  return existsSync(path) ? readFileSync(path, 'utf8') : null;
}

describe('직원 셸 항해', () => {
  it('공허한 통과 방지 — 목록과 라우트가 실재한다', () => {
    expect(staffNav.length).toBe(3);
    expect(staffMoreLinks.length).toBeGreaterThan(0);
    expect(existsSync(join(appDir, 'work', 'page.tsx'))).toBe(true);
    // 없는 경로를 넣으면 `pageFor` 가 실제로 null 을 준다.
    expect(pageFor('/work/does-not-exist')).toBeNull();
  });

  it('모든 목적지가 실재하는 화면이다', () => {
    for (const item of [...staffNav, ...staffMoreLinks]) {
      expect(pageFor(item.href), `${item.href}: 라우트가 없다`).not.toBeNull();
    }
  });

  it('🔒 목적지가 **그 화면**이다 — 실재만으로는 부족하다', () => {
    // 라벨이 목적지 화면 안에 실제로 있는지 본다. 링크를 옮기다 엉뚱한 화면을 가리켜도
    // 파일은 실재하므로 존재 검사는 통과한다.
    const expectations: Record<string, string> = {
      '/work': '오늘 근무',
      '/work/attendance': '근태',
      '/work/more': '더보기',
      '/work/account': '내 계정',
    };
    for (const [href, marker] of Object.entries(expectations)) {
      expect(pageFor(href), `${href}: 라우트가 없다`).toContain(marker);
    }
  });

  it('🔒 직원 항해가 점주 표면으로 나가지 않는다', () => {
    // `_설계브리프` §6-1. 구 `[surface]` 키와 점주 1차 내비 양쪽을 다 본다.
    const ownerHrefs = new Set<string>(primaryNav.map((item) => item.href as string));
    const legacyKeys = new Set(Object.keys(surfaces));
    for (const item of [...staffNav, ...staffMoreLinks]) {
      expect(ownerHrefs.has(item.href), `${item.href}: 점주 내비 목적지다`).toBe(false);
      expect(legacyKeys.has(item.href.slice(1)), `${item.href}: 구 표면 키다`).toBe(false);
      expect(item.href.startsWith('/work')).toBe(true);
    }
  });

  it('🔒 아직 못 만든 화면은 링크가 아니라 사유로 그린다', () => {
    const hrefs = new Set([...staffNav, ...staffMoreLinks].map((item) => item.href));
    expect(hrefs.has('/work/schedule')).toBe(false);
    expect(staffPending.some((item) => item.label.includes('근무표'))).toBe(true);
    for (const item of staffPending) expect(item.reason.length).toBeGreaterThan(10);
  });

  it('현재 탭을 하위 경로에서도 잡는다', () => {
    expect(activeStaffTab('/work')).toBe('today');
    expect(activeStaffTab('/work/attendance')).toBe('attendance');
    expect(activeStaffTab('/work/more')).toBe('more');
    expect(activeStaffTab('/work/account')).toBe('more');
  });
});
