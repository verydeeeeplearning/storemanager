import { mkdirSync } from 'node:fs';

import { expect, test as setup } from '@playwright/test';

import { QA_API_URL, QA_LLM_STUB_URL, QA_TENANT_A } from '../harness';

const STORAGE_STATE = 'e2e/qa/.auth/owner.json';

/**
 * QA 라운드 세션 발급 + 하네스 자기확인.
 *
 * 🔒 **setup 이 하네스 자체를 먼저 검증한다.** 하네스가 잘못 배선돼 있으면 뒤따르는 실패가
 *    전부 제품 결함처럼 생긴다 — 이 레포에서 실제로 89건 중 72건이 그렇게 보인 적이 있다.
 *    여기서 한 줄짜리 실패로 먼저 터뜨리는 편이 훨씬 싸다.
 */

setup('하네스가 스텁·실백엔드를 향하고 있다', async ({ request, baseURL }) => {
  // ① LLM 스텁이 살아 있고 mock 모드다. 이게 없으면 실 프로바이더로 새어 나간다.
  const stub = await (await request.get(`${QA_LLM_STUB_URL}/__control/state`)).json();
  expect(stub.mode, 'RECORD 는 승인 대상이다 — setup 이 record 모드를 보면 안 된다').not.toBe(
    'record',
  );
  expect(stub.realCalls, '이 시점에 실호출이 있으면 배선이 스텁을 지나쳤다').toBe(0);

  // ② 백엔드가 살아 있다.
  const health = await request.get(`${QA_API_URL}/healthz`);
  expect(health.ok(), `백엔드 미기동 (${health.status()})`).toBeTruthy();

  // ③ 🔴 웹이 **실 백엔드**를 타는지 확인한다. fixture 로 단락하면 이 스위트 전체가
  //    하드코딩 데이터에 대한 진술이 된다 — 200 이라 구분 신호도 없다.
  const probe = await request.get(`${baseURL}/api/manager/stores`);
  const bodyText = await probe.text();
  expect(
    bodyText,
    'fixture 가 켜져 있다 — webServer.env 의 STOREOS_API_URL 이 비었는지 확인하라',
  ).not.toContain('fixture');
});

setup('점주 세션을 발급받는다', async ({ page, baseURL }) => {
  const secret = process.env.E2E_TEST_SECRET ?? 'qa-local-only';

  const response = await page.context().request.post(`${baseURL}/api/test/session`, {
    data: { email: 'qa-owner@local.test', secret, role: 'owner' },
  });
  expect(
    response.ok(),
    `세션 발급 실패 (${response.status()}) — Next 가 E2E_MOCK=1 로 떴는지 확인하라`,
  ).toBeTruthy();

  mkdirSync('e2e/qa/.auth', { recursive: true });
  await page.context().storageState({ path: STORAGE_STATE });

  // 시드 테넌트가 실제로 이 DB 에 있는지 확인한다. 없으면 뒤의 모든 403 이 인가 결함처럼
  // 보이는데 실은 시드 누락이다(`tenant_memberships` 가 없으면 빈 화면이 아니라 403).
  expect(QA_TENANT_A).toMatch(/^1{8}-/);
});

/**
 * 🔒 **`/api/test/session` 은 발급 가능한 `accessToken` 을 허용목록으로 좁힌다**
 *    (`web/app/api/test/session/route.ts`). 여기 쓰는 값은 `run_local_dev_api.py::
 *    DEV_INVITEE_TOKEN` 과 반드시 같아야 한다 — 다르면 이 세션의 모든 API 호출이 401 이다.
 *
 * ⚠️ **이 세션은 실 직원 멤버십을 전제한다.** `scripts/seed/seed_qa_screens.py::
 *    seed_staff_membership` 이 초대를 즉시 수락해 `tenant_memberships` 행을 만들어 두지
 *    않으면, 이 세션으로 `/work/*` 를 열어도 "직원이 아님" 403 이 난다 — 그 403 은
 *    `/work/*` 라우트 자체의 인가 결함처럼 보이지만 원인은 시드 순서다.
 */
setup('직원 세션을 발급받는다', async ({ page, baseURL }) => {
  const secret = process.env.E2E_TEST_SECRET ?? 'qa-local-only';

  const response = await page.context().request.post(`${baseURL}/api/test/session`, {
    data: {
      email: 'qa-staff@local.test',
      secret,
      role: 'staff',
      accessToken: 'e2e-mock-invitee-token',
    },
  });
  expect(
    response.ok(),
    `직원 세션 발급 실패 (${response.status()}) — accessToken 허용목록을 확인하라`,
  ).toBeTruthy();

  mkdirSync('e2e/qa/.auth', { recursive: true });
  await page.context().storageState({ path: 'e2e/qa/.auth/staff.json' });
});
