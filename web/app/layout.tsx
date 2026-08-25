import type { Metadata, Viewport } from 'next';
import localFont from 'next/font/local';
import { BrandSprite } from '@/components/BrandSprite';
import { IconSprite } from '@/components/IconSprite';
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
 * 🔒 **`display: 'swap'`** — 폰트를 기다리며 글자를 감추지 않는다. 2MB 라 첫 로드에
 *    시간이 걸릴 수 있는데, 시연 중 화면이 빈 채로 멈추는 것보다 대체 서체로 먼저
 *    보이는 편이 낫다.
 *
 * ⚠️ 파일은 **레포에 커밋한다**(2.06MB · OFL-1.1). CDN 을 참조하면 시연장 네트워크가
 *    조판을 좌우한다 — 그건 지금 고치려는 문제와 같은 문제다.
 */
const pretendard = localFont({
  src: './fonts/PretendardVariable.woff2',
  weight: '45 920',
  style: 'normal',
  display: 'swap',
  variable: '--font-pretendard',
  preload: true,
  // 🔒 대체 서체를 **여기서도** 적는다. `globals.css` 의 스택은 이 변수가 비었을 때만
  //    의미가 있는데, 그 경우를 `brand-font.test.ts` 가 따로 막는다.
  fallback: ['Noto Sans KR', 'Apple SD Gothic Neo', 'Malgun Gothic', 'sans-serif'],
});

export const metadata: Metadata = {
  title: { default: '청솔로9', template: '%s · 청솔로9' },
  // 🔴 여기엔 마이파이소 태그라인(`MY PIE, MY BUSINESS`)이 남아 있었다 — 검색·공유
  //    미리보기에 구 브랜드가 그대로 나간다.
  description: '누구나, 언제나, 어디서나 한결같은 매장 — 청솔로9 가맹 운영 시스템',
  manifest: '/manifest.webmanifest',
};

// 🔴 `themeColor` 도 구 차콜(`#202426`)이었다. 모바일 브라우저 주소창 색이라
//    셸(`--inverse`)과 어긋나면 화면 위쪽에 다른 색 띠가 생긴다.
export const viewport: Viewport = { themeColor: '#2a211c', colorScheme: 'light' };

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="ko" className={pretendard.variable}>
      <body>
        {/* 🔒 스프라이트는 문서당 한 번만 — 마크마다 인라인하면 gradient id 가 충돌한다. */}
        <BrandSprite />
        {/* UI 아이콘 28종(PLAN_55 Phase A). 마스코트와 계통이 다르므로 스프라이트도 따로 둔다. */}
        <IconSprite />
        {children}
      </body>
    </html>
  );
}
