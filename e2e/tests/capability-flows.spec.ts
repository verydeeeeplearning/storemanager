import { expect, test } from '../fixtures/seed-state';

// WP3-B 전환: /schedule·/margin·/grants·/labor는 정적 프로토타입(SurfaceClient)이 아니라
// LIVE BFF projection 표면(LiveFeatureSurface)이다. E2E mock 환경에는 아직 live BFF seed
// 배선이 없으므로 projection 수치는 단언하지 않는다 — 이 flow의 센서는
// "숫자를 지어내지 않는 honest 표면 + 자동실행·자동제출 금지 guardrail"까지다.
test('근무표·마진·지원사업·노무 critical flow', async ({ page, seedTo }) => {
  await seedTo('capabilities-ready');

  await page.goto('/schedule');
  await expect(page.getByRole('heading', { name: 'AI 근무표' })).toBeVisible();
  await expect(
    page.getByText('초안 채택·확정·직원 연락은 별도 승인 계약 없이 실행하지 않습니다.'),
  ).toBeVisible();

  await page.goto('/margin');
  await expect(page.getByRole('heading', { name: '상품 마진 가드' })).toBeVisible();
  // 구 프로토타입 정적 예시 수치가 운영 사실처럼 렌더되면 실패.
  await expect(page.getByText('18.4%')).toHaveCount(0);

  await page.goto('/grants');
  await expect(page.getByRole('heading', { name: '지원사업 매칭' })).toBeVisible();
  // T3 자동 제출 금지(음성 단언) — 외부 제출 버튼은 어떤 상태에서도 없어야 한다.
  await expect(page.getByRole('button', { name: /제출/ })).toHaveCount(0);
  await expect(page.getByText(/외부 제출 버튼은 제공하지 않습니다/)).toBeVisible();

  await page.goto('/labor');
  await expect(page.getByText(/신고·지급·법률 확정은 자동화하지 않습니다/)).toBeVisible();
});
