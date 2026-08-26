// @ts-check
/**
 * Pretendard Variable 을 **unicode-range 조각**으로 나눈다 (PLAN_59 Phase 9 · 리뷰 E-08).
 *
 * 🔴 실측(2026-08-26): 웹폰트가 **2,057,688 바이트 단일 woff2** 이고 서브셋이 없었다.
 *    `display: swap` 이라 도착하는 순간 조판이 한 번 바뀌는데, 상단 `h1` 폭이
 *    **181.5px → 197.2px (+8.7%)** 로 튀었다. 3G 로 묶으면 `document.fonts.status` 가
 *    **35초까지 `loading`** 이었다(2.06MB ÷ 400kbps ≈ 41초).
 *
 * 🔒 **CDN 을 쓰지 않는다.** 조각도 전부 레포에 커밋한다 — `layout.tsx` 의 원칙 그대로다
 *    (*"CDN 을 참조하면 시연장 네트워크가 조판을 좌우한다"*). 바뀌는 것은 출처가 아니라
 *    **첫 화면에 필요한 바이트 수**다.
 *
 * ## 조각을 어떻게 가르나
 *
 * | 조각 | 무엇 | 왜 |
 * |---|---|---|
 * | `latin` | 라틴·숫자·문장부호·통화 | 어느 화면에나 있다. 작다 |
 * | `kr-core` | **제품 소스에 실제로 나오는 한글 음절** + 자모 | 우리가 쓰는 문구 전부 |
 * | `kr-rest` | 나머지 U+AC00–D7A3 | 매장명·직원명 같은 **사용자 데이터** |
 *
 * 🔒 `kr-core` 를 "상용 2,350자" 같은 외부 표가 아니라 **이 제품의 소스에서 뽑는다.**
 *    외부 표를 베끼면 우리가 실제로 쓰는 글자가 거기 없을 때 조용히 `kr-rest` 를
 *    끌어온다 — 그러면 조각을 나눈 의미가 사라진다. 소스에서 뽑으면 그 일이 구조적으로
 *    일어나지 않는다.
 *
 * ⚠️ **생성물이다.** `web/app/fonts/subset/*.woff2` 와 `web/app/fonts/subset/ranges.json`
 *    을 손으로 고치지 마라. 소스 문구가 바뀌면 이 스크립트를 다시 돌린다:
 *
 *    ```
 *    node scripts/build-font-subsets.mjs
 *    ```
 *
 *    `--check` 를 주면 파일을 쓰지 않고 **낡았는지만** 본다(센서용).
 */

import { createHash } from 'node:crypto';
import { mkdirSync, readdirSync, readFileSync, statSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

import subsetFont from 'subset-font';

const WEB = dirname(dirname(fileURLToPath(import.meta.url)));
const SOURCE = join(WEB, 'app/fonts/PretendardVariable.woff2');
const OUT_DIR = join(WEB, 'app/fonts/subset');

/** 한글 음절 영역 — 조각을 가르는 기준. */
const HANGUL_FIRST = 0xac00;
const HANGUL_LAST = 0xd7a3;

/**
 * 라틴 조각의 범위.
 *
 * 🔒 통화기호(`U+20A9` ₩)와 전각 문장부호(`U+FF01–FF60`)를 뺴먹지 않는다 — 한국어 UI 는
 *    이 둘을 늘 쓰는데 라틴에도 한글에도 안 들어 있는 것처럼 보여 놓치기 쉽다.
 */
const LATIN_RANGES = [
  [0x0000, 0x00ff],
  [0x0131, 0x0131],
  [0x0152, 0x0153],
  [0x02bb, 0x02bc],
  [0x2000, 0x206f],
  [0x2070, 0x209f],
  [0x20a0, 0x20bf],
  [0x2100, 0x214f],
  [0x2190, 0x21ff],
  [0x2200, 0x22ff],
  [0x25a0, 0x25ff],
  [0x2600, 0x26ff],
  [0x3000, 0x303f],
  [0xfe0e, 0xfe0f],
  [0xff01, 0xff60],
];

/** 한글 자모 — 조합형 표시와 초성 검색 UI 에 쓰인다. */
const JAMO_RANGES = [
  [0x1100, 0x11ff],
  [0x3130, 0x318f],
  [0xa960, 0xa97f],
  [0xd7b0, 0xd7ff],
];

/** 제품 소스에서 한글 음절을 긁는다. */
function hangulInSource() {
  const found = new Set();
  const stack = [join(WEB, 'app'), join(WEB, 'components'), join(WEB, 'lib')];
  let scanned = 0;
  while (stack.length > 0) {
    const dir = stack.pop();
    for (const entry of readdirSync(dir, { withFileTypes: true })) {
      const full = join(dir, entry.name);
      if (entry.isDirectory()) {
        if (entry.name === 'node_modules' || entry.name === 'subset') continue;
        stack.push(full);
        continue;
      }
      if (!/\.(tsx?|css|mjs|json)$/.test(entry.name)) continue;
      scanned += 1;
      for (const char of readFileSync(full, 'utf8')) {
        const code = char.codePointAt(0);
        if (code >= HANGUL_FIRST && code <= HANGUL_LAST) found.add(char);
      }
    }
  }
  // 🔒 공허한 통과 방지 — 훑은 파일이 0개면 `kr-core` 가 비어 모든 한글이 `kr-rest` 로 간다.
  if (scanned < 100) throw new Error(`훑은 파일이 ${scanned}개다 — 경로가 틀렸다`);
  if (found.size < 300) throw new Error(`소스 한글이 ${found.size}자다 — 너무 적다`);
  return found;
}

/** `U+ac00-d7a3` 형태의 CSS unicode-range 문자열. */
function toUnicodeRange(codes) {
  const sorted = [...codes].sort((a, b) => a - b);
  const parts = [];
  let start = sorted[0];
  let prev = sorted[0];
  for (const code of sorted.slice(1)) {
    if (code === prev + 1) {
      prev = code;
      continue;
    }
    parts.push(start === prev ? `U+${start.toString(16)}` : `U+${start.toString(16)}-${prev.toString(16)}`);
    start = code;
    prev = code;
  }
  parts.push(start === prev ? `U+${start.toString(16)}` : `U+${start.toString(16)}-${prev.toString(16)}`);
  return parts.join(', ');
}

function expand(ranges) {
  const out = new Set();
  for (const [from, to] of ranges) for (let c = from; c <= to; c += 1) out.add(c);
  return out;
}

const check = process.argv.includes('--check');
const source = readFileSync(SOURCE);
const core = hangulInSource();

const latin = expand(LATIN_RANGES);
const jamo = expand(JAMO_RANGES);
const coreCodes = new Set([...[...core].map((c) => c.codePointAt(0)), ...jamo]);
const restCodes = new Set();
for (let c = HANGUL_FIRST; c <= HANGUL_LAST; c += 1) if (!coreCodes.has(c)) restCodes.add(c);

const CHUNKS = [
  { name: 'latin', codes: latin, preload: true },
  { name: 'kr-core', codes: coreCodes, preload: true },
  { name: 'kr-rest', codes: restCodes, preload: false },
];

mkdirSync(OUT_DIR, { recursive: true });

const manifest = [];
let stale = false;
for (const chunk of CHUNKS) {
  const text = [...chunk.codes].map((c) => String.fromCodePoint(c)).join('');
  const buffer = await subsetFont(source, text, { targetFormat: 'woff2' });
  const file = join(OUT_DIR, `Pretendard-${chunk.name}.woff2`);
  const digest = createHash('sha256').update(buffer).digest('hex').slice(0, 12);

  let current = null;
  try {
    current = createHash('sha256').update(readFileSync(file)).digest('hex').slice(0, 12);
  } catch {
    current = null;
  }
  if (current !== digest) {
    stale = true;
    if (!check) writeFileSync(file, buffer);
  }
  manifest.push({
    name: chunk.name,
    file: `Pretendard-${chunk.name}.woff2`,
    unicodeRange: toUnicodeRange(chunk.codes),
    preload: chunk.preload,
    bytes: buffer.length,
  });
  const pct = ((buffer.length / source.length) * 100).toFixed(1);
  console.log(`  ${chunk.name.padEnd(8)} ${String(buffer.length).padStart(9)} B  (${pct}% · ${chunk.codes.size} 자)`);
}

const manifestPath = join(OUT_DIR, 'ranges.json');
const rendered = `${JSON.stringify(manifest, null, 2)}\n`;
let currentManifest = null;
try {
  currentManifest = readFileSync(manifestPath, 'utf8');
} catch {
  currentManifest = null;
}
if (currentManifest !== rendered) {
  stale = true;
  if (!check) writeFileSync(manifestPath, rendered);
}

console.log(`  원본     ${String(statSync(SOURCE).size).padStart(9)} B`);
if (check) {
  if (stale) {
    console.error('🔴 서브셋이 낡았다 — `node scripts/build-font-subsets.mjs` 를 다시 돌려라.');
    process.exit(1);
  }
  console.log('✅ 서브셋이 소스와 일치한다.');
} else {
  console.log(stale ? '✅ 서브셋을 새로 만들었다.' : '✅ 이미 최신이다.');
}
