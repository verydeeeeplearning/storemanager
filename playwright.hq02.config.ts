import { defineConfig } from '@playwright/test';

import live from './playwright.live.config';

/** HQ02 browser contract keeps live reset/auth plus both API and Next web servers. */
export default defineConfig({
  ...live,
  outputDir: '.omx/plan66/hq02-browser/results',
  reporter: [['list'], ['junit', { outputFile: '.omx/plan66/hq02-browser.xml' }]],
  projects: live.projects?.map((project) => project.name === 'live' ? {
    ...project,
    name: 'hq02-browser',
    testDir: './e2e/hq',
    testMatch: /hq02-distribution-inbox\.spec\.ts/,
    dependencies: ['auth'],
  } : project),
});
