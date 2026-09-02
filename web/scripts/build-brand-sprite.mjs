/**
 * 마이파이소 마스코트 스프라이트 생성기 (PLAN_49 M0).
 *
 * 왜 스프라이트인가: 같은 마크를 화면마다 되풀이해 넣으면 gradient `id` 가 문서에 수십 번
 * 중복된다(`_설계브리프` §2). 한 번만 정의하고 `<use>` 로 참조한다.
 *
 * 🔒 **원본 SVG를 건드리지 않는다** — `archive/design/캐릭터/svg/` 가 디자인 소유다. 이 스크립트는
 *    읽어서 옮길 뿐이고, 산출물(`components/BrandSprite.tsx`)도 생성물이라 손으로 고치지
 *    않는다. 브랜드 색이 바뀌면(B10) 원본을 바꾸고 여기를 다시 돌린다.
 *
 * 🔒 **aria-label 은 주입 시 정규화한다** — 원본에는 `MyPieSo` 로 적혀 있는데 그건
 *    스크린리더로 읽히는 문자열이다. 원본 표기 정정은 별건이므로(`_설계브리프` §0)
 *    여기서 '마이파이소'로 바꿔 넣는다.
 *
 *   node scripts/build-brand-sprite.mjs          # 생성
 *   node scripts/build-brand-sprite.mjs --check  # drift 검사만 (CI)
 */

import { readFileSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const WEB = join(dirname(fileURLToPath(import.meta.url)), '..');
const DESIGN = join(WEB, '..', 'archive', 'design', '캐릭터', 'svg');
const TARGET = join(WEB, 'components', 'BrandSprite.tsx');

/** `_설계브리프` §2 "자리 → 에셋" 표. 여기 없는 에셋은 스프라이트에 넣지 않는다. */
const ASSETS = [
  // 🔴 `demo/cheongsolro9` 전용 — 브랜드 심볼·락업만 청솔로9 소나무로 갈아끼웠다.
  //    원본 마이파이소 에셋(`H1-sly-face-mark`·`H3-horizontal-lockup`)은 **지우지 않았다**;
  //    `main` 복귀는 이 두 줄을 되돌리고 재생성하면 끝난다. 심볼 id 를 그대로 둔 덕에
  //    `BrandMark` 호출처를 한 곳도 건드리지 않는다.
  { id: 'brand-mark', file: 'H-mascot-logo/CS9-pine-mark.svg', use: '내비·헤더 브랜드 심볼 (최소 32px)' },
  { id: 'brand-lockup', file: 'H-mascot-logo/CS9-pine-lockup.svg', use: '로그인 서비스 락업 (최소 120px)' },
  { id: 'brand-wave', file: 'D-kitsch/D5-body-wave.svg', use: '온보딩 첫 화면 · 직원 합류 (최소 64px)', title: '마이파이소 마스코트 — 인사' },
  { id: 'brand-thumbsup', file: 'I-comic-expressions/I4-deadpan-thumbsup.svg', use: '등록 완료 · 축하 (최소 64px)', title: '마이파이소 마스코트 — 잘했어요' },
  { id: 'brand-shrug', file: 'I-comic-expressions/I2-sideeye-shrug.svg', use: 'D-day 도달 — 예상된 상황 안내 (최소 64px)', title: '마이파이소 마스코트 — 어쩔 수 없어요' },
  // J 계열 = 서비스 아이콘. 길찾기(내비·허브 카드) 자리에만 쓰고 데이터 표에는 넣지 않는다
  // (`캐릭터/README` 규칙 6). 🔒 세트가 6종뿐이라 알림함·등록 진행·설정에는 대응 아이콘이
  // **없다** — 억지로 끼워 맞추지 않고 그 셋은 이모지로 둔다(데모 `NAVITEMS` 주석과 동일 판단).
  { id: 'brand-today', file: 'J-service-icons/J1-dashboard.svg', use: '내비 "오늘" (24px)', title: '오늘' },
  { id: 'brand-store', file: 'J-service-icons/J2-inventory.svg', use: '내비 "매장" (24px)', title: '매장' },
  { id: 'brand-ops', file: 'J-service-icons/J3-schedule.svg', use: '내비 "운영" (24px)', title: '운영' },
];

function symbolFrom({ id, file, title: override }) {
  const raw = readFileSync(join(DESIGN, file), 'utf8');
  const open = raw.match(/<svg\b[^>]*>/);
  if (!open) throw new Error(`${file}: <svg> 여는 태그를 찾지 못했다`);
  const viewBox = open[0].match(/viewBox="([^"]+)"/);
  if (!viewBox) throw new Error(`${file}: viewBox 가 없다 — 크기 대응이 불가능하다`);
  const label = open[0].match(/aria-label="([^"]*)"/);
  const inner = raw.slice(open.index + open[0].length, raw.lastIndexOf('</svg>')).trim();
  /*
    🔒 **스크린리더 문자열만 정규화한다.** 색·경로는 원본 그대로 옮긴다.

    🔴 원본 `aria-label` 은 디자인툴 설명이다 — `MyPieSo dashboard service icon` ·
       `… dimensional deadpan thumbs-up mascot with round glasses` (리뷰 F-10). 영문인 것도
       문제지만 **뜻이 어긋난 것**이 더 나쁘다: `brand-store` 는 내비 `매장` 에 쓰이는데
       title 은 `inventory` 였다. 눈으로는 안 보이는 표면이라 화면을 아무리 봐도 못 찾는다.

    ⚠️ 그래서 **제품 어휘는 위 표가 소유한다**(`title`). 원본을 고치지 않는 이유는
       위 머리말 그대로다 — `archive/design/캐릭터/svg/` 는 디자인 소유다. 표에 `title` 이 없으면
       종전대로 원본 라벨을 정규화해 쓴다(브랜드 심볼·락업이 그 경우다).
  */
  const title = override ?? (label ? label[1] : id).replace(/MyPieSo/g, '마이파이소');
  return `  <symbol id="${id}" viewBox="${viewBox[1]}"><title>${title}</title>\n${inner}\n  </symbol>`;
}

const symbols = ASSETS.map(symbolFrom).join('\n');
const manifest = ASSETS.map((a) => ` *   #${a.id} — ${a.use} (${a.file})`).join('\n');

/**
 * 🔒 JSX 로 옮기지 않고 **문자열 그대로** 주입한다.
 *
 * 원본 SVG 에는 `<!-- 머리 -->` 같은 XML 주석과 `stroke-width` 처럼 kebab-case 속성이
 * 들어 있다. JSX 는 둘 다 받지 못한다(TS1382 · TS1003). 속성을 camelCase 로 고치면
 * 그건 이미 **원본을 건드린 것**이라 `_설계브리프` §2 를 어긴다.
 * 문자열 주입이면 원본이 바이트 그대로 살아 있고, 디자인이 SVG 를 고치면 재생성만 하면 된다.
 *
 * XSS 관점: 입력이 사용자 데이터가 아니라 **레포에 커밋된 우리 디자인 에셋**이고,
 * 빌드 타임에 고정된다. 런타임에 바뀌는 경로가 없다.
 */
const escaped = symbols.replace(/\\/g, '\\\\').replace(/`/g, '\\`').replace(/\$\{/g, '\\${');

const rendered = `/* eslint-disable */
/**
 * 생성물 — \`scripts/build-brand-sprite.mjs\` 가 만든다. **직접 고치지 마라.**
 * 원본은 \`archive/design/캐릭터/svg/\` 이고 브랜드 색이 바뀌면 원본을 고친 뒤 재생성한다.
 *
${manifest}
 *
 * drift 는 \`lib/brand-sprite.test.ts\` 가 잡는다.
 */
const SPRITE = \`
${escaped}
\`;

export function BrandSprite() {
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
    console.error('BrandSprite.tsx 가 없다 — `node scripts/build-brand-sprite.mjs` 를 돌려라.');
    process.exit(1);
  }
  // 🔒 줄바꿈은 drift 가 아니다 — 내용만 비교한다.
  // 생성기는 LF 로 쓰지만 git 은 Windows 체크아웃에서 CRLF 로 준다(`core.autocrlf`).
  // 원문 그대로 비교하면 이 검사는 **Windows 에서 항상 빨갛고 Linux CI 에서만 통과**한다.
  // 2026-08-17 실측: 재생성 후 `git diff` 가 0줄인데도 --check 가 실패했다. 그렇게 상시
  // 빨간 게이트는 진짜 drift 를 가린다 — 그 뒤는 "통과 못 함"이 아니라 "본 적 없음"이다.
  const contentOf = (text) => text.replace(/\r\n/g, '\n');
  if (contentOf(current) !== contentOf(rendered)) {
    console.error('BrandSprite.tsx 가 원본 SVG 와 어긋난다 — 재생성이 필요하다.');
    process.exit(1);
  }
  console.log('BrandSprite.tsx 는 원본과 일치한다.');
} else {
  writeFileSync(TARGET, rendered, 'utf8');
  console.log(`generated ${TARGET} (${ASSETS.length} symbols)`);
}
