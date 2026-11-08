import { defineConfig, devices } from '@playwright/test';

/** Browser HTTP fixtures only. Reuses an explicitly selected dev server; never starts or seeds it. */
export default defineConfig({
  testDir: './e2e/workflow-studio', fullyParallel: false, workers: 1, retries: 0, timeout: 90_000,
  reporter: [['list'], ['json', { outputFile: 'output/playwright/workflow-studio/results.json' }]],
  outputDir: 'output/playwright/workflow-studio',
  use: { ...devices['Desktop Chrome'], baseURL: process.env.E2E_WORKFLOW_BASE_URL ?? 'http://127.0.0.1:33381',
    trace: 'retain-on-failure', screenshot: 'only-on-failure' },
});
