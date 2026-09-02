/**
 * UI 아이콘 스프라이트 생성기 (PLAN_55 Phase A).
 *
 * 원본은 설계 정본의 `archive/prototypes/데모웹앱/아이콘/*.svg` 28종이다. 24×24 · `currentColor`
 * 스트로크라 면 색이 바뀌어도 아이콘이 따라온다 — 레일 라이트 전환의 전제다.
 *
 * 🔴 **왜 이모지를 걷어내나.** 정본의 `build-icons.js` 머리말이 이미 적어 뒀다:
 *    *"이모지는 글꼴이 그리므로 플랫폼마다 모양·굵기·색이 제각각이고, 브랜드 팔레트를
 *    따르지 않으며, 24px 탭바에서 획이 뭉갠다."* 그 주입기는 앱버전에만, 그것도
 *    드라이런으로 걸려 있어 **웹에는 한 번도 오지 않았다**. 이 생성기가 그 자리를 웹에서
 *    집행한다.
 *
 * 🔒 **원본 SVG 를 건드리지 않는다.** 여기서는 읽어서 옮길 뿐이고, 산출물
 *    (`components/IconSprite.tsx`)도 생성물이라 손으로 고치지 않는다.
 *
 *   node scripts/build-icon-sprite.mjs          # 생성
 *   node scripts/build-icon-sprite.mjs --check  # drift 검사만 (CI · 센서)
 */

import { readFileSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const WEB = join(dirname(fileURLToPath(import.meta.url)), '..');
const SOURCE = join(WEB, '..', 'archive', 'prototypes', '데모웹앱', '아이콘');
const TARGET = join(WEB, 'components', 'IconSprite.tsx');

/**
 * 이름 목록의 정본은 `lib/icons.ts` 다 — 여기서 다시 세지 않는다.
 *
 * 🔒 목록이 두 벌이면 한쪽만 늘고, 스프라이트에 없는 이름을 화면이 부르면 **빈 사각형**이
 *    조용히 렌더된다(`sync-list-cannot-count-itself`). 파서 대신 그 파일을 읽어서 뽑는다.
 */
function iconNames() {
  const source = readFileSync(join(WEB, 'lib', 'icons.ts'), 'utf8');
  const block = source.match(/export const ICON_NAMES = \[([\s\S]*?)\] as const;/);
  if (!block) throw new Error('lib/icons.ts 에서 ICON_NAMES 배열을 찾지 못했다');
  return [...block[1].matchAll(/'([a-z-]+)'/g)].map((m) => m[1]);
}

function symbolFrom(name) {
  const raw = readFileSync(join(SOURCE, `${name}.svg`), 'utf8');
  const open = raw.match(/<svg\b[^>]*>/);
  if (!open) throw new Error(`${name}.svg: <svg> 여는 태그를 찾지 못했다`);
  const viewBox = open[0].match(/viewBox="([^"]+)"/);
  if (!viewBox) throw new Error(`${name}.svg: viewBox 가 없다 — 크기 대응이 불가능하다`);
  const label = open[0].match(/aria-label="([^"]*)"/);
  const inner = raw.slice(open.index + open[0].length, raw.lastIndexOf('</svg>')).trim();
  // 🔒 색이 박혀 있으면 라이트/다크 어느 한쪽에서 안 보인다. 원본이 지키고 있는 규칙이라
  //    여기서 고치지 않고 **거부**한다 — 조용히 통과시키면 화면에서야 드러난다.
  if (/#[0-9a-fA-F]{3,8}\b/.test(inner)) {
    throw new Error(`${name}.svg: hex 색이 박혀 있다 — currentColor 여야 한다`);
  }
  const title = label ? label[1] : name;
  return `  <symbol id="ic-${name}" viewBox="${viewBox[1]}"><title>${title}</title>\n${inner}\n  </symbol>`;
}

const names = iconNames();
const symbols = names.map(symbolFrom).join('\n');

/**
 * 🔒 JSX 로 옮기지 않고 **문자열 그대로** 주입한다 — `stroke-width` 같은 kebab-case 속성을
 * JSX 가 받지 못하고, camelCase 로 고치면 그건 이미 원본을 건드린 것이다.
 * (`BrandSprite` 와 같은 판단 · 같은 이유.)
 *
 * XSS 관점: 입력이 사용자 데이터가 아니라 **레포에 커밋된 설계 에셋**이고 빌드 타임에
 * 고정된다. 런타임에 바뀌는 경로가 없고, 위 `symbolFrom` 이 hex 색까지 거부한다.
 */
const escaped = symbols.replace(/\\/g, '\\\\').replace(/`/g, '\\`').replace(/\$\{/g, '\\${');

const rendered = `/* eslint-disable */
/**
 * 생성물 — \`scripts/build-icon-sprite.mjs\` 가 만든다. **직접 고치지 마라.**
 * 원본은 \`archive/prototypes/데모웹앱/아이콘/*.svg\` (설계 정본) 이고, 고칠 일이 있으면 원본을
 * 고친 뒤 재생성한다. drift 는 \`lib/icon-sprite.test.ts\` 가 잡는다.
 *
 * 심볼 ${names.length}종 · 전부 24×24 \`currentColor\` 스트로크.
 */
const SPRITE = \`
${escaped}
\`;

export function IconSprite() {
  return (
    <svg
      aria-hidden="true"
      focusable="false"
      style={{ position: 'absolute', width: 0, height: 0, overflow: 'hidden' }}
      dangerouslySetInnerHTML={{ __html: SPRITE }}
    />
  );
}
`;

if (process.argv.includes('--check')) {
  let current = '';
  try {
    current = readFileSync(TARGET, 'utf8');
  } catch {
    console.error('IconSprite.tsx 가 없다 — `node scripts/build-icon-sprite.mjs` 를 돌려라.');
    process.exit(1);
  }
  // 🔒 줄바꿈은 drift 가 아니다 — git 이 Windows 체크아웃에서 CRLF 로 준다. 원문 그대로
  //    비교하면 이 검사는 Windows 에서 상시 빨갛고, 상시 빨간 게이트는 진짜 drift 를 가린다
  //    (`red-gate-hides-defects` — `BrandSprite` 에서 실제로 겪은 일).
  const contentOf = (text) => text.replace(/\r\n/g, '\n');
  if (contentOf(current) !== contentOf(rendered)) {
    console.error('IconSprite.tsx 가 원본 SVG 와 어긋난다 — 재생성이 필요하다.');
    process.exit(1);
  }
  console.log(`IconSprite.tsx 는 원본과 일치한다 (${names.length} symbols).`);
} else {
  writeFileSync(TARGET, rendered, 'utf8');
  console.log(`generated ${TARGET} (${names.length} symbols)`);
}
