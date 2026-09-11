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

  /**
   * 목적지 화면임을 확인하는 표식.
   *
   * 🔴 **이 표가 링크보다 짧으면 검사가 조용히 좁아진다** (2026-08-17 발견). 예전에는
   * 하드코딩된 4개짜리 맵이었고, 새 링크(`/work/support`·`/work/incident`)를 추가해도
   * **아무 테스트도 빨개지지 않았다** — 새 항목은 그냥 검사 대상에서 빠졌다.
   * 존재 검사가 정확성 검사가 아닌 것처럼, **허용 목록 방식 정확성 검사는 신규 항목에
   * 대해 아무 말도 하지 않는다.** 아래 완전성 단언이 그 구멍을 막는다.
   */
  const MARKERS: Record<string, string> = {
    '/work/standards': '본사 기준 수신함',
    '/work': '오늘 근무',
    '/work/attendance': '근태',
    '/work/more': '더보기',
    '/work/account': '내 계정',
    '/work/support': '문의하기',
    '/work/incident': '사고 접수',
    '/work/schedule': '근무표',
  };

  it('🔒 표식 목록이 **모든 링크**를 덮는다 — 빠진 항목은 무검증이다', () => {
    const linked = [...staffNav, ...staffMoreLinks].map((item) => item.href).sort();
    expect(Object.keys(MARKERS).sort()).toEqual(linked);
  });

  it('🔒 목적지가 **그 화면**이다 — 실재만으로는 부족하다', () => {
    // 라벨이 목적지 화면 안에 실제로 있는지 본다. 링크를 옮기다 엉뚱한 화면을 가리켜도
    // 파일은 실재하므로 존재 검사는 통과한다.
    for (const [href, marker] of Object.entries(MARKERS)) {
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

  it('🔒 아직 못 만든 것은 링크가 아니라 사유로 그린다', () => {
    // 🔴 **2026-08-17: 이 검사가 가리키는 공백이 바뀌었다.** 예전에는 `근무표` 자체가
    //    없어서 `/work/schedule` 이 링크가 아님을 고정했다. `GET /v1/schedules/me` 가
    //    생겨 화면이 열렸으므로 그 핀은 **거짓이 됐고 실제로 빨개졌다** — 등재해 둔 공백이
    //    채워질 때 갱신을 강제하는 것이 이 패턴의 목적이다.
    //
    //    남은 공백은 **공석 지원·철회**다. 엔드포인트는 있으나
    //    (`/v1/vacancies/{id}/responses/me`) 응답 가능 여부·질문 갈래가 별도 계약이라
    //    반쪽으로 열면 누를 때마다 실패하는 버튼이 된다.
    expect(staffPending.some((item) => item.label.includes('공석'))).toBe(true);
    for (const item of staffPending) expect(item.reason.length).toBeGreaterThan(10);
  });

  it('🔒 `staffPending` 의 항목은 링크로도 존재하지 않는다 — 둘 다면 모순이다', () => {
    // 사유로 "준비 중" 이라 적어 놓고 링크도 있으면, 사용자는 둘 중 하나를 믿는다.
    const labels = new Set([...staffNav, ...staffMoreLinks].map((item) => item.label));
    for (const pending of staffPending) {
      expect(labels.has(pending.label), `${pending.label}: 링크이자 준비중이다`).toBe(false);
    }
  });

  it('현재 탭을 하위 경로에서도 잡는다', () => {
    expect(activeStaffTab('/work')).toBe('today');
    expect(activeStaffTab('/work/inspections/id')).toBe('today');
    expect(activeStaffTab('/work/attendance')).toBe('attendance');
    expect(activeStaffTab('/work/more')).toBe('more');
    expect(activeStaffTab('/work/account')).toBe('more');
  });
});
