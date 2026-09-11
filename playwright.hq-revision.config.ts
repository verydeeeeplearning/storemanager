import { defineConfig } from '@playwright/test';
import live from './playwright.live.config';

/** Private, fresh storeos_live only. Setup creates accounts/stores, never work data. */
export default defineConfig({
  ...live,
  use: { ...live.use, timezoneId: 'Asia/Seoul', trace: 'on', actionTimeout: 15_000, navigationTimeout: 30_000 },
  outputDir: '.omx/plan66/hq-delivery/verification/browser',
  reporter: [['list'], ['junit', { outputFile: '.omx/plan66/hq-delivery/verification/s1-browser.xml' }]],
  projects: [
    { name: 'hq-reset', testDir: './e2e/live', testMatch: /fixtures\/reset\.setup\.ts/, grep: /.*/ },
    { name: 'hq-revision', testDir: './e2e/hq', testMatch: /hq-revision\.spec\.ts/, dependencies: ['hq-reset'] },
  ],
  grep: /기준 개정·매장 예외·미래 head/,
});
