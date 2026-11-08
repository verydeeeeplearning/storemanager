import type { Metadata, Viewport } from 'next';
import localFont from 'next/font/local';
import { BrandSprite } from '@/components/BrandSprite';
import { IconSprite } from '@/components/IconSprite';
import { ManagerWorkspace } from '@/components/ManagerConversationPanel';
import './globals.css';

/**
 * 🔴 **`globals.css` 는 `Pretendard` 를 선언만 하고 아무 데서도 싣지 않았다**
 *    (2026-08-21 실측). `public/` 도, `next/font` 도, `@font-face` 도 없었다. 이 기계에는
 *    Pretendard 가 설치돼 있지 않아 실제로는 **두 번째 대체 서체(`Noto Sans KR`)** 로
 *    렌더되고 있었다 — 즉 **조판이 코드가 아니라 실행 기계에 달려 있었다.** 다른
 *    노트북이나 프로젝터 붙인 기계로 옮기면 시연 화면의 글자가 바뀐다.
 *
 * 🔒 **변수형(variable)을 쓴다.** `globals.css` 의 굵기가 `520`·`560`·`570`·`650`·`720`·
 *    `750` 같은 비표준 값이라, 정적 굵기 파일 몇 개로는 전부 가장 가까운 값으로 반올림된다
 *    — 편집 디자인의 미세한 굵기 차가 통째로 뭉개진다. 축 범위 `45 920` 은 Pretendard
 *    Variable 의 실제 `wght` 축이다.
 *
 * 🔒 **`display: 'swap'`** — 폰트를 기다리며 글자를 감추지 않는다. 시연 중 화면이 빈 채로
 *    멈추는 것보다 대체 서체로 먼저 보이는 편이 낫다.
 *
 * ⚠️ 파일은 **레포에 커밋한다**(OFL-1.1). CDN 을 참조하면 시연장 네트워크가 조판을
 *    좌우한다 — 그건 지금 고치려는 문제와 같은 문제다.
 *
 * 🔴 **2026-08-26 — 한 덩어리 2,057,688 바이트를 세 조각으로 갈랐다** (리뷰 E-08).
 *
 *    그전에는 서브셋이 없어서 첫 화면이 **2.06MB 를 통째로** 기다렸다. 3G 로 묶으면
 *    `document.fonts.status` 가 **35초까지 `loading`** 이었고, 도착하는 순간 상단 `h1`
 *    폭이 **181.5px → 197.2px(+8.7%)** 로 튀었다. `display: swap` 이라 그 재조판이
 *    사용자 눈앞에서 일어난다.
 *
 *    | 조각 | 바이트 | 언제 |
 *    |---|---|---|
 *    | `latin` | 73,008 | 항상(숫자·기호·통화) |
 *    | `kr-core` | 178,352 | 항상 — **제품 소스에 실제로 나오는 한글 1,437자** |
 *    | `kr-rest` | 1,582,164 | 매장명·직원명에 드문 음절이 있을 때만 |
 *
 *    첫 화면이 기다리는 바이트가 **2.06MB → 251KB(-88%)** 다.
 *
 * 🔒 **`unicode-range` 대신 조각별 패밀리**를 쓴다. `next/font` 의 옵션은 리터럴만
 *    받으므로(로더가 정적으로 읽는다) 음절 1,437자의 range 문자열을 생성물에서
 *    가져올 수가 없다. 대신 조각마다 패밀리를 따로 두고 스택으로 잇는다 — 브라우저는
 *    글리프가 없는 글자에서 다음 패밀리로 넘어가므로 결과가 같고, 앞 둘만 `preload`
 *    하므로 `kr-rest` 는 **필요할 때까지 안 받는다.**
 *
 * ⚠️ **`fallback` 은 마지막 조각에만 적는다.** 앞 조각에 적으면 그 대체 서체가 스택에서
 *    `kr-core` **앞**에 끼어들어 한글이 `Noto Sans KR` 로 떨어진다 — 조각을 나눈 의미가
 *    통째로 사라지는데 화면은 멀쩡해 보인다.
 *
 * ⚠️ **조각은 생성물이다.** `scripts/build-font-subsets.mjs` 가 만든다. 제품 문구를
 *    고쳤으면 다시 돌려라 — `web/lib/font-subset.test.ts` 가 낡음을 잡는다.
 */
/*
  🔴 **옵션을 상수로 묶어 spread 하지 마라.** `next/font` 로더는 호출 인자를 **정적으로**
     읽으므로 `...SUBSET` 을 거부한다(`Unexpected spread`). 그리고 이 실패는 타입체커에
     안 걸린다 — `pnpm typecheck` 는 통과하고 **브라우저에서 500** 이 난다. 실제로 그렇게
     한 번 썼고, 열어 보고서야 알았다([[rendered-output-needs-human-eyes]]).
     그래서 축·스타일·display 를 세 번 적는다. 셋이 같은지는 `brand-font.test.ts` 가 센다.
*/
const pretendardLatin = localFont({
  weight: '45 920',
  style: 'normal',
  display: 'swap',
  src: './fonts/subset/Pretendard-latin.woff2',
  variable: '--font-pretendard-latin',
  preload: true,
  adjustFontFallback: false,
});

const pretendardCore = localFont({
  weight: '45 920',
  style: 'normal',
  display: 'swap',
  src: './fonts/subset/Pretendard-kr-core.woff2',
  variable: '--font-pretendard-kr-core',
  preload: true,
  adjustFontFallback: false,
});

const pretendardRest = localFont({
  weight: '45 920',
  style: 'normal',
  display: 'swap',
  src: './fonts/subset/Pretendard-kr-rest.woff2',
  variable: '--font-pretendard-kr-rest',
  // 🔒 미리 받지 않는다 — 1.58MB 다. 사용자 데이터에 드문 음절이 있을 때만 받는다.
  preload: false,
  adjustFontFallback: false,
  fallback: ['Noto Sans KR', 'Apple SD Gothic Neo', 'Malgun Gothic', 'sans-serif'],
});

export const metadata: Metadata = {
  title: { default: '마이파이소', template: '%s · 마이파이소' },
  // 🔒 `manifest.ts` 의 `description` 과 같은 문장이어야 한다. 검색·공유 미리보기와
  //    홈 화면 추가가 서로 다른 소개를 보이면 안 된다.
  description: 'MY PIE, MY BUSINESS. 가게 운영의 다음 행동을 한곳에서 관리합니다',
  manifest: '/manifest.webmanifest',
};

// 🔒 `themeColor` 는 셸의 어두운 면(`--inverse`)과 같은 값이어야 한다. 모바일 브라우저
//    주소창 색이라 어긋나면 화면 위쪽에 다른 색 띠가 생긴다.
export const viewport: Viewport = { themeColor: '#202426', colorScheme: 'light' };

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html
      lang="ko"
      className={`${pretendardLatin.variable} ${pretendardCore.variable} ${pretendardRest.variable}`}
    >
      <body>
        {/* 🔒 스프라이트는 문서당 한 번만 — 마크마다 인라인하면 gradient id 가 충돌한다. */}
        <BrandSprite />
        {/* UI 아이콘 28종(PLAN_55 Phase A). 마스코트와 계통이 다르므로 스프라이트도 따로 둔다. */}
        <IconSprite />
        <ManagerWorkspace>{children}</ManagerWorkspace>
      </body>
    </html>
  );
}
