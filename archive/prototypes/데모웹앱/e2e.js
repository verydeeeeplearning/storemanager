/* 마이파이소 데모 웹앱 — 실브라우저 E2E 검수
 *
 * verify.js 는 스크립트를 Node 에서 평가할 뿐 실제로 그리지는 않는다.
 * 여기서는 Chromium 으로 file:// 을 열어 진짜 렌더되는지, 콘솔이 조용한지,
 * 프리셋을 바꾸면 레이아웃이 실제로 달라지는지를 눈이 아니라 측정으로 확인한다.
 *
 *   node e2e.js              # 두 산출물
 *   node e2e.js 웹버전        # 하나만
 *   node e2e.js --shots      # 주요 화면 스크린샷까지 남긴다
 *
 * 선행: npx playwright install chromium  (최초 1회)
 */
'use strict';
const fs = require('fs');
const path = require('path');

const ROOT = __dirname;
const OUT = path.join(ROOT, 'e2e-결과');
const SHOTS = process.argv.includes('--shots');

/* btnSel/frameSel 은 산출물의 실제 DOM 을 따른다 — 추측하면 '전환이 안 된다'는
   가짜 실패가 난다(실제로 한 번 겪었다). 셀렉터가 안 맞으면 아래 clicked=false 로 드러난다. */
const TARGETS = [
  { key: '웹버전', minScreens: 26,
    btnSel: id => `#psets button[data-pset="${id}"]`, frameSel: '.frame',
    shots: ['W-TODAY', 'W-MARGIN', 'W-SCHED', 'W-ONB1', 'W-ONB5'] },
  { key: '앱버전', minScreens: 41,
    // .device 는 베젤 래퍼라 실제 화면보다 크다 — 선언 해상도와 대조하려면 화면 요소(.scr)를 봐야 한다
    btnSel: id => `#devSeg button[data-d="${id}"]`, frameSel: '#frameWrap .scr',
    shots: ['A-LOGIN', 'A-INTRO', 'A-TODAY', 'A-SHOME', 'A-DONE'] },
];

(async () => {
  /* playwright 는 이 산출물의 의존성이 아니다 — 데모 폴더에 node_modules 를 두지 않으려고
     설치 위치를 밖에서 넘긴다 (캐릭터 build.js 가 NODE_PATH 를 쓰는 것과 같은 관례).
       npm i playwright-core <아무 곳>
       npx playwright install chromium
       NODE_PATH=<그 곳>/node_modules node e2e.js            (PowerShell: $env:NODE_PATH=...) */
  let chromium;
  const tried = [];
  for (const mod of ['playwright', 'playwright-core']) {
    try { ({ chromium } = require(mod)); break; } catch (e) { tried.push(`${mod}: ${e.code || 'ERR'}`); }
  }
  if (!chromium) {
    console.error('playwright 를 찾지 못했다. 설치 후 NODE_PATH 로 위치를 넘길 것.');
    console.error('  npm i playwright-core <설치경로> && npx playwright install chromium');
    console.error('  시도: ' + tried.join(' · '));
    process.exit(2);
  }

  const only = process.argv.find(a => a === '웹버전' || a === '앱버전');
  const list = only ? TARGETS.filter(t => t.key === only) : TARGETS;
  if (SHOTS) fs.mkdirSync(OUT, { recursive: true });

  const browser = await chromium.launch();
  let failed = 0;
  const report = [];

  for (const t of list) {
    const file = path.join(ROOT, t.key, 'index.html');
    const errors = [];
    const warns = [];
    const ctx = await browser.newContext({ viewport: { width: 1600, height: 1000 } });
    const page = await ctx.newPage();

    const consoleErrors = [];
    const pageErrors = [];
    const external = [];
    page.on('console', m => { if (m.type() === 'error') consoleErrors.push(m.text()); });
    page.on('pageerror', e => pageErrors.push(String(e && e.message || e)));
    page.on('request', r => { const u = r.url(); if (!u.startsWith('file:') && !u.startsWith('data:')) external.push(u); });

    await page.goto('file:///' + file.replace(/\\/g, '/'), { waitUntil: 'load' });
    await page.waitForTimeout(400);

    /* 1) 화면 목록이 실제 DOM 으로 그려졌는가 */
    const screens = await page.evaluate(() => (typeof SCREENS !== 'undefined' ? SCREENS.map(s => s.id) : []));
    if (screens.length < t.minScreens) errors.push(`화면 ${screens.length}개 — 기대 ${t.minScreens}개`);

    /* 2) 전 화면 순회 — 해시 라우팅으로 실제 전환하고 렌더 결과를 잰다 */
    const blank = [];
    for (const id of screens) {
      await page.evaluate(h => { location.hash = h; }, id);
      await page.waitForTimeout(35);
      const m = await page.evaluate(() => {
        const el = document.querySelector('.frame') || document.querySelector('#stage') || document.body;
        const t = (el.innerText || '').trim();
        return { len: t.length, w: el.scrollWidth, cw: el.clientWidth,
                 uses: document.querySelectorAll('use[href^="#ast-"]').length };
      });
      if (m.len < 40) blank.push(id);
      if (m.w > m.cw + 2) warns.push(`${id}: 가로 스크롤 (scrollWidth ${m.w} > clientWidth ${m.cw})`);
    }
    if (blank.length) errors.push(`내용이 비어 그려진 화면 ${blank.length}개: ${blank.slice(0, 8).join(' ')}`);

    /* 3) 캐릭터 에셋이 실제로 그려지는가 — <use> 가 스프라이트를 못 찾으면 크기가 0이 된다 */
    const astInfo = await page.evaluate(() => {
      const svgs = [...document.querySelectorAll('svg.ast')];
      const zero = svgs.filter(s => { const r = s.getBoundingClientRect(); return r.width < 2 || r.height < 2; }).length;
      const sprite = document.getElementById('ast-sprite');
      return { count: svgs.length, zero, symbols: sprite ? sprite.querySelectorAll('symbol').length : 0 };
    });
    if (!astInfo.symbols) errors.push('캐릭터 스프라이트(<symbol>)가 DOM 에 없다');
    if (astInfo.count && astInfo.zero) errors.push(`캐릭터 에셋 ${astInfo.zero}/${astInfo.count}개가 0 크기로 렌더 — <use> 참조 실패`);

    /* 4) 프리셋 전환이 실제로 레이아웃을 바꾸는가 */
    const presets = await page.evaluate(() =>
      (typeof PRESETS !== 'undefined' ? PRESETS : (typeof DEVICES !== 'undefined' ? DEVICES : []))
        .map(p => ({ id: p.id, w: p.w, h: p.h })));
    const geo = [];
    for (const p of presets) {
      const clicked = await page.evaluate(sel => {
        const b = document.querySelector(sel); if (!b) return false; b.click(); return true;
      }, t.btnSel(p.id));
      await page.waitForTimeout(110);
      const g = await page.evaluate(sel => {
        const fr = document.querySelector(sel);
        if (!fr) return null;
        const r = fr.getBoundingClientRect();
        // 데모는 큰 프리셋을 scale() 로 줄여 보여주므로, 화면상 크기가 아니라
        // 레이아웃이 실제로 계산된 폭(offsetWidth)을 본다.
        return { w: fr.offsetWidth, h: fr.offsetHeight, sw: Math.round(r.width) };
      }, t.frameSel);
      if (!clicked) errors.push(`프리셋 버튼을 찾지 못함: ${t.btnSel(p.id)}`);
      if (!g) { errors.push(`프레임 요소를 찾지 못함: ${t.frameSel}`); break; }
      geo.push({ id: p.id, want: `${p.w}x${p.h}`, got: `${g.w}x${g.h}`, clicked });
    }
    const distinctGeo = new Set(geo.map(g => g.got)).size;
    if (geo.length && distinctGeo <= 1)
      errors.push(`프리셋 ${geo.length}종을 전환해도 프레임이 그대로다 (${geo[0].got}) — 전환이 동작하지 않는다`);
    // 선언한 해상도와 실제 레이아웃 폭이 일치하는가 (scale 로 보여줘도 계산 폭은 선언값이어야 한다)
    for (const g of geo) if (g.want !== g.got) warns.push(`프리셋 ${g.id}: 선언 ${g.want} ≠ 실제 ${g.got}`);

    /* 5) 네트워크·콘솔 */
    if (external.length) errors.push(`외부 네트워크 요청 ${external.length}건: ${external.slice(0, 3).join(' ')}`);
    if (consoleErrors.length) errors.push(`콘솔 에러 ${consoleErrors.length}건: ${consoleErrors[0]}`);
    if (pageErrors.length) errors.push(`페이지 예외 ${pageErrors.length}건: ${pageErrors[0]}`);

    /* 6) 스크린샷 — 프리셋 루프가 끝난 상태(마지막 프리셋)로 찍히면 대표성이 없다.
       기본 프리셋으로 되돌린 뒤 찍는다. */
    if (SHOTS) {
      if (presets.length) {
        await page.evaluate(sel => { const b = document.querySelector(sel); if (b) b.click(); }, t.btnSel(presets[0].id));
        await page.waitForTimeout(120);
      }
      for (const id of t.shots) {
        if (!screens.includes(id)) continue;
        await page.evaluate(h => { location.hash = h; }, id);
        await page.waitForTimeout(120);
        await page.screenshot({ path: path.join(OUT, `${t.key}-${id}.png`), fullPage: false });
      }
    }

    await ctx.close();

    const ok = errors.length === 0;
    if (!ok) failed++;
    report.push({ target: t.key, ok, screens: screens.length, presets: geo.length, distinctGeo,
      assets: astInfo.count, assetSymbols: astInfo.symbols, external: external.length,
      consoleErrors: consoleErrors.length, pageErrors: pageErrors.length, errors, warns });

    console.log(`\n━━ ${t.key} ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━`);
    console.log(`화면 순회   : ${screens.length}개 (빈 화면 ${blank.length})`);
    console.log(`프리셋 전환 : ${geo.length}종 · 서로 다른 프레임 크기 ${distinctGeo}종`);
    console.log(`캐릭터 에셋 : <symbol> ${astInfo.symbols}종 · 렌더 ${astInfo.count}개 · 0크기 ${astInfo.zero}`);
    console.log(`네트워크    : 외부 요청 ${external.length}건`);
    console.log(`콘솔        : error ${consoleErrors.length} · pageerror ${pageErrors.length}`);
    if (warns.length) { console.log(`\n경고 ${warns.length}건`); warns.slice(0, 6).forEach(w => console.log('  ! ' + w)); }
    if (errors.length) { console.log(`\n실패 ${errors.length}건`); errors.forEach(e => console.log('  ✗ ' + e)); }
    else console.log('\n✓ E2E 통과');
  }

  await browser.close();

  fs.mkdirSync(OUT, { recursive: true });
  fs.writeFileSync(path.join(OUT, 'e2e-report.json'), JSON.stringify(report, null, 2), 'utf8');
  console.log(`\n리포트: ${path.relative(ROOT, path.join(OUT, 'e2e-report.json'))}`);
  if (failed) { console.log(`━━ 결과: ${failed}/${list.length} 산출물 실패`); process.exit(1); }
  console.log(`━━ 결과: ${list.length}/${list.length} 산출물 E2E ALL OK`);
})();
