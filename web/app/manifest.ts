import type { MetadataRoute } from 'next';

export default function manifest(): MetadataRoute.Manifest {
  return {
    // 🔴 **이름을 `layout.tsx` 에서만 바꾸고 여기를 빠뜨린 적이 있다**(2026-08-21 실측).
    //    최근 diff 밖이라 아무도 보지 않았다. 따라서 이름과 소개는 `layout.tsx` 의
    //    `metadata` 와 같은 값으로 함께 고친다.
    name: '마이파이소', short_name: '마이파이소',
    description: 'MY PIE, MY BUSINESS. 가게 운영의 다음 행동을 한곳에서 관리합니다',
    // 🔒 홈 화면에 추가한 사용자가 여는 첫 화면이다 — 구 표면이 아니라 셸 홈이어야 한다.
    start_url: '/today', display: 'standalone', background_color: '#fbfbfc',
    // 🔒 **같은 값을 두 곳이 말한다.** `theme_color` 는 `layout.tsx` 의
    //    `viewport.themeColor`, `background_color` 는 `globals.css` 의 `--paper` 와 같아야
    //    한다. 두 값이 다르면 브라우저와 PWA 가 서로 다른 색 띠를 그린다.
    theme_color: '#202426', lang: 'ko',
  };
}
