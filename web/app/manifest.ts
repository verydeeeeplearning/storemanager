import type { MetadataRoute } from 'next';

export default function manifest(): MetadataRoute.Manifest {
  return {
    // 🔴 **`layout.tsx` 만 고치고 여기를 빠뜨렸었다**(2026-08-21 실측). 같은 커밋이
    //    `metadata.description` 의 `MY PIE, MY BUSINESS` 를 두고 *"검색·공유 미리보기에
    //    구 브랜드가 그대로 나간다"* 고 적었는데, **그 이유가 이 파일에 똑같이 적용된다** —
    //    홈 화면에 추가하면 `마이파이소` 로 잡혔다. 최근 diff 밖이라 아무도 보지 않았다.
    name: '청솔로9', short_name: '청솔로9',
    description: '누구나, 언제나, 어디서나 한결같은 매장 — 청솔로9 가맹 운영 시스템',
    // 🔒 홈 화면에 추가한 사용자가 여는 첫 화면이다 — 구 표면이 아니라 셸 홈이어야 한다.
    start_url: '/today', display: 'standalone', background_color: '#f3f3f3',
    // 🔒 **같은 값을 두 곳이 말한다 — 어긋나면 안 된다.** `layout.tsx` 의
    //    `viewport.themeColor` 가 셸(`--inverse`)에 맞춰 `#2a211c` 로 바뀌었는데
    //    여기만 구 차콜(`#202426`)로 남아 있었다. 두 값이 다르면 브라우저·PWA 가
    //    서로 다른 색 띠를 그린다.
    theme_color: '#2a211c', lang: 'ko',
  };
}
