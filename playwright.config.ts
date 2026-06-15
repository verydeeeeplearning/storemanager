import { defineConfig, devices } from '@playwright/test';

/**
 * 생성: e2e-harness-bootstrap-kit (P3 Materialize) · 대상: 내 가게 매니저
 * 값 출처: harness.config.yaml
 *
 * 프로젝트 구성:
 *  - selftest : 앱 없이도 도는 킷 스모크(공개 데모 앱). webServer/auth 불필요.
 *  - setup    : 인증 storageState 생성(api-token recipe). 앱 필요.
 *  - chromium : 실제 critical-flow 테스트. setup 의존 + storageState 재사용. 앱 필요.
 *
 * 앱이 아직 없으므로 E2E_NO_SERVER=1 로 selftest만 돌리는 것이 기본 검증 경로다.
 */
export default defineConfig({
  testDir: './e2e',
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 2 : 0,
  workers: process.env.CI ? 1 : undefined,
  reporter: process.env.CI ? [['github'], ['html', { open: 'never' }]] : 'html',
  use: {
    baseURL: process.env.E2E_BASE_URL ?? 'http://localhost:3000',
    trace: 'on-first-retry',        // 실패 재시도 시 trace (healer 데이터)
    screenshot: 'only-on-failure',
    video: 'retain-on-failure',
  },
  projects: [
    // 앱 불필요: 킷 골격이 살아있는지 증명하는 스모크. 항상 실행 가능.
    {
      name: 'selftest',
      testDir: './e2e/selftest',
      use: { ...devices['Desktop Chrome'] },
    },
    // 인증 셋업(storageState 생성). 앱 필요.
    {
      name: 'setup',
      testDir: './e2e/fixtures',
      testMatch: /.*\.setup\.ts/,
    },
    // 실제 critical-flow 테스트. 앱 필요.
    {
      name: 'chromium',
      testDir: './e2e/tests',
      use: { ...devices['Desktop Chrome'], storageState: 'e2e/.auth/user.json' },
      dependencies: ['setup'],
    },
  ],
  // 로컬에서 앱 자동 기동. 앱이 없거나 CI에서 별도 기동 시 E2E_NO_SERVER=1.
  webServer: process.env.E2E_NO_SERVER ? undefined : {
    command: 'pnpm dev',
    url: process.env.E2E_BASE_URL ?? 'http://localhost:3000',
    reuseExistingServer: !process.env.CI,
    timeout: 120_000,
  },
});
