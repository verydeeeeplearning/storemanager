/**
 * **대화 표면이 어디에 뜨는가** (PLAN_55 Phase 5.C · SPEC_에이전트_대화표면_v2 §4.1).
 *
 * 🔴 왜 센서로 두나. v1 은 이 목록을 **손으로 세서 적었고 틀렸다**(36/29/11 → 실제
 *    47/34/6). `/onboarding` 을 "셸 없음" 으로 분류했는데 그 화면은 `AppShell` 을 쓴다.
 *    숫자가 틀리면 *"의도된 부재"* 목록도 함께 틀리고, 그러면 **빠진 화면과 뺀 화면이
 *    구별되지 않는다.**
 *
 * 🔒 **전수 목록을 적지 않는다.** 34개를 나열하면 라우트 하나 추가할 때마다 이 파일이
 *    바뀌어 머지 소음이 되고, 소음이 되면 목록이 죽는다(`register-gaps-as-sensors`).
 *    대신 ① 셸 없는 소수를 **이름으로** 고정하고 ② 분류가 전부를 덮는지를 잰다.
 *
 * 🔒 **패널은 `AppShell` 이 소유한다** — 화면마다 붙이면 34개 중 하나는 반드시 잊는다.
 *    그래서 이 파일은 "패널이 34곳에 있는가" 가 아니라 **"셸이 패널을 렌더하는가"** 를
 *    잰다. 그것이 실제 불변식이고, 화면이 늘어도 저절로 따라온다.
 */
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join, relative } from 'node:path';

import { describe, expect, it } from 'vitest';

const APP_DIR = join(process.cwd(), 'app');

/** 셸을 쓰지 않는 것이 **옳은** 화면 — 로그인 이전이거나 레일이 방해가 되는 자리. */
const INTENTIONALLY_SHELL_LESS = [
  'page.tsx', // `/` — 진입 리다이렉트
  'consent-terms/page.tsx', // 동의 전문. 레일을 두면 "이미 들어온 것"처럼 읽힌다
  'invite/[token]/page.tsx', // 초대 수락은 로그인 이전이다
  'login/page.tsx',
  'onboarding/dday/page.tsx', // 등록 여정 전용 셸을 따로 쓴다
  'onboarding/intro/page.tsx',
].sort();

/** `AppShell` 을 직접 쓰거나, 그것을 감싼 셸 컴포넌트를 쓰는 화면. */
const APP_SHELL_MARKERS = [
  'AppShell',
  'FeatureScreenShell',
  'CaseDetailShell',
  'DelegationPolicySurface',
];

function pages(dir: string, found: string[] = []): string[] {
  for (const entry of readdirSync(dir)) {
    const full = join(dir, entry);
    if (statSync(full).isDirectory()) pages(full, found);
    else if (entry === 'page.tsx') found.push(relative(APP_DIR, full).replaceAll('\\', '/'));
  }
  return found;
}

const ALL = pages(APP_DIR).sort();
const source = (page: string) => readFileSync(join(APP_DIR, page), 'utf8');
const usesAppShell = (page: string) => APP_SHELL_MARKERS.some((m) => source(page).includes(m));
const usesStaffShell = (page: string) => source(page).includes('StaffShell');
/**
 * PLAN68 U02 점주 Agent-first 셸. 매니저 대화가 곧 대화 입구이므로 패널을 따로 올리지 않는다.
 * 🔒 닫힌 기능 안내는 `AppShell` 로 그리므로, 이 분류는 셸이 열린 화면에만 해당한다.
 */
const usesAgentOwnerShell = (page: string) => source(page).includes('AgentOwnerShell');

describe('대화 표면이 뜨는 자리', () => {
  it('모든 화면이 셋 중 하나로 분류된다 — 미분류가 0이다', () => {
    // 🔒 이것이 이 파일의 핵심이다. 미분류가 생기면 그 화면은 패널이 있는지 없는지
    //    아무도 모르는 상태가 된다 — v1 이 정확히 그 상태에서 숫자를 적었다.
    const unclassified = ALL.filter(
      (page) =>
        !usesAppShell(page)
        && !usesStaffShell(page)
        && !usesAgentOwnerShell(page)
        && !INTENTIONALLY_SHELL_LESS.includes(page),
    );
    expect(
      unclassified,
      `셸이 없는데 "의도된 부재" 목록에도 없다: ${unclassified.join(', ')}. ` +
        '패널을 넣을지 뺄지 정하고 이 목록에 반영해라.',
    ).toEqual([]);
  });

  it('의도된 부재 목록에 죽은 항목이 없다', () => {
    // 🔒 반대 방향 — 화면이 사라졌는데 목록에 남으면 그 줄은 아무것도 안 지킨다.
    const stale = INTENTIONALLY_SHELL_LESS.filter((page) => !ALL.includes(page));
    expect(stale, `사라진 화면이 목록에 남아 있다: ${stale.join(', ')}`).toEqual([]);
  });

  it('의도된 부재 화면은 실제로 셸을 쓰지 않는다', () => {
    // 🔴 v1 이 여기서 틀렸다 — `/onboarding` 을 부재로 적었는데 `AppShell` 을 쓴다.
    const actuallyShelled = INTENTIONALLY_SHELL_LESS.filter(
      (page) => usesAppShell(page) || usesStaffShell(page) || usesAgentOwnerShell(page),
    );
    expect(
      actuallyShelled,
      `"셸 없음" 으로 적혀 있는데 셸을 쓴다: ${actuallyShelled.join(', ')}`,
    ).toEqual([]);
  });

  it('셸이 패널을 렌더한다 — 화면마다 붙이지 않는다', () => {
    // 🔒 34개에 각각 붙이면 하나는 반드시 잊는다. 불변식은 "셸이 소유한다" 다.
    const shell = readFileSync(join(process.cwd(), 'components', 'AppShell.tsx'), 'utf8');
    expect(shell).toContain('AssistantPanel');
    // 🔒 문맥을 넘긴다 — 화면별 제안이 그 위에 선다.
    expect(shell).toMatch(/AssistantPanel\s+screenKey=\{active\}/);
  });

  it('매니저 셸은 대화 패널을 다시 올리지 않는다', () => {
    // 🔒 같은 화면에 대화 버튼이 2개 생기면 어느 쪽이 업무를 맡기는지 알 수 없다.
    const shell = readFileSync(join(process.cwd(), 'components', 'AgentOwnerShell.tsx'), 'utf8');
    expect(shell).not.toMatch(/<AssistantPanel/);
    expect(ALL.filter(usesAgentOwnerShell)).toEqual([
      'manager/context/page.tsx',
      'manager/page.tsx',
      'manager/work/page.tsx',
    ]);
  });

  it('분류가 실제로 나뉜다 — 양성 대조', () => {
    // 🔒 셋 다 0건이 아니어야 위 검사들이 공허하지 않다.
    expect(ALL.length).toBeGreaterThan(40);
    expect(ALL.filter(usesAppShell).length).toBeGreaterThan(20);
    expect(ALL.filter(usesStaffShell).length).toBeGreaterThan(0);
    expect(INTENTIONALLY_SHELL_LESS.length).toBeGreaterThan(0);
  });
});
