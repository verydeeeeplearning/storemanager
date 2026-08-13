/* 마이파이소 데모 웹앱 — 화면에 남은 하드코딩 표시 데이터 검사
 *
 * 데이터 레이어(DB/Q)를 세운 목적은 '집계와 표시가 어긋날 방법을 없애는 것'이다.
 * 그런데 화면 하나에 숫자 하나만 손으로 적어 두면 그 보장이 그 자리에서 끝난다 —
 * 게다가 그런 리터럴은 **처음엔 맞는 값**이라 눈으로는 영원히 안 잡힌다.
 * 틀어지는 건 나중에 DB 가 바뀔 때이고, 그때는 아무도 이 화면을 다시 안 본다.
 *
 * 그래서 '지금 값이 맞는가'가 아니라 **'이 값이 파생되고 있는가'** 를 묻는다.
 *
 * 검사 대상은 SCREENS 배열 안의 렌더 문자열뿐이다. purpose/entry/states/apis/src 같은
 * 설명 필드는 사람이 읽는 산문이라 숫자가 있어도 데이터가 아니다 — 거기까지 잡으면
 * 검사가 잔소리가 되고, 잔소리가 되면 허용 목록만 길어지다 아무도 안 본다.
 *
 *   node 잔존리터럴.js          # 위반 있으면 exit 1
 *   node 잔존리터럴.js --list   # 허용 목록에 걸러진 것까지 전부 본다
 */
'use strict';
const fs = require('fs');
const path = require('path');

const FILE = path.join(__dirname, '앱버전', 'index.html');
const SHOW_ALL = process.argv.includes('--list');

const src = fs.readFileSync(FILE, 'utf8');

/* ── 화면 정의 구간만 잘라낸다 ────────────────────────────────────────────
   DB 리터럴은 당연히 리터럴이다(그게 원본이니까). 검사해야 하는 건 **화면**이다. */
const start = src.indexOf('const SCREENS=[');
if (start < 0) { console.error('SCREENS 배열을 찾지 못했다 — 파일 구조가 바뀌었다'); process.exit(2); }
const end = src.indexOf('/* ── 인덱스 · render 부착 ── */', start);
const region = src.slice(start, end < 0 ? src.length : end);

/* ── 화면별로 쪼갠 뒤, 렌더 문자열만 남긴다 ── */
function screensOf(text) {
  const out = [];
  const re = /\{id:'([A-Z0-9-]+)'/g;
  let m, prev = null;
  while ((m = re.exec(text))) {
    if (prev) out.push({ id: prev.id, body: text.slice(prev.at, m.index) });
    prev = { id: m[1], at: m.index };
  }
  if (prev) out.push({ id: prev.id, body: text.slice(prev.at) });
  return out;
}

/* 산문 필드를 통째로 걷어낸다. 이 필드들은 사람이 읽는 설명이라 숫자가 있어도 데이터가 아니다.
   (states/apis 는 배열이라 닫는 ] 까지, 나머지는 따옴표 끝까지)

   그리고 **표시값이 아닌 숫자**도 같이 걷어낸다. 이걸 안 하면 검사가 울부짖기만 하는 물건이 된다 —
   1판에서 19건 중 14건이 오탐이었고(CSS 좌표·삼항 분기), 그런 검사는 결국 아무도 안 본다.
     · style="..." 안쪽 — `left:38%`·`padding-top:…px` 는 레이아웃이지 데이터가 아니다
     · 삼항 `?18:34` — 시각처럼 보이지만 `ctx.h<700?18:34` 의 두 분기값이다
     · ast()/hero()/heroIcon() 의 인자 — 에셋 표시 크기(계약값)이지 업무 데이터가 아니다 */
/* 렌더 본문만 중괄호 짝을 세어 잘라낸다.
   예전에는 산문 필드를 정규식으로 걷어냈는데, 그게 **양쪽으로 틀렸다**:
     · `t:'…'`·`sub:'…'` 를 통째로 지워서 거기 든 진짜 데이터가 검사에서 빠졌고
     · 한 줄짜리 배열은 못 걷어내 산문이 남아 오탐이 됐다
   본문(body/list/sheet)만 보면 두 문제가 같이 사라진다 — 화면에 그려지는 것은 여기뿐이고,
   purpose/entry/states/apis/src 는 애초에 이 구간 밖이다. */
function renderBodies(src) {
  const out = [];
  const re = /\b(body|list|sheet)\s*\(\s*ctx\s*\)\s*\{/g;
  let m;
  while ((m = re.exec(src))) {
    let i = m.index + m[0].length, depth = 1, q = null, esc = false;
    while (i < src.length && depth > 0) {
      const c = src[i];
      if (esc) esc = false;
      else if (q) { if (c === '\\') esc = true; else if (c === q) q = null; }
      else if (c === '"' || c === "'" || c === '`') q = c;
      else if (c === '{') depth++;
      else if (c === '}') depth--;
      i++;
    }
    out.push(src.slice(m.index, i));
  }
  return out.join('\n');
}

/* 본문 안에서 **표시값이 아닌 숫자**를 걷어낸다.
   여기 남은 네 줄은 전부 실측으로 '지우는 게 있다'가 확인된 것뿐이다
   (블록 주석 25 · style 73 · 삼항 17 · ast 인자 17).

   지운 두 줄:
     · `states|apis|tags|actions` 배열 스트립 — 본문만 추출하게 된 뒤로 **0건**.
       그 필드들은 애초에 body 밖이라 여기 올 일이 없다.
     · `//[^\n]*` 줄 주석 스트립 — 역시 0건이고, 남겨 두면 본문에 URL 이 들어오는 순간
       `https://…` 의 `//` 부터 줄 끝까지를 먹어 **데이터를 조용히 지운다.**
   아무것도 안 지우는 규칙은 "여기 걸러야 할 게 있다"는 잘못된 신호만 남긴다. */
function stripProse(body) {
  return body
    .replace(/\/\*[\s\S]*?\*\//g, '')                        // 주석 안의 숫자는 표시값이 아니다
    .replace(/style\s*=\s*"(?:[^"\\]|\\.)*"/g, '')           // CSS 값 (left:38% 따위)
    .replace(/\?\s*\d+\s*:\s*\d+/g, '')                      // 삼항 분기값 (ctx.h<700?18:34)
    .replace(/\b(ast|hero|heroIcon)\([^)]*\)/g, '');         // 에셋 표시 크기 (계약값)
}

/* ── 데이터로 읽히는 리터럴 패턴 ──────────────────────────────────────────
   전부 '화면에 그대로 찍히는 값'이다. 단위·서식이 붙어 있다는 건 사람에게 보여줄 값이라는 뜻이다. */
const PATTERNS = [
  /* 한글 단위 뒤에는 \b 를 쓰면 안 된다. '원'·'명' 은 \w 가 아니라서 그 뒤에 단어 경계가
     생기지 않고, 결과적으로 금액·건수 패턴이 **한 건도 매칭되지 않았다**(직접 심어 확인).
     하필 이 둘이 '집계가 어긋나는 것'을 막으려고 만든 데이터 레이어의 핵심 대상이다. */
  { k: '금액',   re: /\d[\d,.]*\s*(만원|원)(?![가-힣])/g },
  { k: '비율',   re: /\b\d+(\.\d+)?\s*%(p)?/g },
  { k: '날짜',   re: /\b(20\d\d[-./]\d{1,2}[-./]\d{1,2}|\d{1,2}\/\d{1,2}(?!\d))\b/g },
  { k: '시각',   re: /\b\d{1,2}:\d{2}\b/g },
  { k: '건수',   re: /\d+\s*(건|명|개|잔|품목|시프트|회|장|주|시간|일)(?![가-힣])/g },
  { k: 'D-day',  re: /\bD[-+]\d+\b/g },
  { k: '인물',   re: /(박알바|이직원|최파트|김운영|김명의|정명의)/g },
  { k: '업장',   re: /(한남식당|성수카페|이태원지점|홍대분점|우리가게)/g },
  { k: '사업자', re: /\b\d{3}-\d{2}-\d{4,5}\b/g },
  { k: '전화',   re: /\b01\d-[\d*]{3,4}-[\d*]{4}\b/g },
];

/* ── 허용 목록 ────────────────────────────────────────────────────────────
   '데이터처럼 보이지만 데이터가 아닌 것'만 넣는다. 통과시키려고 넣기 시작하면 검사가 죽는다.
   그래서 항목마다 왜 데이터가 아닌지를 적는다 — 이유를 못 적으면 그건 허용 대상이 아니다. */
const ALLOW = [
  { re: /^9:41$/,        why: '상태바 시계 — 기기 크롬의 관례값이지 업무 데이터가 아니다' },
  { re: /^1회$/,         why: '알림 정책 문구("인앱 팝업 1회") — 세는 값이 아니라 규칙 서술이다. '
                            + 'DB 가 바뀌어도 이 문구는 바뀌지 않는다' },
];
/* 예전에 있던 px·기능코드·스토리보드 기호 항목은 지웠다 — 어느 패턴에도 매치되지 않아
   **매치값 기준으로는 죽은 규칙**이었고, 문맥줄 기준으로 적용되던 시절에만 일하던 것들이다.
   허용 목록이 실제보다 커 보이면 "이만큼 예외를 뒀다"는 오해만 남는다. */

const screens = screensOf(region);
if (!screens.length) { console.error('화면을 하나도 못 찾았다 — 파싱이 틀렸다'); process.exit(2); }

const hits = [];
let allowed = 0;
for (const s of screens) {
  const body = stripProse(renderBodies(s.body));
  for (const p of PATTERNS) {
    p.re.lastIndex = 0;
    let m;
    while ((m = p.re.exec(body))) {
      const at = m.index;
      /* 앞뒤 문맥을 조금 본다 — Q. 호출의 인자로 들어간 숫자는 파생 경로다 */
      const ctxL = body.slice(Math.max(0, at - 40), at);
      const ctxR = body.slice(at, at + 40);
      const line = (ctxL + ctxR).replace(/\s+/g, ' ').trim();
      /* 문맥줄에 적용하면 '48px 기준 · 미납 47만원' 처럼 **근처에 허용어가 있다는 이유로**
         진짜 리터럴이 통과한다(감사에서 실제로 4건이 그렇게 샜다). 매치값에만 건다. */
      const ok = ALLOW.find(a => a.re.test(m[0]));
      if (ok) { allowed++; if (SHOW_ALL) hits.push({ id: s.id, k: p.k, v: m[0], line, allowed: ok.why }); continue; }
      hits.push({ id: s.id, k: p.k, v: m[0], line, allowed: null });
    }
  }
}

const bad = hits.filter(h => !h.allowed);
const byScreen = {};
for (const h of bad) (byScreen[h.id] = byScreen[h.id] || []).push(h);

console.log(`대상: ${path.basename(FILE)} · 화면 ${screens.length}개`);
console.log(`허용 목록으로 걸러진 것 ${allowed}건\n`);

if (SHOW_ALL) {
  for (const h of hits.filter(x => x.allowed)) console.log(`  · ${h.id} [${h.k}] ${h.v}  — ${h.allowed}`);
  console.log('');
}

const ids = Object.keys(byScreen).sort();
if (!ids.length) {
  console.log('✓ 화면에 남은 하드코딩 표시 데이터 0건 — 표시값이 전부 DB/Q 에서 나온다');
  process.exit(0);
}

let n = 0;
for (const id of ids) {
  const list = byScreen[id];
  n += list.length;
  console.log(`✗ ${id} — ${list.length}건`);
  for (const h of list.slice(0, 6)) console.log(`    [${h.k}] ${h.v}   …${h.line.slice(0, 72)}…`);
  if (list.length > 6) console.log(`    … 외 ${list.length - 6}건`);
}
console.log(`\n━━ 결과: ${ids.length}개 화면에 하드코딩 표시 데이터 ${n}건`);
console.log('   이 값들은 지금은 맞더라도 DB 가 바뀌면 조용히 어긋난다 — Q.* 파생으로 옮길 것');
process.exit(1);
