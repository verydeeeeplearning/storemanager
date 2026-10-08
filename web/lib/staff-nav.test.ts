import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

import { staffMoreLinks, staffNav } from './staff-nav';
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

  /**
   * 코드에서 주석을 뺀다. 설명 문장이 검사 대상 행세를 하지 않게 하기 위해서다.
   */
  const codeOf = (source: string) =>
    source.replace(/\/\*[\s\S]*?\*\//g, '').replace(/^\s*\/\/.*$/gm, '');

  /** '준비 중' 이라 적은 코드 줄 가운데 이미 만들어진 기능의 이름을 담은 줄. */
  const claimsBuiltFeatureIsNotBuilt = (code: string, names: readonly string[]) =>
    code.split('\n').filter((line) => line.includes('준비 중') && names.some((n) => line.includes(n)));

  // 이미 만들어진 직원 기능의 이름. 링크로 있는 것과, 공석 응답 화면이 하는 일이다.
  const BUILT_FEATURE_NAMES = [...staffMoreLinks.map((link) => link.label), '공석 지원', '지원·철회'];

  it('🔒 "준비 중" 이라고 적힌 문구가 이미 만들어진 기능을 가리키지 않는다', () => {
    // 🔴 2026-10-08 (PLAN_70 D-36): 공석 지원·철회는 이미 열려 있었는데(`/work/vacancies/[vacancyId]`
    //    화면과 BFF 응답·철회·이의 3종) 더보기 화면이 "준비 중" 이라고 적고 있었다. 예전
    //    시험은 그 목록에 '공석' 항목이 **있어야** 통과했으므로, 공백이 채워진 뒤에도 초록이었다.
    //    그래서 이 시험은 목록의 존재가 아니라 **문구가 가리키는 대상**이 실재하는지를 본다.
    for (const rel of ['lib/staff-nav.ts', 'app/work/more/page.tsx']) {
      const code = codeOf(readFileSync(join(process.cwd(), rel), 'utf8'));
      expect(
        claimsBuiltFeatureIsNotBuilt(code, BUILT_FEATURE_NAMES),
        `${rel}: 이미 만들어진 기능을 "준비 중" 이라고 적었다`,
      ).toEqual([]);
    }
  });

  it('🔒 위 검사가 공허하지 않다 — 거짓 문구는 잡고 참인 문구는 놓아 준다 (대조)', () => {
    const lie = "reason: '지원·철회 기능은 준비 중입니다. 지금은 점주에게 알려 주세요.',";
    expect(claimsBuiltFeatureIsNotBuilt(lie, BUILT_FEATURE_NAMES)).toHaveLength(1);
    // 만들지 않은 기능을 "준비 중" 이라 적는 것은 거짓이 아니다.
    expect(claimsBuiltFeatureIsNotBuilt("what=\"아직 준비 중\"", BUILT_FEATURE_NAMES)).toEqual([]);
    // 주석 속 설명은 검사 대상이 아니다.
    expect(codeOf("// 지원·철회는 준비 중이었다\nconst a = 1;")).not.toContain('준비 중');
  });

  it('공석 지원·철회는 실재한다 — 더보기에서 "준비 중" 으로 적지 않는 이유', () => {
    // 특성화 시험이다(이미 초록이어야 한다). 이 파일들이 사라지면 위 검사의 전제가 깨진다.
    const root = process.cwd();
    for (const rel of [
      'app/work/vacancies/[vacancyId]/page.tsx',
      'app/api/vacancies/[[...operation]]/route.ts',
      'components/StaffAvailabilityReply.tsx',
    ]) {
      expect(existsSync(join(root, rel)), `${rel}: 공석 응답 흐름의 파일이 없다`).toBe(true);
    }
    const bff = readFileSync(join(root, 'app/api/vacancies/[[...operation]]/route.ts'), 'utf8');
    for (const operation of ['responses', 'withdrawals', 'objections']) {
      expect(bff, `BFF 에 ${operation} 가 없다`).toContain(operation);
    }
    // 근무표에서 이 화면으로 들어가는 길이 있다.
    expect(readFileSync(join(root, 'components/StaffSchedule.tsx'), 'utf8')).toContain(
      '/work/vacancies/',
    );
  });
});
