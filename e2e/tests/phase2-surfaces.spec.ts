import { expect, test } from '../fixtures/seed-state';

// 2026-10-07 (PLAN_70 Phase 2 GS): 구 [surface] 키 16개를 걷어내 이 spec 이 줄었다.
//  - /reviews·/campaigns·/orders 는 새 셸(/store/inquiries, /store/campaigns, /store/inventory)로 옮겼고,
//    /orders 의 '자동발주는 제공하지 않습니다' 단언은 vitest(InventoryBoundaryNote, store/inventory/page)로 옮겼다.
//  - /tax·/agent-ops 는 삭제했다. '이번 달 모델 비용' 칸은 /settings/policy 로 옮겼고 vitest(ModelSpendCard)가 지킨다.
//  - /inquiries·/consent 시험과 ops Run inspector 시험은 화면과 함께 삭제했다.
// 남은 키는 라이브 화면 여섯(/social, /monitoring, /forecast, /location, /franchise + /labor)과 /owner·/hq 다.
test('Phase 2 성장·예측·모니터링 표면', async ({ page, seedTo }) => {
  await seedTo('phase2-ready');
  const surfaces = [
    ['/social', 'SNS 콘텐츠'],
    ['/monitoring', '매장 모니터링'], ['/forecast', '수요·인력 예측'], ['/location', '상권·입지 브리프'],
    ['/franchise', '프랜차이즈 로드맵'],
    ['/hq', '본사 운영 대시보드'],
  ] as const;
  for (const [path, heading] of surfaces) {
    await page.goto(path);
    await expect(page.getByRole('heading', { name: heading })).toBeVisible();
  }
});
