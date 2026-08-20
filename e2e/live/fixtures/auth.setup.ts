import { mkdirSync } from 'node:fs';

import { expect, test as setup } from '@playwright/test';

const STORAGE_STATE = 'e2e/live/.auth/owner.json';

/**
 * 점주 세션 발급 — `/api/test/session` (PLAN_53 Phase 7).
 *
 * 기본 스위트의 `e2e/fixtures/auth.setup.ts` 와 **같은 endpoint 를 쓰지만 뜻이 다르다.**
 * 저쪽에서 이 세션은 fixture 를 여는 열쇠였다. 여기서는 `STOREOS_API_URL` 이 설정돼 있어
 * fixture 가 꺼져 있고(PLAN_53 Phase 3), 이 세션이 싣는 더미 토큰은 **실 백엔드가 실제로
 * 검증하는 토큰**이다.
 *
 * 🔒 **웹이 발급하는 토큰과 백엔드가 받는 토큰이 같은 값이어야 한다.** 다르면 화면은
 *    로그인된 것처럼 보이는데 모든 요청이 401 이 된다 — `run_local_dev_api.py` 가
 *    "지금까지가 정확히 그 상태였다" 고 적어 둔 그 함정이다. 두 상수의 일치는
 *    `test/unit/test_live_e2e_harness_contract.py` 가 상시 고정한다.
 */

setup('점주 세션을 발급받는다', async ({ page, baseURL }) => {
  const secret = process.env.E2E_TEST_SECRET ?? 'local-only';

  const response = await page.context().request.post(`${baseURL}/api/test/session`, {
    data: { email: 'live-owner@local.test', secret, role: 'owner' },
  });
  expect(
    response.ok(),
    `세션 발급 실패 (${response.status()}) — Next 가 E2E_MOCK=1 로 떴는지 확인하라`,
  ).toBeTruthy();

  mkdirSync('e2e/live/.auth', { recursive: true });
  await page.context().storageState({ path: STORAGE_STATE });
});
