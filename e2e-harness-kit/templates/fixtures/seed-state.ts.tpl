/**
 * 상태 시딩 픽스처 — 각 테스트가 '갈래 시작점'에서 출발하도록 상태를 미리 세팅.
 * test_api={{TEST_API}} 에 따라 분기.
 *  - true : 테스트 전용 API({{SEED_ENDPOINT}})로 빠르게 시딩 (권장: 독립성/속도)
 *  - false: UI 주도 setup으로 fallback (느리고 독립성 약함 — SSOT 경고 참조)
 */
import { test as base, expect } from '@playwright/test';

type SeedFixtures = {
  seedTo: (branch: string, payload?: Record<string, unknown>) => Promise<void>;
};

export const test = base.extend<SeedFixtures>({
  seedTo: async ({ request, page }, use) => {
    await use(async (branch, payload = {}) => {
      const TEST_API = {{TEST_API}};
      if (TEST_API) {
        const res = await request.post('{{SEED_ENDPOINT}}', { data: { branch, ...payload } });
        expect(res.ok()).toBeTruthy();
      } else {
        // fallback: UI를 통해 해당 갈래 시작점까지 진행 (느림).
        // 흐름별로 helpers에 구현. 독립성/속도 저하는 e2e/SSOT.md 에 경고로 기록됨.
        throw new Error('seedTo: test_api=false. UI fallback을 helpers에 구현하세요.');
      }
    });
  },
});

export { expect };
