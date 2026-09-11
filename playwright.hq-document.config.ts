import { defineConfig } from '@playwright/test';
import live from './playwright.live.config';

export default defineConfig({
  ...live,
  use: { ...live.use, timezoneId: 'Asia/Seoul', actionTimeout: 15000 },
  outputDir: '.omx/plan66/local-continuation-20260911/browser-results',
  reporter: [['list'], ['junit', { outputFile: '.omx/plan66/local-continuation-20260911/browser.xml' }]],
  projects: live.projects?.map((project) => project.name === 'live' ? {
    ...project, name: 'hq-document', testDir: './e2e/hq', testMatch: /hq-document-revision\.spec\.ts/,
    dependencies: ['auth'],
  } : project),
});
