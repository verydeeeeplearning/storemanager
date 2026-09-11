import { defineConfig } from '@playwright/test';
import revision from './playwright.hq-revision.config';

export default defineConfig({
  ...revision,
  grep: /진행 중 두 매장 점검을 검토한 새 기준으로 전환/,
  outputDir: '.omx/plan66/hq-delivery/verification/s2-browser',
  reporter: [['list'], ['junit', { outputFile: '.omx/plan66/hq-delivery/verification/s2-browser.xml' }]],
});
