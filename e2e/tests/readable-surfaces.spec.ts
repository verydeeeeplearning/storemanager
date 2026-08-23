/**
 * readable-surfaces — **모든 표면의 글자가 배경 위에서 읽히는가** (PLAN_54 C6 Phase 2).
 *
 * 🔴 왜 이 스위트가 따로 생겼나 (실측 2026-08-23). 밝은 배경 위의 밝은 글자는 **어떤
 *    게이트에도 안 걸린다** — 요소는 존재하고, 텍스트도 DOM 에 있고, `toBeVisible()` 도
 *    통과하고, Playwright 는 클릭까지 한다. 근태 정정 화면의 면책 문구가 **1.34:1** 로
 *    있었는데(어두운 프로토타입 셸에서 들고 온 `#f0d2bf`) 타입체크·유닛 911·E2E 89 가
 *    전부 초록이었다.
 *
 * 🔒 **화면을 한 번 여는 것이 전부다.** 상호작용 없이 첫 페인트만 본다 — 그래서 싸고,
 *    표면을 늘리는 비용이 한 줄이다. 상호작용 뒤에만 나타나는 글자(폼·토스트)는 그
 *    흐름을 아는 spec 이 자기 자리에서 잰다(`labor-correction` 이 그 예다).
 *
 * ⚠️ **여기 없는 화면은 검사되지 않는다.** 새 표면을 만들면 이 목록에 한 줄 더한다.
 */
import { measureReadability } from '../fixtures/readable';
import { expect, test } from '../fixtures/seed-state';

const SURFACES = [
  '/login', '/consent',
  '/today', '/ops', '/margin', '/labor', '/schedule', '/staff', '/orders',
  '/ops/schedule', '/ops/attendance', '/ops/tasks', '/ops/checklist-status',
  '/grants', '/inquiries', '/approvals', '/notifications', '/settings',
  '/hq', '/owner', '/agent-ops', '/store-onboarding',
  '/work', '/work/attendance',
] as const;

for (const surface of SURFACES) {
  test(`${surface} 의 글자가 배경 위에서 읽힌다`, async ({ page }) => {
    await page.goto(surface);
    const { checked, unreadable } = await measureReadability(page);
    // 🔒 양성 대조 — 렌더가 실패하면 검사 대상이 0건이고, 그때의 "위반 없음" 은
    //    화면이 아니라 **빈 것**에 대한 진술이다.
    expect(checked, `${surface} 에서 검사할 글자를 못 찾았다`).toBeGreaterThan(5);
    expect(
      unreadable,
      unreadable
        .map((row) => `${row.selector} "${row.text}" ${row.color} on ${row.background} = ${row.ratio}:1`)
        .join(' | '),
    ).toEqual([]);
  });
}
