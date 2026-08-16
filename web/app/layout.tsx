import type { Metadata, Viewport } from 'next';
import { BrandSprite } from '@/components/BrandSprite';
import './globals.css';

export const metadata: Metadata = {
  title: { default: '마이파이소', template: '%s · 마이파이소' },
  description: 'MY PIE, MY BUSINESS — 가게 운영의 다음 행동을 한곳에서 관리합니다',
  manifest: '/manifest.webmanifest',
};

export const viewport: Viewport = { themeColor: '#202426', colorScheme: 'light' };

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="ko">
      <body>
        {/* 🔒 스프라이트는 문서당 한 번만 — 마크마다 인라인하면 gradient id 가 충돌한다. */}
        <BrandSprite />
        {children}
      </body>
    </html>
  );
}
