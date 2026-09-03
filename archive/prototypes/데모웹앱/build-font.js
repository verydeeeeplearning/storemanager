/* 마이파이소 데모 웹앱 — Pretendard 서브셋 폰트 주입
 *
 * 이 산출물의 계약은 **외부 의존 0** 이다. 그래서 CDN `@import` 나 `<link>` 는 쓸 수 없고
 * (verify.js 가 [의존] 으로 잡는다), 폰트는 `data:` URI 로 문서 안에 들어가야 한다.
 *
 * 그런데 Pretendard Variable 전체는 2.0MB 다 — base64 로 2.7MB. 산출물이 395KB 인데
 * 폰트가 본문의 7배가 되는 건 데모로서 말이 안 된다.
 * 그래서 **이 문서가 실제로 쓰는 글자만** 남긴 서브셋을 만든다.
 *
 * 글자 수집은 소스 전체에서 한다(런타임에 조합되는 문자열도 결국 소스의 조각이므로 상위집합이다).
 * 다만 상위집합이라고 완전하지는 않다 — 사용자가 입력창에 무엇을 칠지는 알 수 없다.
 * 그래서 `font-family` 에 **시스템 폰트 폴백을 남긴다.** 서브셋에 없는 글자는 조용히
 * 시스템 폰트로 그려지고, 적어도 두부(□)가 되지는 않는다.
 *   → 폰트를 서브셋하면서 폴백을 지우는 것이 이 작업의 유일한 치명적 실수다.
 *
 *   node build-font.js            # 드라이런(기본) — 아무것도 쓰지 않는다
 *   node build-font.js --check    # 원본 폰트·수집 글자 검증만
 *   node build-font.js --chars    # 수집된 글자를 계열별로 출력
 *   node build-font.js --write    # 실제 주입
 *   node build-font.js --write --target 웹버전/index.html
 *
 * 쓰는 일은 --write 를 명시할 때만 일어난다 — 기본값이 원본이면 손이 미끄러졌을 때
 * 남의 작업 파일을 덮는다(build-icons.js 와 같은 규약).
 */
'use strict';
const fs = require('fs');
const path = require('path');
const os = require('os');
const { execFileSync } = require('child_process');
const crypto = require('crypto');

const ROOT = __dirname;
const ARGV = process.argv.slice(2);
const has = n => ARGV.includes(`--${n}`);
const optOf = n => {
  const i = ARGV.indexOf(`--${n}`);
  if (i >= 0 && ARGV[i + 1] && !ARGV[i + 1].startsWith('--')) return ARGV[i + 1];
  const eq = ARGV.find(a => a.startsWith(`--${n}=`));
  return eq ? eq.slice(n.length + 3) : null;
};

const TARGET = path.resolve(ROOT, optOf('target') || path.join('앱버전', 'index.html'));
const SRC_FONT = 'C:/devProject/HardwareCircuitEdu_US_Dev/node_modules/pretendard/dist/web/variable/woff2/PretendardVariable.woff2';

const MARK_START = '/* ═══ FONT-BLOCK:START — build-font.js 생성물 · 직접 수정 금지 ═══';
const MARK_END = '/* ═══ FONT-BLOCK:END ═══ */';

/* 서브셋에 반드시 포함할 안전망.
   본문에 지금 안 보여도 데이터가 조금만 바뀌면 즉시 필요해지는 것들이다 —
   숫자·영문 대소문자·기본 문장부호가 빠지면 표 하나 고치는 순간 글자가 시스템 폰트로 튄다. */
const SAFETY =
  '0123456789' +
  'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz' +
  ' !"#$%&\'()*+,-./:;<=>?@[\\]^_`{|}~' +
  '·—–…‘’“”「」『』〈〉《》【】·※→←↑↓⇄±×÷≤≥≠∼℃％￦€$¥' +
  '가나다라마바사아자차카타파하';   /* 자주 쓰이는 음절 최소 보루 */

function collectChars(html) {
  /* 글자가 아닌 덩어리는 먼저 걷어낸다 — 스프라이트 path 데이터와 base64 는
     세어 봐야 서브셋만 부풀린다(그리고 base64 는 A-Za-z0-9 라 어차피 안전망에 있다). */
  const t = html
    .replace(/<svg id="ast-sprite"[\s\S]*?<\/svg>/g, '')
    .replace(/data:[a-z/+;-]*base64,[A-Za-z0-9+/=]+/g, '')
    .replace(/\sd="[^"]*"/g, '');
  return new Set([...t, ...SAFETY]);
}

function classify(chars) {
  const a = [...chars];
  return {
    total: a.length,
    hangul: a.filter(c => /[가-힣ㄱ-ㅎㅏ-ㅣ]/.test(c)).length,
    latin: a.filter(c => /[A-Za-z0-9]/.test(c)).length,
    etc: a.filter(c => !/[가-힣ㄱ-ㅎㅏ-ㅣA-Za-z0-9]/.test(c)).length,
  };
}

function subsetFont(chars) {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'pretendard-'));
  const txt = path.join(tmp, 'chars.txt');
  const out = path.join(tmp, 'subset.woff2');
  /* 이모지·서로게이트는 Pretendard 에 없으므로 넘기지 않는다 — 넘겨도 무시되지만
     "요청한 글자가 빠졌다"는 경고가 섞여 진짜 문제를 가린다. */
  const keep = [...chars].filter(c => {
    const cp = c.codePointAt(0);
    return cp >= 0x20 && cp <= 0xFFFF && !(cp >= 0xD800 && cp <= 0xDFFF);
  });
  fs.writeFileSync(txt, keep.join(''), 'utf8');
  /* 가변축(wght 100~900)은 **유지한다.** 단일 굵기로 인스턴스하면 54KB 까지 줄지만
     이 데모는 400/600/700/800 을 쓰므로 굵기가 통째로 사라지거나 브라우저 합성(가짜 볼드)이 된다.
     한글은 합성 볼드가 특히 지저분하다.
     레이아웃 피처는 kern/liga 만 남긴다 — 전체(*) 대비 169KB → 143KB 이고,
     나머지 피처는 이 문서가 쓰지 않는다(세로쓰기·구식 숫자 따위). */
  execFileSync('python', ['-m', 'fontTools.subset', SRC_FONT,
    `--text-file=${txt}`, `--output-file=${out}`, '--flavor=woff2',
    '--layout-features=kern,liga', '--no-hinting', '--desubroutinize',
    '--drop-tables+=DSIG', '--name-IDs=*', '--recalc-bounds',
  ], { stdio: ['ignore', 'pipe', 'pipe'], encoding: 'utf8' });
  const buf = fs.readFileSync(out);

  /* **요청한 글자 수를 결과라고 보고하면 안 된다.**
     서브셋은 '원본에 있는 글자'만 남길 수 있으므로, 원본에 없는 글자는 조용히 빠진다.
     실제로 웹버전의 `生`(U+751F)이 그렇게 빠져 한 셀 안에서 글꼴이 갈렸는데,
     생성기는 "723자 넣었다"고 보고하고 있었다 — 숫자가 사실과 달랐다.
     그래서 산출물의 cmap 을 되읽어 **요청 − 임베드** 를 실제로 센다. */
  const cmapTxt = execFileSync('python', ['-c',
    'import sys;from fontTools.ttLib import TTFont;f=TTFont(sys.argv[1]);' +
    's=set();\nfor t in f["cmap"].tables: s|=set(t.cmap.keys())\n' +
    'sys.stdout.write("".join(chr(c) for c in sorted(s)))',
    out], { encoding: 'utf8', env: { ...process.env, PYTHONIOENCODING: 'utf-8' } });
  const cmap = new Set(cmapTxt);
  const dropped = keep.filter(c => !cmap.has(c));
  fs.rmSync(tmp, { recursive: true, force: true });
  return { buf, kept: keep.length, embedded: cmap.size, dropped };
}

/* 주입 블록. font-family 에 시스템 폴백을 **반드시** 남긴다(위 주석 참조).
   variable 폰트라 font-weight 는 100~900 연속으로 받는다 — 굵기별 파일을 따로 넣을 필요가 없다. */
function blockOf(b64, meta) {
  return `${MARK_START}
   원본: pretendard/dist/web/variable/woff2/PretendardVariable.woff2 (2.0MB)
   이 문서가 쓰는 글자 ${meta.kept}자 요청 → 실제 임베드 ${meta.embedded}자 · 서브셋 ${meta.kb}KB · 재생성: node build-font.js --write
   폴백을 지우지 말 것 — 서브셋에 없는 글자(사용자 입력 등)가 두부로 깨진다. */
@font-face{
  font-family:'Pretendard';
  src:url(data:font/woff2;base64,${b64}) format('woff2');
  font-weight:100 900;
  font-style:normal;
  font-display:swap;
}
:root{--font-sans:'Pretendard',-apple-system,BlinkMacSystemFont,"Segoe UI","Apple SD Gothic Neo","Malgun Gothic","Noto Sans KR",sans-serif}
${MARK_END}`;
}

function inject(html, block) {
  const s = html.indexOf(MARK_START);
  if (s >= 0) {
    const e = html.indexOf(MARK_END, s);
    if (e < 0) throw new Error('FONT-BLOCK 시작만 있고 끝이 없다 — 파일이 손상됐다');
    /* 제거와 삽입의 개행을 대칭으로 맞춘다. 비대칭이면 재실행마다 빈 줄이 한 줄씩 늘어
       크기만 보는 멱등성 확인을 통과하면서 파일이 조금씩 자란다(build-assets.js 가 겪은 버그). */
    return html.slice(0, s) + block + html.slice(e + MARK_END.length);
  }
  /* 처음 넣을 때는 <style> 바로 뒤에 — 뒤따르는 규칙이 var(--font-sans) 를 쓸 수 있어야 한다 */
  const i = html.indexOf('<style>');
  if (i < 0) throw new Error('<style> 을 찾지 못했다');
  const at = i + '<style>'.length;
  return html.slice(0, at) + '\n' + block + '\n' + html.slice(at);
}

/* ── 실행 ─────────────────────────────────────────────────────────────── */
if (!fs.existsSync(SRC_FONT)) {
  console.error('원본 폰트를 찾지 못했다: ' + SRC_FONT);
  process.exit(2);
}
if (!fs.existsSync(TARGET)) { console.error('대상이 없다: ' + TARGET); process.exit(2); }

const html = fs.readFileSync(TARGET, 'utf8');
const chars = collectChars(html);
const cls = classify(chars);

console.log(`대상: ${path.relative(ROOT, TARGET)}`);
console.log(`수집 글자 ${cls.total}자 — 한글 ${cls.hangul} · 영숫자 ${cls.latin} · 기타 ${cls.etc}`);

if (has('chars')) {
  const a = [...chars].sort();
  console.log('\n' + a.join(''));
  process.exit(0);
}

const { buf, kept, embedded, dropped } = subsetFont(chars);
const b64 = buf.toString('base64');
const meta = { kept, embedded, kb: (buf.length / 1024).toFixed(1) };
console.log(`서브셋 ${meta.kb}KB (원본 2009.5KB · ${(buf.length / 2057688 * 100).toFixed(1)}%) · base64 ${(b64.length / 1024).toFixed(1)}KB`);
console.log(`요청 ${kept}자 → 실제 임베드 ${embedded}자`);
/* 원본 폰트에 없어서 빠진 글자. 이모지·기하문자는 애초에 Pretendard 밖이라 정상이고,
   한글·한자·영숫자가 빠졌다면 그 자리에서 글꼴이 갈린다 — 그건 알려야 한다. */
const realDrop = dropped.filter(c => !/\p{Extended_Pictographic}|[←-⯿️]/u.test(c));
if (realDrop.length) {
  console.warn(`⚠ 원본 폰트에 없어 빠진 글자 ${realDrop.length}종: ${realDrop.join(" ")}`);
  console.warn(`  → 그 자리만 폴백 글꼴로 그려진다. 의도한 것이 아니면 본문에서 쓰지 말 것.`);
}

if (has('check')) {
  console.log('--check: 검증만 하고 끝낸다 (주입하지 않음)');
  process.exit(0);
}

const next = inject(html, blockOf(b64, meta));
if (!has('write')) {
  console.log(`드라이런 — 주입 시 ${html.length} → ${next.length}자 (${next.length - html.length >= 0 ? '+' : ''}${next.length - html.length})`);
  console.log('실제로 쓰려면 --write 를 붙여라.');
  process.exit(0);
}
fs.writeFileSync(TARGET, next, 'utf8');
console.log(`✓ 주입 완료 — ${html.length} → ${next.length}자`);
console.log(`  sha256 ${crypto.createHash('sha256').update(next).digest('hex').slice(0, 16)}`);
