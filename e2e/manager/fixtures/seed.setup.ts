import { mkdirSync } from 'node:fs';

import { expect, test as setup } from '@playwright/test';

import { DEV_ACTOR_ID, DEV_STORE_ID, seedManagerDemo } from '../harness';

const STORAGE_STATE = 'e2e/manager/.auth/owner.json';

/**
 * 매니저 시연 시드 + 점주 세션 + 선택 매장.
 *
 * 🔒 `email` 은 `DEV_ACTOR_ID` 다. 임의 문자열이면 화면의 actor 와 백엔드 dev bypass 의 actor 가
 *    달라진다(`e2e/live/fixtures/auth.setup.ts` 주석 참조).
 * 🔒 매장 쿠키를 시드 매장으로 고정한다. 시드가 마진 원천과 F05 조건을 넣은 매장이 이 매장뿐이다.
 */
setup('시연 시드를 넣고 점주 세션을 발급받는다', async ({ page, baseURL }) => {
  seedManagerDemo();
  const response = await page.context().request.post(`${baseURL}/api/test/session`, {
    data: { email: DEV_ACTOR_ID, secret: process.env.E2E_TEST_SECRET ?? 'local-only', role: 'owner' },
  });
  expect(response.ok(), `세션 발급 실패 (${response.status()})`).toBeTruthy();
  await page.context().addCookies([
    { name: 'storeos_store', value: DEV_STORE_ID, url: baseURL ?? '', httpOnly: true },
  ]);
  mkdirSync('e2e/manager/.auth', { recursive: true });
  await page.context().storageState({ path: STORAGE_STATE });
});
