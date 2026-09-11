import { defineConfig } from '@playwright/test';
import live from './playwright.live.config';

/** Same real API/Next/reset/auth; only this customer execution flow runs. */
export default defineConfig({
  ...live,
  use: { ...live.use, timezoneId: 'Asia/Seoul', actionTimeout: 15_000 },
  outputDir: '.omx/plan66/hq03-browser/results',
  reporter: [['list'], ['junit', { outputFile: '.omx/plan66/hq03-browser.xml' }]],
  projects: live.projects?.map((project) => project.name === 'live' ? {
    ...project, name: 'hq03-browser', testDir: './e2e/hq',
    testMatch: /hq03-execution\.spec\.ts/, dependencies: ['auth'],
  } : project),
});
