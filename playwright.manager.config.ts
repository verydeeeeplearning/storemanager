import { defineConfig, devices } from '@playwright/test';
import { managerTestConnectionEnv } from './e2e/manager/dsn';

import {
  MANAGER_ADMIN_DSN,
  MANAGER_API_PORT,
  MANAGER_APP_DSN,
  MANAGER_BASE_URL,
  MANAGER_DEMO_BUSINESS_DATE,
  MANAGER_WEB_PORT,
} from './e2e/manager/harness';

/**
 * PLAN68 M1 매니저 접수 E2E — 열린 셸에서 텍스트로 맡기고, 검토하고, 재방문한다.
 *
 * ## 기본 스위트·live 스위트와 왜 분리했나
 *
 * 기본 스위트는 fixture 모드라 셸이 열리지 않는다(`e2e/tests/agent-manager-shell.spec.ts` 는
 * 닫힌 상태만 본다). live 스위트는 `storeos_live` 를 테넌트 단위로 리셋하고, 매니저 허가
 * 플래그를 켜지 않는다. 이 스위트는 `scripts/dev/run_manager_demo.py api` 로 매니저 대화·검토
 * API 를 연 서버를 띄우고, tick 은 spec 이 하위 프로세스로 직접 실행한다.
 *
 * 🔒 `reuseExistingServer: false`, 별도 포트(3120·8120). 이유는 `playwright.live.config.ts` 와
 *    같다. Next 16 은 같은 디렉터리에 dev 서버 두 개를 거부하므로 떠 있는 `pnpm dev` 를
 *    먼저 멈춘다.
 *
 * ## 실행
 *
 *     MANAGER_WAKEUPS_ENABLED=1 MANAGER_SOURCE_EVENTS_ENABLED=1 MANAGER_REASSESSMENT_ENABLED=0 pnpm run e2e:manager
 *
 * 선행 조건: 전용 `storeos_dev_plan68_e2e`가 마이그레이션되고 `seed_local_dev.py`가 실행된 상태.
 * 매니저 시연 시드는 `seed` 프로젝트가 넣는다. 기본 서버는 loopback 55468이다.
 * 다른 포트면 `STOREOS_MANAGER_E2E_APP_DSN`·`STOREOS_MANAGER_E2E_ADMIN_DSN`을 지정하되
 * DB 이름은 그대로 유지한다. 일반 dev/live/qa나 PG pytest DB는 사용하지 않는다.
 * K08-A 재판단은 별도 PG 시험에서 검증한다. 이 브라우저 스위트는 M2 재관찰까지 인수한다.
 *
 * ⚠️ 이 스위트는 CI 에서 돌지 않는다(live 스위트와 같은 결정). 모델은 고정 응답이다.
 */
export default defineConfig({
  testDir: './e2e/manager',
  fullyParallel: false,
  workers: 1,
  forbidOnly: !!process.env.CI,
  // 실 DB 에 메시지를 쌓는 스위트라 재시도가 상태를 두 번 밟는다.
  retries: 0,
  reporter: [['list'], ['html', { outputFolder: 'playwright-report-manager', open: 'never' }]],
  outputDir: 'test-results-manager',
  timeout: 180_000,
  use: {
    baseURL: MANAGER_BASE_URL,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [
    {
      name: 'seed',
      testMatch: /fixtures\/seed\.setup\.ts/,
    },
    {
      name: 'manager',
      testMatch: /tests\/.*\.spec\.ts/,
      use: { ...devices['Desktop Chrome'], storageState: 'e2e/manager/.auth/owner.json' },
      dependencies: ['seed'],
    },
  ],
  webServer: [
    {
      command: 'uv run --frozen --no-sync python e2e/manager/fixtures/start_api.py',
      url: `http://127.0.0.1:${MANAGER_API_PORT}/healthz`,
      reuseExistingServer: false,
      timeout: 120_000,
      stdout: 'pipe',
      stderr: 'pipe',
      env: {
        ...managerTestConnectionEnv(MANAGER_APP_DSN, MANAGER_ADMIN_DSN),
        LOCAL_DEV_API_PORT: String(MANAGER_API_PORT),
        STOREOS_PHONE_HASH_PEPPER: 'local-dev-pepper-at-least-16-chars',
        PYTHONUTF8: '1',
        STOREOS_MANAGER_DEMO_BUSINESS_DATE: MANAGER_DEMO_BUSINESS_DATE,
      },
    },
    {
      // 포트는 인자가 아니라 env 로 넘긴다(`playwright.live.config.ts` 참조).
      command: 'pnpm --dir web run dev',
      url: MANAGER_BASE_URL,
      reuseExistingServer: false,
      timeout: 180_000,
      stdout: 'pipe',
      stderr: 'pipe',
      env: {
        PORT: String(MANAGER_WEB_PORT),
        // 🔒 fixture 를 끈다. 이 값이 없으면 셸이 닫힌 상태로만 보인다.
        STOREOS_API_URL: `http://127.0.0.1:${MANAGER_API_PORT}`,
        E2E_MOCK: '1',
        E2E_TEST_SECRET: 'local-only',
      },
    },
  ],
});
