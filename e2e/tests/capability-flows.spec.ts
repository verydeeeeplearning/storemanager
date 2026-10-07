import { expect, test } from '../fixtures/seed-state';

// WP3-B 전환: /labor 는 정적 프로토타입(SurfaceClient)이 아니라 LIVE BFF projection 표면
// (LiveFeatureSurface)이다. E2E mock 환경에는 아직 live BFF seed 배선이 없으므로 projection
// 수치는 단언하지 않는다 — 이 flow 의 센서는 "숫자를 지어내지 않는 honest 표면 + 자동실행·
// 자동제출 금지 guardrail"까지다.
//
// 2026-10-07 (PLAN_70 Phase 2 GS): 이 flow 에 있던 /schedule·/margin·/grants 구간은 구 [surface]
// 키와 함께 걷어냈다(키가 사라져 404). 같은 화면의 새 셸 대응(/ops/schedule, /store/margin,
// /store/grants)은 각자의 spec 이 지킨다. /labor 는 `[surface]` 라이브 화면으로 남는다.
test('노무 critical flow', async ({ page, seedTo }) => {
  await seedTo('capabilities-ready');

  await page.goto('/labor');
  await expect(page.getByText(/신고·지급·법률 확정은 자동화하지 않습니다/)).toBeVisible();
});
