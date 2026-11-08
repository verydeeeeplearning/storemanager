import path from 'node:path';
import { defineConfig } from '@playwright/test';
import base from './playwright.config';

const root = __dirname;
const url = 'http://localhost:33281';
const fixtureEnv = { E2E_MOCK: '1', E2E_TEST_SECRET: 'local-only', E2E_USER_EMAIL: 'e2e@local.test',
  STOREOS_API_URL: 'http://127.0.0.1:33282', STOREOS_HIDE_DEV_INDICATOR: '1' };
Object.assign(process.env, fixtureEnv);

export default defineConfig({
  ...base, workers: 1, retries: 0, reporter: 'list',
  outputDir: path.join(root, 'output/playwright/native-read-model'),
  use: { ...base.use, baseURL: url, trace: 'on', video: 'off' },
  projects: [
    { ...base.projects![1], testDir: path.join(root, 'e2e/fixtures') },
    { ...base.projects![2], testDir: path.join(root, 'e2e/native-read-model') },
  ],
  webServer: [
    { command: 'uv run --no-sync python e2e/native-read-model/readonly_api.py', cwd: root,
      url: 'http://127.0.0.1:33282/health', reuseExistingServer: false },
    { command: 'pnpm dev --port 33281', cwd: root, url,
      reuseExistingServer: false, timeout: 120000, env: fixtureEnv },
  ],
});
