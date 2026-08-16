import type { MetadataRoute } from 'next';

export default function manifest(): MetadataRoute.Manifest {
  return {
    name: '마이파이소', short_name: '마이파이소', description: 'MY PIE, MY BUSINESS',
    // 🔒 홈 화면에 추가한 사용자가 여는 첫 화면이다 — 구 표면이 아니라 셸 홈이어야 한다.
    start_url: '/today', display: 'standalone', background_color: '#f3f3f3',
    theme_color: '#202426', lang: 'ko',
  };
}
