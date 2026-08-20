import { mkdirSync } from 'node:fs';

import { expect, test as setup } from '@playwright/test';

const STORAGE_STATE = 'e2e/demo/.auth/owner.json';

/**
 * 본사 세션 발급 — `/api/test/session` (시연 시나리오 S0).
 *
 * 🔒 **웹이 발급하는 토큰과 백엔드가 받는 토큰이 같은 값이어야 한다.** 다르면 화면은
 *    로그인된 것처럼 보이는데 모든 요청이 401 이 된다. 두 상수의 일치는
 *    `test/unit/test_live_e2e_harness_contract.py` 가 상시 고정한다.
 *
 * 🔒 **`role: 'owner'` 다.** 청솔로9 테넌트의 주인은 가맹 본사이고, 그 역할이
 *    `authz.TENANT_WIDE_ROLES_DEFAULT` 에 들어 있어 12개 매장을 전부 본다.
 *    `store_manager` 로 발급하면 매장 하나만 보이고 S1 의 "12곳 중 3곳" 이 무너진다.
 */

setup('본사 세션을 발급받는다', async ({ page, baseURL }) => {
  const secret = process.env.E2E_TEST_SECRET ?? 'local-only';

  const response = await page.context().request.post(`${baseURL}/api/test/session`, {
    data: { email: 'demo-owner@local.test', secret, role: 'owner' },
  });
  expect(
    response.ok(),
    `세션 발급 실패 (${response.status()}) — Next 가 E2E_MOCK=1 로 떴는지 확인하라`,
  ).toBeTruthy();

  mkdirSync('e2e/demo/.auth', { recursive: true });
  await page.context().storageState({ path: STORAGE_STATE });
});
