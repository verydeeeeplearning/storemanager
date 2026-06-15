import { defineConfig, devices } from '@playwright/test';

/**
 * 생성: e2e-harness-bootstrap-kit (P3 Materialize)
 * placeholder는 harness.config.yaml 값으로 치환됨.
 */
export default defineConfig({
  testDir: './e2e/tests',
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 2 : 0,
  workers: process.env.CI ? 1 : undefined,
  reporter: process.env.CI ? [['github'], ['html', { open: 'never' }]] : 'html',
  use: {
    baseURL: process.env.E2E_BASE_URL ?? '{{BASE_URL}}',
    trace: 'on-first-retry',      // 실패 재시도 시 trace 남김 (healer 데이터)
    screenshot: 'only-on-failure',
    video: 'retain-on-failure',
  },
  projects: [
    // 인증 셋업을 별도 프로젝트로 분리 (storageState 생성)
    { name: 'setup', testMatch: /.*\.setup\.ts/ },
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'], storageState: '{{STORAGE_STATE}}' },
      dependencies: ['setup'],
    },
  ],
  // 로컬에서 앱 자동 기동 (CI는 별도 step에서 기동할 수도 있음)
  webServer: process.env.E2E_NO_SERVER ? undefined : {
    command: '{{DEV_COMMAND}}',
    url: process.env.E2E_BASE_URL ?? '{{BASE_URL}}',
    reuseExistingServer: !process.env.CI,
    timeout: 120_000,
  },
});
