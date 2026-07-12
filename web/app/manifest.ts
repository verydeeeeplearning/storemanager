import type { MetadataRoute } from 'next';

export default function manifest(): MetadataRoute.Manifest {
  return {
    name: '내 가게 매니저', short_name: '가게매니저', description: 'Store OS',
    start_url: '/owner', display: 'standalone', background_color: '#f3f3f3',
    theme_color: '#202426', lang: 'ko',
  };
}
