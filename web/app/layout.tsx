import type { Metadata, Viewport } from 'next';
import './globals.css';

export const metadata: Metadata = {
  title: { default: '내 가게 매니저', template: '%s · 내 가게 매니저' },
  description: '가게 운영의 다음 행동을 한곳에서 관리하는 Store OS',
  manifest: '/manifest.webmanifest',
};

export const viewport: Viewport = { themeColor: '#202426', colorScheme: 'light' };

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="ko"><body>{children}</body></html>;
}
