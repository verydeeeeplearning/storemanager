import { expect, test } from '@playwright/test';

import { ROUTE_CONTENT_MARKER, ROUTES, selectDemoStore } from './harness';

/**
 * **내부 어휘가 사용자 표면으로 올라오지 않는다** — 검사 본체.
 *
 * 🔴 **왜 spec 이 아니라 여기인가** (실측 2026-08-30 `e2e:demo`).
 *
 * `05-no-jargon` 이 `ROUTES` 를 전수하는데, 그 목록에 `campaigns` 가 들어오면서
 * (`4836764`, 2026-08-27) 검사가 **자기 뒤의 spec 을 깨뜨리게 됐다**:
 * `/store/campaigns` 를 열면 제품이 곧바로 `캠페인 기회 검토 필요` 케이스를 만들고
 * (설계다 — 추천은 검토 대상이니까), 브리핑은 `_cap_nonurgent` 로 결정 카드를 3개로
 * 자르므로 **시드한 것이 밀려난다.** 그래서 테스트 #52 가 만든 케이스 2건이 테스트
 * #80(`06` 기한 지남)을 빨갛게 만들었다.
 *
 * 🥇 **`06` 의 주석이 이 일을 미리 적어 뒀다** — *"그 확인은 `05-no-jargon` 이 캠페인
 *    라우트를 등재하면 되살아난다 — 다만 그러면 **같은 함정이 그쪽으로 옮겨간다.**"*
 *    등재는 됐고 짝(상태 리셋)은 만들어지지 않았다. 그리고 `e2e:demo` 는 CI 에 없어서
 *    사흘 동안 아무도 몰랐다([[redesign-goes-stale-in-three-suites]]).
 *
 * 🔒 **처방은 라우트를 빼는 것이 아니라 순서를 정하는 것이다.** 검사는 그대로 다 돌되,
 *    상태를 더럽히는 라우트는 **상태에 기대는 spec 들이 끝난 뒤**에 본다. 그래서 본체를
 *    여기 두고 `05`(안전한 라우트)와 `14`(더럽히는 라우트)가 같은 함수를 부른다 —
 *    검사가 둘로 갈라지면 한쪽만 고쳐지고 둘 다 맞아 보인다.
 */

/**
 * 내부 capability 코드 — 사용자에게 아무 의미가 없다.
 *
 * 🔴 **등급 축 3종(`T`·`L`·`R`)이 빠져 있었다**(2026-08-21 실측). 그래서 승인 검토함이
 *    배지에 `R3` 를 그대로 찍고 있었는데도 이 검사가 **구조적으로 통과**했다 — 패턴에
 *    없는 것은 아무리 화면에 떠도 잡히지 않는다.
 *
 * 세 축의 정본: `docs/specs/TECH_SPEC.md` §4.1 —
 * `MutabilityTier(T0~T3)` · `AutonomyLevel(L0~L4)` · `ActionRiskTier(R0~R4)`.
 */
export const INTERNAL_CODE =
  /\b(F\d{2}|MON-\d{2}|PEO-\d{2}|LAB-\d{2}|INT-\d{2}|EXE-\d{2}|GRO-\d{2}|INC-\d{2}|T[0-3]|L[0-4]|R[0-4])\b/;

/**
 * 영문 스네이크 식별자 — `agent_execute` · `store_mgr` · `waiting_approval` …
 *
 * 🔴 **위 패턴이 이것을 못 잡는다**(실측 2026-08-26). 에이전트가 만든 실행 승인이
 *    검토함에 `agent_execute`(대상)와 `store_mgr`(결정 권한)을 **그대로** 찍고 있었는데
 *    스위트 133건이 전부 초록이었다.
 *
 * ⚠️ 이 패턴은 화면에 **새 값이 처음 도달할 때** 발화한다. 번역 맵의 fail-open
 *    (`map[value] ?? value`)이 이 레포 전반의 관용이라, 새 백엔드 값은 언제나 원문으로
 *    한 번 샌다 — 그 첫 순간을 잡는 것이 이 줄의 일이다.
 */
export const SNAKE_IDENTIFIER = /\b[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b/;

/** 화면에 남아 있어도 되는 것 — 근거·추적성의 증거다(`10_UIUX_진단_개선계획` §11.5, 2026-09-15 삭제 · 커밋 `4a171237`). */
const ALLOWED = [
  /delegation-policy:[0-9a-f-]+:v\d+/, // 정책 참조 — 어느 정책이 적용됐는지의 증거
  /sha256:[0-9a-f]+/, // 정책 지문
  /goal:[a-z-]+/, // 목표 ref — 계약 형식
  /decision:[a-z0-9-]+:[a-z0-9-]+/, // 확정 사실 ref
];

export async function visibleText(page: import('@playwright/test').Page): Promise<string> {
  return (await page.locator('body').innerText())
    .split('\n')
    .filter((line) => !ALLOWED.some((allowed) => allowed.test(line)))
    .join('\n');
}

/** 한 라우트에 대한 은어 검사 — `test()` 를 등록한다. */
export function registerJargonTest(name: keyof typeof ROUTES, route: string): void {
  test(`${name} 화면에 내부 capability 코드가 없다`, async ({ page }) => {
    await page.goto(route);

    // 🔒 **매장을 먼저 고정한다** (PLAN_56 Phase 7). 직원·근무표·근태 시드는 시연 매장
    //    한 곳에 붙어 있어서, 기본 매장으로 열면 `/ops/schedule` 이 빈 화면이 된다 —
    //    그리고 그 빈 화면에는 은어가 없으므로 이 검사가 **통과**한다.
    await selectDemoStore(page);
    await page.goto(route);

    // 🔴 **길이가 아니라 내용을 묻는다.** 길이 하한(>80)만 두었을 때, 백엔드를 죽여도
    //    이 검사 4건이 전부 통과했다(뮤테이션 실측) — 셸만으로 하한을 넘겼기 때문이다.
    // 🔴 **아이콘 스프라이트의 `<title>` 이 이 단언을 가로챘다**(실측 2026-08-25).
    //    스프라이트는 셸에 한 번 주입되므로 DOM 순서상 늘 앞이고, 그 안의
    //    `<title>체크리스트</title>` 가 `.first()` 로 잡혀 **항상 hidden** 이었다.
    await expect(
      page.getByText(ROUTE_CONTENT_MARKER[name]).filter({ visible: true }).first(),
      `${route} 가 그려지지 않았다 — 렌더 실패를 "은어 없음" 으로 세지 마라`,
    ).toBeVisible();

    const text = await visibleText(page);
    for (const [pattern, what] of [
      [INTERNAL_CODE, '내부 코드'],
      [SNAKE_IDENTIFIER, '영문 식별자'],
    ] as const) {
      const hit = text.match(pattern);
      expect(hit?.[0] ?? null, `${route} 에 ${what} 노출: ${hit?.[0]}`).toBeNull();
    }
  });
}

/** 화면에 보이는 UUID 원문 — 형식이 곧 판정이라 어휘 목록이 필요 없다. */
export const RAW_UUID = /\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b/g;

/** 한 라우트에 대한 UUID 노출 검사 — `test()` 를 등록한다. */
export function registerUuidTest(name: keyof typeof ROUTES, route: string): void {
  test(`${name} 화면에 UUID 원문이 없다`, async ({ page }) => {
    await page.goto(route);
    await selectDemoStore(page);
    await page.goto(route);
    await expect(
      page.getByText(ROUTE_CONTENT_MARKER[name]).filter({ visible: true }).first(),
      `${route} 가 그려지지 않았다 — 빈 화면에는 UUID 도 없다`,
    ).toBeVisible();

    const text = await visibleText(page);
    const hits = text.match(RAW_UUID);
    expect(
      hits ? Array.from(new Set(hits)) : [],
      `${route} 에 내부 식별자가 그대로 보인다 — 점주에게 아무 뜻이 없는 글자다`,
    ).toEqual([]);
  });
}
