import type { Metadata } from 'next';
import { notFound } from 'next/navigation';
import { AppNav } from '@/components/AppNav';
import { SurfaceClient } from '@/components/SurfaceClient';
import { surfaceKeys, surfaces, type SurfaceKey } from '@/lib/surfaces';

export const dynamic = 'force-dynamic';

type Props = { params: Promise<{ surface: string }> };

function isSurface(value: string): value is SurfaceKey { return surfaceKeys.includes(value as SurfaceKey); }

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { surface } = await params;
  return { title: isSurface(surface) ? surfaces[surface].title : '찾을 수 없음' };
}

export default async function SurfacePage({ params }: Props) {
  const { surface } = await params;
  if (!isSurface(surface)) notFound();
  return (
    <div className="app-shell">
      <AppNav active={surface} />
      <main className="main">
        <header className="topbar"><span>2026년 7월 13일 · 월요일</span><div className="identity"><div><strong>김사장</strong><br /><small>점주 · 성수 F&amp;B</small></div><span className="avatar">김</span></div></header>
        <SurfaceClient surface={surface} definition={surfaces[surface]} />
      </main>
    </div>
  );
}
