import type { MetadataRoute } from 'next';

export default function manifest(): MetadataRoute.Manifest {
  return {
    name: '마이파이소', short_name: '마이파이소', description: 'MY PIE, MY BUSINESS',
    start_url: '/owner', display: 'standalone', background_color: '#f3f3f3',
    theme_color: '#202426', lang: 'ko',
  };
}
