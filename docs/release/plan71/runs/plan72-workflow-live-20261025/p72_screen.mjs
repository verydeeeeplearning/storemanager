// PLAN_72 Phase 7: read-only screen check of the live workflow on 33392 -> API 33384 (copy DB 55578).
import { createRequire } from 'node:module';
import { mkdirSync, writeFileSync } from 'node:fs';

const require = createRequire('C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/package.json');
const { chromium } = require('@playwright/test');

const OUT = 'C:/Users/aquap/AppData/Local/Temp/claude/C--Users-aquap-Desktop---------/3c7979c6-6818-4eac-a763-ab5adfa93eff/scratchpad/live/screens';
const BASE = 'http://127.0.0.1:33392';
const STORE = '22222222-2222-4222-8222-222222222222';
const WORKFLOW = 'acb1f859-26ca-4a9d-82a4-1e9493969f15';
const NOTICE = 'Decision 판단을 받지 못했거나 확실하지 않아 결과를 확정하지 않았습니다.';
mkdirSync(OUT, { recursive: true });

const browser = await chromium.launch();
const report = { at: new Date().toISOString(), widths: {} };
try {
  for (const width of [375, 1280]) {
    const context = await browser.newContext({ viewport: { width, height: 900 } });
    const page = await context.newPage();
    const writes = [];
    page.on('request', (request) => {
      if (request.method() !== 'GET' && new URL(request.url()).pathname.startsWith('/api/manager')) writes.push(request.url());
    });
    const auth = await page.request.post(`${BASE}/api/test/session`, {
      data: { email: '00000000-0000-4000-8000-0000000000a1', secret: 'local-only' },
    });
    if (!auth.ok()) throw new Error(`local session failed: ${auth.status()}`);
    await context.addCookies([{ name: 'storeos_store', value: STORE, url: BASE }]);
    await page.goto(`${BASE}/store/workflows?workflow_id=${WORKFLOW}`, { waitUntil: 'networkidle', timeout: 120000 });
    const runs = page.getByRole('region', { name: '실행 기록', exact: true });
    try {
      await runs.getByText(NOTICE).first().waitFor({ timeout: 60000 });
    } catch (error) {
      await page.screenshot({ path: `${OUT}/debug-${width}.png`, fullPage: true });
      writeFileSync(`${OUT}/debug-${width}.txt`, await page.locator('body').innerText(), 'utf-8');
      throw error;
    }
    const changes = page.getByRole('region', { name: '최근 변경 내용' });
    const timeline = page.getByRole('list', { name: '단계별 실행 기록' }).first();
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    const result = {
      runs_text: await runs.innerText(),
      timeline_text: await timeline.innerText(),
      changes_text: (await changes.count()) ? await changes.innerText() : null,
      notice_count: await runs.getByText(NOTICE).count(),
      margin_text_present: (await runs.innerText()).includes('마진 설명은'),
      horizontal_overflow_px: overflow,
      writes,
    };
    await runs.screenshot({ path: `${OUT}/runs-${width}.png` });
    if (await changes.count()) await changes.screenshot({ path: `${OUT}/changes-${width}.png` });
    await page.screenshot({ path: `${OUT}/page-${width}.png`, fullPage: true });
    report.widths[width] = result;
    await context.close();
  }
} finally {
  await browser.close();
}
writeFileSync(`${OUT}/../screen-check.json`, JSON.stringify(report, null, 2), 'utf-8');
for (const [width, r] of Object.entries(report.widths)) {
  console.log(JSON.stringify({ width, notice_count: r.notice_count, margin_text_present: r.margin_text_present,
    overflow: r.horizontal_overflow_px, writes: r.writes.length, has_changes: r.changes_text !== null }));
}
