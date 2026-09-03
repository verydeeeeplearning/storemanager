/**
 * 화면 한 장을 그림으로 남긴다 — **사람 눈으로 볼 것**.
 *
 * 🔴 `toBeVisible()` 은 대비를 보지 않고, 자른 레이아웃도 통과하고, 트랙에서 잘려 나간
 *    행도 DOM 에는 남아 있다. 이 레포는 그 셋을 전부 겪었다. 구조 센서를 다 통과한
 *    화면이 **사람 눈에만 이상한** 상태가 실재한다.
 *
 * 사용 (🔴 **경로는 앞 슬래시 없이** 준다):
 *   node scripts/dev/capture_surface.mjs notifications/approvals out.png [width] [height]
 *
 * ⚠️ 로컬 dev 서버(:3000)와 `E2E_MOCK=1` 세션 발급 경로를 전제한다 —
 *    AGENTS.md §D 로 띄운 화면(실 DB)을 그대로 찍는다.
 */
import { chromium } from '@playwright/test';

const [route = 'today', out = 'surface.png', width = '1440', height = '2200'] =
  process.argv.slice(2);
const BASE = process.env.CAPTURE_BASE_URL ?? 'http://localhost:3000';

/*
  🔴 **Git Bash 가 앞 슬래시 붙은 인자를 윈도우 경로로 바꾼다**(실측) —
     `/notifications` 를 주면 `C:/Program Files/Git/notifications` 가 넘어온다.

  ⚠️ 처음엔 "마지막 조각만 남기기" 로 되받아쳤는데, 그것이 **`/notifications/approvals`
     를 `/approvals` 로 조용히 줄였다.** 그런데 `/approvals` 도 실재하는 화면(구 셸)이라
     **엉뚱한 페이지가 정상으로 찍혔다** — 잘못된 그림을 보고 판단할 뻔했다
     (`[[existence-check-is-not-correctness]]`).

  🔒 그래서 고치지 않고 **거절한다.** 절대 경로처럼 생긴 인자는 오류다.
*/
if (/^[A-Za-z]:[\\/]|^\\\\/.test(route)) {
  throw new Error(
    `경로가 아니라 파일 시스템 경로가 넘어왔다: ${route}\n`
      + '  Git Bash 가 앞 슬래시를 변환한 것이다 — 앞 슬래시 없이 주면 된다.\n'
      + `  예: node scripts/dev/capture_surface.mjs notifications/approvals ${out}`,
  );
}
const path = '/' + String(route).replace(/^\/+/, '');

const browser = await chromium.launch();
const context = await browser.newContext({
  viewport: { width: Number(width), height: Number(height) },
});
const page = await context.newPage();

const session = await context.request.post(`${BASE}/api/test/session`, {
  data: {
    email: 'demo-owner@local.test',
    secret: process.env.E2E_TEST_SECRET ?? 'local-only',
    role: 'owner',
  },
});
if (!session.ok()) {
  throw new Error(`세션 발급 실패 (${session.status()}) — Next 가 E2E_MOCK=1 로 떠 있는지 확인하라`);
}

await page.goto(`${BASE}${path}`, { waitUntil: 'networkidle' });
// 🔒 실제로 그 화면에 도달했는지 확인한다 — 로그인으로 튕기면 빈 껍데기를 찍게 된다.
const landed = new URL(page.url()).pathname;
if (landed !== path) throw new Error(`${path} 로 못 갔다 — 지금 ${landed}`);

await page.screenshot({ path: out, fullPage: true });
console.log(`${path} → ${out}`);
await browser.close();
