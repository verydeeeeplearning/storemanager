/* 캐릭터 에셋 → 데모 산출물 주입기
 *
 * `design/캐릭터/svg/` 의 승인 시안을 읽어 두 데모 HTML에 인라인 스프라이트로 심는다.
 * 같은 마크를 화면마다 되풀이해 넣으면 gradient id 가 문서에 수십 번 중복되므로,
 * <symbol> 스프라이트로 한 번만 정의하고 <use> 로 참조한다.
 *
 *   node build-assets.js            # 두 산출물에 주입
 *   node build-assets.js --check    # 원본 검증만 (파일을 쓰지 않는다)
 *
 * 원본은 `svg/` 뿐이다 — 데모 안의 스프라이트를 직접 고치지 말고 여기서 다시 생성할 것.
 */
'use strict';
const fs = require('fs');
const path = require('path');

const ROOT = __dirname;
const SVG_ROOT = path.resolve(ROOT, '..', '..', 'design', '캐릭터', 'svg');
const TARGETS = [path.join(ROOT, '웹버전', 'index.html'), path.join(ROOT, '앱버전', 'index.html')];

/* 인벤토리(캐릭터/README.md)의 최소 크기와 용도를 그대로 옮긴다.
 * min 은 장식이 아니라 계약이다 — verify.js 가 이 값으로 렌더 크기를 검사한다.
 *
 * **2026-08-13 안경 개편으로 표정 계열(D·I)의 하한을 다시 쟀다.**
 * 이 값들은 헤드셋 시절 기준이라 '얼굴 실루엣이 버티는가'만 봤는데, 안경이 생기면서
 * **렌즈 구멍 안에 눈이 들어가는가**가 새 병목이 됐다. 실측(1x, e2e-캐릭터.js 렌즈 게이트)으로
 * 렌즈 내부가 60px² 를 넘는 크기를 구해 하한으로 삼는다 — D2 는 32px 에서 21.9px² 였다.
 * 한 파일씩 고치면 또 놓치므로 **계열 단위로 올린다**(D 얼굴 56 · I 상반신 70). */
const ASSETS = [
  { id: 'H1', file: 'H-mascot-logo/H1-sly-face-mark.svg',        min: 32,  use: '브랜드 심볼 · 헤더 · 프로필' },
  { id: 'H2', file: 'H-mascot-logo/H2-glasses-badge.svg',        min: 32,  use: '원형 브랜드 배지 · 아바타' },
  { id: 'H3', file: 'H-mascot-logo/H3-horizontal-lockup.svg',    min: 120, use: '가로형 서비스 로고 락업' },
  { id: 'H4', file: 'H-mascot-logo/H4-mascot-app-icon.svg',      min: 24,  use: '앱 아이콘 · 설치 아이콘' },
  { id: 'D2', file: 'D-kitsch/D2-face-happy.svg',                min: 56,  use: '온보딩 완료 · 등록 성공' },
  { id: 'D3', file: 'D-kitsch/D3-face-worry.svg',                min: 56,  use: '대기 · 보류 안내' },
  { id: 'D4', file: 'D-kitsch/D4-face-sleep.svg',                min: 56,  use: '빈 상태 · 데이터 없음' },
  /* D5 는 전신 포즈라 **아이콘 폭이 얼굴 크기를 과장한다** — 머리가 뷰박스 폭의 34%뿐이라
     73px 로 그리면 얼굴이 25px 밖에 안 되고(D2 는 같은 77px 에서 47px) 렌즈 안쪽이
     27px² 로 뭉개진다. 같은 60px² 기준을 적용하면 112px 이 필요하다.
     최소 크기는 아이콘 폭이 아니라 **그려지는 얼굴 지름**이 정한다. */
  { id: 'D5', file: 'D-kitsch/D5-body-wave.svg',                 min: 112, use: '온보딩 첫 화면' },
  { id: 'I1', file: 'I-comic-expressions/I1-deadpan.svg',        min: 70,  use: '기본 능청 · 완료/처리됨' },
  { id: 'I2', file: 'I-comic-expressions/I2-sideeye-shrug.svg',  min: 70,  use: '예상 가능한 상황 · 가벼운 안내' },
  { id: 'I3', file: 'I-comic-expressions/I3-listening.svg',      min: 70,  use: '문의 접수 · 경청 중' },
  { id: 'I4', file: 'I-comic-expressions/I4-deadpan-thumbsup.svg', min: 70, use: '처리 완료 · 축하 (결정 요구 화면 금지)' },
  { id: 'J1', file: 'J-service-icons/J1-dashboard.svg',          min: 24,  use: '대시보드 · 경영 현황' },
  { id: 'J2', file: 'J-service-icons/J2-inventory.svg',          min: 24,  use: '재고 · 입출고' },
  { id: 'J3', file: 'J-service-icons/J3-schedule.svg',           min: 24,  use: '일정 · 근무 계획' },
  { id: 'J4', file: 'J-service-icons/J4-payroll.svg',            min: 24,  use: '급여 · 정산' },
  { id: 'J5', file: 'J-service-icons/J5-insight.svg',            min: 24,  use: '분석 · 인사이트' },
  { id: 'J6', file: 'J-service-icons/J6-support.svg',            min: 24,  use: '지원 · 상담' },
];

/* 상태 의미색 — 캐릭터에 쓰이면 StatusBadge 규약이 무너진다 (캐릭터/README.md §색) */
const STATUS_COLORS = [/#1d4ed8/i, /#dbeafe/i, /#b45309/i, /#fef3c7/i, /#15803d/i, /#dcfce7/i,
  /#b91c1c/i, /#fee2e2/i, /#6d28d9/i, /#ede9fe/i];

const errors = [];
const parsed = [];

for (const a of ASSETS) {
  const p = path.join(SVG_ROOT, ...a.file.split('/'));
  if (!fs.existsSync(p)) { errors.push(`[누락] ${a.file}`); continue; }
  const raw = fs.readFileSync(p, 'utf8');

  const open = raw.match(/<svg\b([^>]*)>/i);
  if (!open) { errors.push(`[파싱] ${a.file}: <svg> 열림 태그를 찾지 못함`); continue; }
  const attrs = open[1];

  const vb = attrs.match(/viewBox\s*=\s*"([^"]+)"/i);
  if (!vb) errors.push(`[규격] ${a.file}: viewBox 누락 — 크기 제어 불가`);
  if (!/xmlns\s*=/i.test(attrs)) errors.push(`[규격] ${a.file}: xmlns 누락`);
  const label = attrs.match(/aria-label\s*=\s*"([^"]+)"/i);
  if (!label) errors.push(`[규격] ${a.file}: aria-label 누락 — 스크린리더에서 이름 없는 그래픽이 된다`);
  if (!/role\s*=\s*"img"/i.test(attrs)) errors.push(`[규격] ${a.file}: role="img" 누락`);

  const inner = raw.slice(open.index + open[0].length, raw.lastIndexOf('</svg>'));
  if (/<image\b/i.test(inner) || /url\(\s*["']?https?:/i.test(inner))
    errors.push(`[자기완결] ${a.file}: 외부 리소스 참조 — 오프라인에서 빈 칸이 된다`);

  const bad = STATUS_COLORS.filter(re => re.test(inner));
  if (bad.length) errors.push(`[팔레트] ${a.file}: 상태 의미색 사용 (${bad.length}건)`);

  /* 2026-08-13 안경 개편의 계약 — 캐릭터가 보이는 에셋은 안경 림 좌·우 2개를 갖는다.
     헤드셋 좌표를 금지 목록으로만 막으면 좌표를 1단위만 틀어도 빠져나가고, 원본을 통째로
     옛 판으로 되돌리는 경우도 못 잡는다. '없어야 할 것'이 아니라 '있어야 할 것'을 센다.

     이름표만 세면 안 된다 — `rx="0"` 이나 `stroke="none"` 짜리 껍데기에 클래스만 붙여도
     통과해 버린다(실제로 그 우회가 지적됐다). 그래서 **그 자리에 실제로 보이는 타원이
     있는지**를 본다: 태그 종류 · 반지름 · 잉크 스트로크 · 숨김 여부까지 확인한다. */
  const RIM_CLASS = /class\s*=\s*["'][^"']*\bglasses-rim\b[^"']*["']/;
  const rimTags = (inner.match(/<(?:ellipse|circle)\b[^>]*>/gi) || []).filter(t => RIM_CLASS.test(t));
  const strayRims = (inner.match(/<[a-z]+\b[^>]*>/gi) || []).filter(t => RIM_CLASS.test(t)).length - rimTags.length;
  if (strayRims > 0)
    errors.push(`[안경] ${a.file}: glasses-rim 이 ellipse/circle 이 아닌 요소에 ${strayRims}건 — 림은 타원이어야 한다`);
  if (rimTags.length !== 2)
    errors.push(`[안경] ${a.file}: glasses-rim 타원이 ${rimTags.length}개 — 좌·우 렌즈 2개여야 한다`);
  for (const t of rimTags) {
    const num = n => { const m = t.match(new RegExp(`\\b${n}\\s*=\\s*"([-\\d.]+)"`)); return m ? Number(m[1]) : null; };
    const r = num('r');
    const rx = r ?? num('rx');
    const ry = r ?? num('ry');
    const sw = num('stroke-width') ?? 1;
    const stroke = (t.match(/\bstroke\s*=\s*"([^"]+)"/) || [])[1];
    /* 하한 2.0 은 가장 작은 정상 림(J 미니 배지 rx3.1)보다 낮고, 껍데기(rx0)보다는 높다 */
    if (!(rx > 2) || !(ry > 2))
      errors.push(`[안경] ${a.file}: glasses-rim 반지름이 rx=${rx} ry=${ry} — 2 단위 이하는 보이지 않는다`);
    if (stroke !== '#3D2B24')
      errors.push(`[안경] ${a.file}: glasses-rim stroke=${stroke ?? '없음'} — 잉크(#3D2B24)여야 한다`);
    if (!(sw >= 0.8 && sw <= 6))
      errors.push(`[안경] ${a.file}: glasses-rim stroke-width=${sw} — 0.8~6 단위를 벗어났다`);
    if (/\b(?:display\s*:\s*none|visibility\s*:\s*hidden)/i.test(t) || /\bopacity\s*=\s*"0(?:\.0+)?"/.test(t))
      errors.push(`[안경] ${a.file}: glasses-rim 이 숨겨져 있다 — 보이지 않는 림은 림이 아니다`);
  }

  /* 원본 aria-label 은 'MyPieSo …' 로 적혀 있는데 확정 브랜드는 '마이파이소(MyPAISO)'다.
     스크린리더로 읽히는 문자열이라 그대로 두면 데모가 틀린 이름을 말하게 되므로 여기서 정규화한다.
     원본 SVG는 건드리지 않는다 — 에셋 쪽 표기 정정은 별건이다. */
  const norm = (label ? label[1] : a.id).replace(/MyPieSo/gi, '마이파이소');
  parsed.push({ ...a, viewBox: vb ? vb[1] : '0 0 64 64', label: norm, inner: inner.trim() });
}

if (errors.length) {
  console.error(`원본 검증 실패 ${errors.length}건`);
  for (const e of errors) console.error('  ✗ ' + e);
  process.exit(1);
}
console.log(`원본 검증 통과 — 에셋 ${parsed.length}종`);

/* ── 스프라이트 + 헬퍼 생성 ────────────────────────────── */
const sprite =
  `<svg id="ast-sprite" aria-hidden="true" focusable="false" style="position:absolute;width:0;height:0;overflow:hidden">\n` +
  parsed.map(a => `<symbol id="ast-${a.id}" viewBox="${a.viewBox}">${a.inner}</symbol>`).join('\n') +
  `\n</svg>`;

const meta = parsed.map(a => `${a.id}:{min:${a.min},label:${JSON.stringify(a.label)}}`).join(',');

const helper = `
/* ═══ ASSET-BLOCK:START — build-assets.js 생성물 · 직접 수정 금지 ═══
   원본: Application/디자인 에셋/캐릭터/svg/  ·  재생성: node build-assets.js
   ASSET_MIN 은 인벤토리(캐릭터/README.md)의 최소 크기다. 그 아래로 그리면 형태가 무너진다. */
const ASSET_MIN={${meta}};
/* ast(id,size) — 스프라이트 참조. size 가 최소 크기보다 작으면 최소 크기로 올린다. */
function ast(id,size,extra){
  const m=ASSET_MIN[id]; if(!m) return '';
  const s=Math.max(size||m.min,m.min);
  return \`<svg class="ast ast-\${id}" width="\${s}" height="\${s}" role="img" aria-label="\${m.label}"\${extra?' '+extra:''}><use href="#ast-\${id}"/></svg>\`;
}
/* 가로 락업 — 종횡비가 정사각이 아니므로 폭 기준으로 그린다 (최소 120px) */
function astLockup(w){
  const s=Math.max(w||120,ASSET_MIN.H3.min);
  return \`<svg class="ast ast-H3" width="\${s}" height="\${Math.round(s*150/480)}" role="img" aria-label="\${ASSET_MIN.H3.label}"><use href="#ast-H3"/></svg>\`;
}
/* ═══ ASSET-BLOCK:END ═══ */
`.trim();

if (process.argv.includes('--check')) { console.log('--check: 주입 생략'); process.exit(0); }

/* ── 주입 ──────────────────────────────────────────────
 * 앵커: 스프라이트는 <body> 직후, 헬퍼는 첫 <script> 맨 앞.
 * 재실행해도 결과가 같아야 하므로 이전 생성물을 먼저 걷어낸다.
 *
 * 주의: 헬퍼 끝을 '첫 \n}\n' 으로 잡으면 ast() 에서 끊겨 astLockup() 이 남는다.
 * 실제로 그 버그로 재실행마다 astLockup 이 한 벌씩 쌓였다(중복 함수 선언은 문법상
 * 유효해서 아무것도 깨지지 않은 채 파일만 불어난다). 그래서 START/END 마커로 감싼다. */
/* 제거는 앞뒤 개행까지 통째로 먹어야 한다. 삽입할 때 '\n + 블록 + \n' 을 넣는데
 * 제거가 뒤쪽 한 줄만 걷어내면 실행할 때마다 빈 줄이 한 줄씩 쌓인다(실제로 그랬다). */
const SPRITE_RE = /\n*<svg id="ast-sprite"[\s\S]*?<\/svg>\n*/g;
const HELPER_RE = /\n*\/\* ═══ ASSET-BLOCK:START[\s\S]*?ASSET-BLOCK:END ═══ \*\/\n*/g;
/* 마커 도입 이전 판이 남긴 잔재 — 한 번은 이걸로 청소해야 한다 */
const LEGACY_RES = [
  /\/\* ═══ 캐릭터 에셋 — build-assets\.js 생성물[\s\S]*?\n\}\n/g,
  /\/\* 가로 락업 — 종횡비[\s\S]*?\n\}\n/g,
  /^const ASSET_MIN=\{[\s\S]*?\};\n/gm,
];

let wrote = 0;
for (const f of TARGETS) {
  if (!fs.existsSync(f)) { console.error(`  ✗ 대상 없음: ${f}`); process.exitCode = 1; continue; }
  let html = fs.readFileSync(f, 'utf8');

  html = html.replace(SPRITE_RE, '').replace(HELPER_RE, '');
  for (const re of LEGACY_RES) html = html.replace(re, '');

  const bodyAt = html.search(/<body[^>]*>/i);
  if (bodyAt < 0) { console.error(`  ✗ <body> 없음: ${f}`); process.exitCode = 1; continue; }
  const bodyEnd = html.indexOf('>', bodyAt) + 1;
  html = html.slice(0, bodyEnd) + '\n' + sprite + '\n' + html.slice(bodyEnd);

  // 헬퍼는 첫 <script> 본문 맨 앞에 둔다 — 화면 정의가 ast() 를 쓰기 전에 존재해야 한다
  const sc = html.match(/<script(?![^>]*\bsrc=)[^>]*>/i);
  if (!sc) { console.error(`  ✗ <script> 없음: ${f}`); process.exitCode = 1; continue; }
  const scEnd = html.indexOf(sc[0]) + sc[0].length;
  const after = html.slice(scEnd);
  const useStrict = after.match(/^\s*'use strict';/);
  const insertAt = scEnd + (useStrict ? useStrict[0].length : 0);
  html = html.slice(0, insertAt) + '\n' + helper + '\n' + html.slice(insertAt);

  fs.writeFileSync(f, html, 'utf8');
  wrote++;
  console.log(`  ✓ 주입: ${path.relative(ROOT, f)}  (스프라이트 ${(Buffer.byteLength(sprite) / 1024).toFixed(1)}KB)`);
}
console.log(`\n완료 — ${wrote}/${TARGETS.length} 산출물`);
