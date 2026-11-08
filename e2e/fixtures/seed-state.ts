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
        // 🔒 시딩 요청마다 새 연결을 쓴다. Playwright 의 API 요청은 같은 워커의 테스트들이
        //    keep-alive 연결을 함께 쓰고, Node 서버는 쉬는 연결을 약 6초 뒤에 닫는다. 그 순간
        //    dev 서버가 바빠 이 요청을 읽지 못하면 서버가 연결을 끊어 `read ECONNRESET` 이 난다
        //    (2026-11-01 재현: 쉬던 연결 재사용 8/8 끊김, Connection: close 0/8).
        //    재시도가 아니므로 서버가 실제로 죽거나 요청을 거부하면 그대로 실패한다
        //    (docs/agents/e2e-control.md 의 'ECONNRESET 을 재시도로 삼키지 마라').
        headers: { Connection: 'close' },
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
