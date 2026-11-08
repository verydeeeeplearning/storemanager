/** 모든 화면은 공통 운영 셸·직원 셸·로그인 전 화면 중 하나로 분류합니다. */
import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs';
import { join, relative } from 'node:path';

import { describe, expect, it } from 'vitest';

const APP_DIR = join(process.cwd(), 'app');

/** 셸을 쓰지 않는 것이 **옳은** 화면 — 로그인 이전이거나 레일이 방해가 되는 자리. */
const INTENTIONALLY_SHELL_LESS = [
  'page.tsx', // `/` — 진입 리다이렉트
  'consent-terms/page.tsx', // 동의 전문. 레일을 두면 "이미 들어온 것"처럼 읽힌다
  'invite/[token]/page.tsx', // 초대 수락은 로그인 이전이다
  'login/page.tsx',
  'dev/manager-motion/page.tsx', // 개발용 제작 검사. 운영에서는 notFound로 차단합니다.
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
const usesAppShell = (page: string) => APP_SHELL_MARKERS.some((m) => source(page).includes(m))
  || page === 'manager/context/page.tsx' && source(page).includes("from '../../store/page'");
const usesStaffShell = (page: string) => source(page).includes('StaffShell');

describe('매니저 입구가 뜨는 자리', () => {
  it('모든 화면이 셋 중 하나로 분류된다 — 미분류가 0이다', () => {
    // 🔒 이것이 이 파일의 핵심이다. 미분류가 생기면 그 화면은 입구가 있는지 없는지
    //    아무도 모르는 상태가 된다 — v1 이 정확히 그 상태에서 숫자를 적었다.
    const unclassified = ALL.filter(
      (page) =>
        !usesAppShell(page)
        && !usesStaffShell(page)
        && !INTENTIONALLY_SHELL_LESS.includes(page),
    );
    expect(
      unclassified,
      `셸이 없는데 "의도된 부재" 목록에도 없다: ${unclassified.join(', ')}. ` +
        '입구를 넣을지 뺄지 정하고 이 목록에 반영해라.',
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
      (page) => usesAppShell(page) || usesStaffShell(page),
    );
    expect(
      actuallyShelled,
      `"셸 없음" 으로 적혀 있는데 셸을 쓴다: ${actuallyShelled.join(', ')}`,
    ).toEqual([]);
  });

  it('셸이 매니저 입구를 렌더한다 — 화면마다 붙이지 않는다', () => {
    // 🔒 34개에 각각 붙이면 하나는 반드시 잊는다. 불변식은 "셸이 소유한다" 다.
    const shell = readFileSync(join(process.cwd(), 'components', 'AppShell.tsx'), 'utf8');
    expect(shell).toContain('<WorkspaceNavigation');
    expect(shell).toContain('<ManagerPanelScope');
    // 🔒 입구는 매니저 대화를 쓸 수 있는 역할(owner, hq_admin, store_manager)에게만 보인다.
    //    그 판정은 `agent-entry-routing.ts` 의 `showManagerNavigation` 하나다.
    expect(shell).toContain('showManagerNavigation(');
  });

  it('매니저 이용 불가 안내는 공통 메뉴를 유지하고 대화 패널을 열지 않는다', () => {
    const gate = readFileSync(join(process.cwd(), 'app', 'manager', 'shell-gate.tsx'), 'utf8');
    expect(gate).toMatch(/<AppShell[^>]*disableManagerPanel/);
    const shell = readFileSync(join(process.cwd(), 'components', 'AppShell.tsx'), 'utf8');
    // 패널 중지는 역할에 따른 메뉴 표시 판정을 대신하지 않습니다.
    expect(shell).toContain('managerEnabled && !disableManagerPanel');
    expect(shell).toContain('managerEnabled={showManagerNavigation(session?.role)}');
    expect(shell).toContain('<WorkspaceNavigation active={active} managerEnabled={managerEnabled}');
  });

  it('질문 패널이 웹에서 사라졌다 — 되살아나지 않는다', () => {
    const gone = [
      join('components', 'assistant'),
      join('lib', 'assistant-suggestions.ts'),
      join('lib', 'assistant-transport.ts'),
      join('lib', 'assistant-transport.test.ts'),
      join('app', 'api', 'assistant'),
    ];
    const present = gone.filter((path) => existsSync(join(process.cwd(), path)));
    expect(present, `지운 질문 패널 파일이 남아 있다: ${present.join(', ')}`).toEqual([]);

    const shell = readFileSync(join(process.cwd(), 'components', 'AppShell.tsx'), 'utf8');
    expect(shell).not.toMatch(/AssistantPanel|assistant-suggestions|assistant-transport/);
  });

  it('분류가 실제로 나뉜다 — 양성 대조', () => {
    // 🔒 셋 다 0건이 아니어야 위 검사들이 공허하지 않다.
    expect(ALL.length).toBeGreaterThan(40);
    expect(ALL.filter(usesAppShell).length).toBeGreaterThan(20);
    expect(ALL.filter(usesStaffShell).length).toBeGreaterThan(0);
    expect(INTENTIONALLY_SHELL_LESS.length).toBeGreaterThan(0);
  });
});
