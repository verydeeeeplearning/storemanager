/**
 * focus-visible — **키보드로 이 앱을 쓸 때 지금 어디 있는지 보이는가** (PLAN_59 Phase 1).
 *
 * 🔴 2026-08-26 디자인 리뷰 실측: 표면 25장의 탭 정거장 **367개 중 204개(55.6%)** 가
 *    WCAG 1.4.11 의 3:1 미만이었다. 원인은 하나 — 포커스 링 색 `#4e8af7` 이 세 자리에
 *    하드코딩돼 있었고 당시 레일 면(`#efe7db`) 위에서 **2.72:1** 이었다. `--focus-ring` 토큰
 *    하나로 204개가 함께 풀렸다.
 *
 * ⚠️ **여기 없는 화면은 검사되지 않는다.** 새 표면을 만들면 이 목록에 한 줄 더한다
 *    (`readable-surfaces.spec.ts` 와 같은 규약).
 */
import { describeStop, measureFocusRings, MIN_FOCUS_CONTRAST } from '../fixtures/focus-ring';
import { expect, test } from '../fixtures/seed-state';
import { contrast } from '../../web/lib/contrast';

/*
  🔒 **정거장 하한을 화면마다 적는다.** 이것이 이 spec 의 양성 대조다 — Tab 이 안 먹었거나
     화면이 로그인으로 튕기면 정거장이 0~2개가 되고, 그때의 "위반 없음" 은 화면이 아니라
     **빈 것에 대한 진술**이다(실제로 만료된 세션으로 25경로를 재며 초록을 받았다).

  ⚠️ **`/login` 만 셸이 없다.** 좌측 레일이 없으므로 정거장이 이메일 칸 + 제출 버튼
     **둘뿐**이고, 그것이 정상이다. 하한을 8로 두면 이 화면이 영원히 빨갛다 —
     그래서 예외를 숨기지 않고 **여기 등재**한다([[register-gaps-as-sensors]]).
     로그인에 조작이 늘면 이 숫자가 낡으므로 그때 함께 고친다.
*/
const SURFACES = [
  { path: '/login', minStops: 2 },
  { path: '/today', minStops: 8 },
  { path: '/notifications', minStops: 8 },
  { path: '/notifications/approvals', minStops: 8 },
  { path: '/ops', minStops: 8 },
  { path: '/ops/schedule', minStops: 8 },
  { path: '/ops/attendance', minStops: 8 },
  { path: '/ops/tasks', minStops: 8 },
  { path: '/ops/checklist-status', minStops: 8 },
  { path: '/store', minStops: 8 },
  { path: '/store/margin', minStops: 8 },
  { path: '/store/inventory', minStops: 8 },
  { path: '/store/grants', minStops: 8 },
  { path: '/onboarding', minStops: 8 },
  { path: '/settings', minStops: 8 },
  { path: '/settings/members', minStops: 8 },
  { path: '/settings/policy', minStops: 8 },
  { path: '/settings/stores', minStops: 8 },
] as const;

for (const { path: surface, minStops } of SURFACES) {
  test(`${surface} 의 포커스가 배경 위에서 보인다`, async ({ page }) => {
    await page.goto(surface);
    const { checked, stops, invisible } = await measureFocusRings(page);

    expect(checked, `${surface} 에서 탭 정거장이 ${checked}개다 — 렌더 실패이거나 리디렉트다`)
      .toBeGreaterThanOrEqual(minStops);

    expect(
      invisible.map(describeStop),
      `${surface}: ${invisible.length}/${checked} 정거장에서 포커스가 ${MIN_FOCUS_CONTRAST}:1 미만이다`,
    ).toEqual([]);

    /*
      🔒 **표시가 "있다" 만으로는 부족하다.** 링이 아니라 `box-shadow` 로만 표시하거나
         `outline: none` 으로 끄고 테두리 색만 바꾸는 자리가 있었다(`.asst-input`).
         그런 자리는 위 검사에서 `ratio === null` 로 잡히므로 여기서 따로 세어 둔다.
    */
    const ringless = stops.filter((s) => s.ratio === null);
    expect(ringless.map(describeStop), `${surface} 에 포커스 표시가 없는 정거장`).toEqual([]);
  });
}

test('공통 작업 공간을 포함한 여섯 바탕에서 포커스 대비를 유지한다', async ({ page }) => {
  /*
    🔒 이 검사가 지키는 사실: `--focus-ring` 값은 **링이 실제로 놓이는 면 전부**에 대해
       골랐다(2026-09-14 팔레트 되돌림 뒤 재측정 최소 7.40:1). 새 틴트 배경이 생기면 그 계산이 낡는다 — 여기서 먼저 빨개져야
       "그 면에서도 3:1 을 넘는가" 를 다시 묻게 된다.
    ⚠️ 목록을 늘릴 때는 반드시 그 면에 대한 대비를 계산해 보고 늘려라.
  */
  const KNOWN_SURFACES = new Set([
    'rgb(255, 255, 255)',  // --panel
    'rgb(251, 251, 252)',  // --paper
    'rgb(238, 240, 243)',  // --rail-bg
    'rgb(254, 226, 226)',  // --st-error-bg (긴급 카드)
    'rgb(251, 239, 233)',  // --brand-bg
    'rgb(243, 244, 246)',  // --st-sys-bg: shared workspace canvas
  ]);

  const seen = new Set<string>();
  for (const surface of ['/today', '/ops', '/store', '/settings/policy', '/onboarding']) {
    await page.goto(surface);
    const tokens = await page.evaluate(() => {
      const style = getComputedStyle(document.documentElement);
      return { ring: style.getPropertyValue('--focus-ring').trim(), canvas: style.getPropertyValue('--st-sys-bg').trim() };
    });
    expect(contrast(tokens.ring, tokens.canvas)).toBeGreaterThanOrEqual(MIN_FOCUS_CONTRAST);
    const { checked, stops } = await measureFocusRings(page);
    expect(checked, `${surface} 에서 탭 정거장을 못 찾았다`).toBeGreaterThan(2);
    for (const stop of stops) seen.add(stop.surfaceRgb);
  }
  expect(seen.size, '잰 면이 없다 — 위 순회가 비었다').toBeGreaterThan(1);
  expect(
    [...seen].filter((rgb) => !KNOWN_SURFACES.has(rgb)),
    '새 면 위에 포커스 링이 놓인다 — 그 면에 대한 대비를 재고 목록에 등재하라',
  ).toEqual([]);
});
