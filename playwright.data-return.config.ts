import { defineConfig } from '@playwright/test';
import live from './playwright.live.config';

export default defineConfig({
  ...live, use: { ...live.use, timezoneId: 'Asia/Seoul', actionTimeout: 15000 },
  outputDir: '.omx/plan66/local-continuation-20260911/data-return-results',
  projects: live.projects?.map((project) => project.name === 'live' ? {
    ...project, name: 'data-return', testDir: './e2e/hq', testMatch: /data-return(?:-replacement)?\.spec\.ts/,
    dependencies: ['auth'],
  } : project),
});
