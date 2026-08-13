/* Graphics/ 3D 히어로 렌더 → 데모에 인라인 (data: URI)
 *
 * `Graphics/**.png` 는 장당 2MB 대라 그대로 넣을 수 없다. 단일 파일 원칙을 지키면서
 * 브랜드 히어로 아트를 실제로 보여주려면 줄여서 넣어야 하는데, 이 프로젝트 트리에는
 * 이미지 라이브러리를 두지 않으므로 **Chromium 의 canvas 로 리샘플**한다
 * (e2e 용으로 이미 깔려 있는 것을 재사용 — 새 의존성을 만들지 않는다).
 *
 *   node build-hero.js            # 리샘플 + 두 산출물에 주입
 *   node build-hero.js --dry      # 크기만 보고 주입하지 않는다
 *
 * NODE_PATH 로 playwright 위치를 넘겨야 한다 (e2e.js 와 동일).
 */
'use strict';
const fs = require('fs');
const path = require('path');

const ROOT = __dirname;
const GFX = path.resolve(ROOT, '..', '..', 'design', '캐릭터', 'Graphics');
const DRY = process.argv.includes('--dry');

/* 어느 렌더를 어디에 쓰는가.
 * 원본 세트: Graphics/Revision-Glasses-No-Headset (안경 · 헤드셋 없음).
 * REVISION-NOTES.md 의 권고대로 R1 을 헤드셋 없는 메인 마스터로, R6 을 그 압축 아이콘으로 쓴다.
 * R2~R5(분석·안내·리포트·기획 장면)는 보조 장면 라이브러리라 데모에는 싣지 않는다 —
 * 쓰이지 않는 렌더를 넣으면 산출물만 무거워진다.
 *
 * 사용 규칙(캐릭터/README.md)상 히어로 아트도 마스코트이므로 감정 전달 지점에만 둔다 —
 * 기능 소개·온보딩 진입처럼 '아직 아무 결정도 요구하지 않는' 자리다. */
const TARGETS = ['웹버전', '앱버전'];
const HEROES = [
  { key: 'welcome',
    file: 'Revision-Glasses-No-Headset/mypieso-glasses-rev1-round-panto-thumbsup.png',
    alt: '마이파이소 파이소 — 안경을 쓰고 엄지를 든 3D 메인 캐릭터',
    width: 560,          // 표시 최대 폭의 2배 (레티나 여유)
    quality: 0.80,
    into: TARGETS },
  /* 앱 아이콘은 앱버전 A-LOGIN 에서만 쓴다. 웹버전에도 실으면 13KB 가 아무 화면에서도
     그려지지 않은 채 남으므로 대상을 좁힌다 — 스프라이트의 미사용 경고와 같은 기준이다. */
  { key: 'icon',
    file: 'Revision-Glasses-No-Headset/mypieso-glasses-rev6-app-icon.png',
    alt: '마이파이소 앱 아이콘 — 안경을 쓴 파이소',
    width: 256,          // 앱 아이콘은 128px 표시가 상한이다
    quality: 0.82,
    into: ['앱버전'] },
];
const BUDGET_KB = 120;   // 산출물당 히어로 data URI 총량 상한

(async () => {
  let chromium;
  for (const m of ['playwright', 'playwright-core']) { try { ({ chromium } = require(m)); break; } catch {} }
  if (!chromium) {
    console.error('playwright 를 찾지 못했다. NODE_PATH 로 설치 위치를 넘길 것 (e2e.js 와 동일).');
    process.exit(2);
  }

  for (const h of HEROES) {
    h.src = path.join(GFX, ...h.file.split('/'));
    if (!fs.existsSync(h.src)) { console.error(`원본 없음: ${h.src}`); process.exit(1); }
    h.rawKB = fs.statSync(h.src).size / 1024;
  }

  const browser = await chromium.launch();
  const page = await browser.newPage();
  for (const h of HEROES) {
    h.dataUri = await page.evaluate(async ({ b64, w, q }) => {
      const img = new Image();
      await new Promise((res, rej) => { img.onload = res; img.onerror = rej; img.src = 'data:image/png;base64,' + b64; });
      const scale = w / img.naturalWidth;
      const c = document.createElement('canvas');
      c.width = w; c.height = Math.round(img.naturalHeight * scale);
      const ctx = c.getContext('2d');
      ctx.imageSmoothingQuality = 'high';
      ctx.drawImage(img, 0, 0, c.width, c.height);
      return c.toDataURL('image/webp', q);
    }, { b64: fs.readFileSync(h.src).toString('base64'), w: h.width, q: h.quality });
    h.outKB = Buffer.byteLength(h.dataUri) / 1024;
    console.log(`${h.key.padEnd(8)} 원본 ${h.rawKB.toFixed(0)}KB → ${h.width}px WebP q${h.quality} → data URI ${h.outKB.toFixed(1)}KB (${(h.outKB / h.rawKB * 100).toFixed(1)}%)`);
  }
  await browser.close();

  for (const key of TARGETS) {
    const kb = HEROES.filter(h => h.into.includes(key)).reduce((s, h) => s + h.outKB, 0);
    console.log(`${key} 합계 ${kb.toFixed(1)}KB / 상한 ${BUDGET_KB}KB`);
    if (kb > BUDGET_KB) console.warn('  ! 상한 초과 — width/quality 를 낮출 것');
  }
  if (DRY) { console.log('--dry: 주입 생략'); return; }

  /* 주입: 스크립트 안 상수로 넣는다.
   * <script type="text/plain"> 에 담고 DOM 에서 읽는 방법도 있지만, 그러면 verify.js 의
   * DOM 스텁에서 빈 문자열이 되어 정적 검사가 히어로를 아예 못 본다. 상수로 두면
   * 정적 검사와 실브라우저가 같은 것을 본다.
   * 제거는 앞뒤 개행까지 먹어야 재실행해도 파일이 안 불어난다. */
  const blockFor = key => {
    const mine = HEROES.filter(h => h.into.includes(key));
    const set = mine.map(h => `${h.key}:{src:${JSON.stringify(h.dataUri)},alt:${JSON.stringify(h.alt)}}`).join(',\n');
    const origin = mine.map(h => `     ${h.key}: ${h.file} (${h.rawKB.toFixed(0)}KB → ${h.outKB.toFixed(1)}KB)`).join('\n');
    return `/* ═══ HERO-BLOCK:START — build-hero.js 생성물 · 직접 수정 금지 ═══
   원본: 디자인 에셋/캐릭터/Graphics/
${origin}
   Chromium canvas 로 WebP 리샘플 · 재생성: node build-hero.js */
const HERO_SET={
${set}};
/* 이전 판의 단일 히어로 상수 — 남은 참조가 있어도 깨지지 않게 유지한다 */
const HERO_SRC=HERO_SET.welcome.src;
const HERO_ALT=HERO_SET.welcome.alt;
/* hero(w) 또는 hero(key,w) — 브랜드 히어로 아트.
   마스코트이므로 감정 전달 지점에만 쓴다(데이터·승인 화면 금지). */
function hero(a,b){
  const k=typeof a==='string'?a:'welcome';
  const w=typeof a==='string'?b:a;
  const h=HERO_SET[k]||HERO_SET.welcome;
  return \`<img class="hero-img" src="\${h.src}" alt="\${h.alt}" width="\${w||240}" style="max-width:100%;height:auto;border-radius:14px">\`;
}
/* heroIcon(s) — 앱 아이콘/아바타. 정사각 렌더라 모서리 라운드를 아이콘 규격으로 준다.
   아이콘을 싣지 않은 산출물(웹버전)에서 부르면 조용히 사라지는 대신 콘솔 error 를 낸다 —
   e2e.js 가 콘솔 error 를 실패로 잡으므로 '아무것도 안 그려지는' 구멍이 검사에 걸린다. */
function heroIcon(s){
  const h=HERO_SET.icon;
  if(!h){ console.error('heroIcon(): 이 산출물에는 icon 히어로가 주입되지 않았다 (build-hero.js HEROES[].into 확인)'); return ''; }
  const n=s||96;
  return \`<img class="hero-img hero-icon" src="\${h.src}" alt="\${h.alt}" width="\${n}" height="\${n}" style="border-radius:22.5%;display:block;margin:0 auto">\`;
}
/* ═══ HERO-BLOCK:END ═══ */`;
  };
  const RE = /\n*\/\* ═══ HERO-BLOCK:START[\s\S]*?HERO-BLOCK:END ═══ \*\/\n*/g;

  let n = 0;
  for (const key of TARGETS) {
    const f = path.join(ROOT, key, 'index.html');
    if (!fs.existsSync(f)) { console.error(`  ✗ 대상 없음: ${key}`); process.exitCode = 1; continue; }
    let html = fs.readFileSync(f, 'utf8').replace(RE, '');
    const sc = html.match(/<script(?![^>]*\bsrc=)[^>]*>/i);
    if (!sc) { console.error(`  ✗ <script> 없음: ${key}`); process.exitCode = 1; continue; }
    /* 앵커: ASSET-BLOCK 이 이미 있으면 그 **뒤**에 붙인다.
       둘 다 'use strict' 직후를 노리면 나중에 돌린 쪽이 위로 올라가, 아무것도 안 고치고
       두 생성기를 다시 돌리기만 해도 블록 순서가 뒤바뀐 diff 가 난다. */
    const assetEnd = html.indexOf('ASSET-BLOCK:END ═══ */');
    let at;
    if (assetEnd >= 0) {
      at = assetEnd + 'ASSET-BLOCK:END ═══ */'.length;
    } else {
      const scEnd = html.indexOf(sc[0]) + sc[0].length;
      const us = html.slice(scEnd).match(/^\s*'use strict';/);
      at = scEnd + (us ? us[0].length : 0);
    }
    html = html.slice(0, at) + '\n' + blockFor(key) + '\n' + html.slice(at);
    fs.writeFileSync(f, html, 'utf8');
    n++;
    console.log(`  ✓ 주입: ${key}/index.html  (${(fs.statSync(f).size / 1024).toFixed(0)}KB)`);
  }
  console.log(`\n완료 — ${n}/2 산출물`);
})();
