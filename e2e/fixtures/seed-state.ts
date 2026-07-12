/**
 * 상태 시딩 픽스처 — 각 테스트가 '갈래 시작점'에서 독립 출발하도록 상태를 미리 세팅.
 * test_api=true: 테스트 전용 API(/api/test/seed)로 tenant 스코프 상태 시딩.
 *
 * endpoint는 E2E_MOCK=1인 비-production 서버에서만 열리며, 상세 계약은 e2e/SSOT.md §4를 따른다.
 */
import { test as base, expect } from '@playwright/test';

const SEED_ENDPOINT = process.env.E2E_SEED_ENDPOINT ?? '/api/test/seed';

type SeedFixtures = {
  seedTo: (branch: string, payload?: Record<string, unknown>) => Promise<void>;
};

export const test = base.extend<SeedFixtures>({
  seedTo: async ({ request, baseURL, context }, use) => {
    await use(async (branch, payload = {}) => {
      const res = await request.post(`${baseURL}${SEED_ENDPOINT}`, {
        data: { branch, ...payload },
      });
      expect(
        res.ok(),
        `seed 실패: ${res.status()} — /api/test/seed 구현/가드 확인 (branch=${branch})`,
      ).toBeTruthy();
      const url = new URL(baseURL!);
      await context.addCookies([{ name: 'storeos_e2e_branch', value: branch, domain: url.hostname, path: '/' }]);
    });
  },
});

export { expect };
