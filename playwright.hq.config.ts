import { defineConfig } from '@playwright/test';
import live from './playwright.live.config';

/** HQ authoring starts from an empty declaration scope, before any legacy API seed. */
export default defineConfig({
  ...live,
  outputDir: '.omx/plan66/hq-browser/results',
  reporter: [['list'], ['junit', { outputFile: '.omx/plan66/hq-browser.xml' }]],
  projects: live.projects?.map((project) => project.name === 'live' ? {
    ...project,
    name: 'hq',
    testDir: './e2e/hq',
    testMatch: /hq-standard-authoring\.spec\.ts/,
  } : project),
});
