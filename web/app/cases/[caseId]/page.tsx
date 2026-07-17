import type { Metadata } from 'next';
import Link from 'next/link';
import { notFound } from 'next/navigation';

import { AppNav } from '@/components/AppNav';
import { ManagerCaseDetailSurface } from '@/components/ManagerCaseDetailSurface';
import { getVerifiedIdentity } from '@/lib/auth';
import { managerCaseId } from '@/lib/manager-bff';
import { loadManagerCase } from '@/lib/manager-server';

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '운영 케이스' };

type Props = { params: Promise<{ caseId: string }> };

export default async function ManagerCasePage({ params }: Props) {
  const caseId = managerCaseId((await params).caseId);
  if (!caseId) notFound();
  const identity = await getVerifiedIdentity();
  const bundle = await loadManagerCase(identity, caseId);
  const active = identity?.role === 'hq_admin' ? 'hq' : 'owner';

  return (
    <div className="app-shell">
      <AppNav active={active} />
      <main className="main">
        <header className="topbar">
          <Link href={`/${active}`}>← 오늘의 운영으로</Link>
          <div className="identity"><strong>{identity?.actorId ?? '로그인 필요'}</strong></div>
        </header>
        {bundle ? (
          <ManagerCaseDetailSurface bundle={bundle} />
        ) : (
          <section className="briefing-unavailable" role="status">
            <p className="eyebrow">Case unavailable</p>
            <h1>케이스를 불러오지 못했습니다</h1>
            <p>접근 권한, 매장 범위 또는 운영 API 연결을 확인해 주세요. 존재 여부는 별도로 노출하지 않습니다.</p>
          </section>
        )}
      </main>
    </div>
  );
}
