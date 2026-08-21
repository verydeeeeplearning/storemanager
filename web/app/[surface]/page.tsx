import type { Metadata } from 'next';
import { notFound } from 'next/navigation';
import { AppNav } from '@/components/AppNav';
import { DelegationPolicySurface } from '@/components/DelegationPolicySurface';
import { IncidentOwnerSurface } from '@/components/IncidentOwnerSurface';
import { LiveFeatureSurface } from '@/components/LiveFeatureSurface';
import { ManagerBriefingSurface } from '@/components/ManagerBriefingSurface';
import { SurfaceClient } from '@/components/SurfaceClient';
import { getVerifiedIdentity } from '@/lib/auth';
import { loadManagerBriefing } from '@/lib/manager-server';
import { loadShellIdentity } from '@/lib/shell-identity';
import type { LiveSurfaceKey } from '@/lib/live-feature-types';
import { surfaces, type SurfaceKey } from '@/lib/surfaces';

export const dynamic = 'force-dynamic';

type Props = { params: Promise<{ surface: string }> };

function isSurface(value: string): value is SurfaceKey { return Object.hasOwn(surfaces, value); }
function isLiveSurface(value: SurfaceKey): value is LiveSurfaceKey {
  return ['schedule', 'labor', 'margin', 'grants', 'orders', 'reviews', 'campaigns',
    'monitoring', 'forecast', 'franchise', 'social', 'location'].includes(value);
}

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { surface } = await params;
  return { title: isSurface(surface) ? surfaces[surface].title : '찾을 수 없음' };
}

export default async function SurfacePage({ params }: Props) {
  const { surface } = await params;
  if (!isSurface(surface)) notFound();
  const identity = await getVerifiedIdentity();
  const managerSurface = surface === 'owner' || surface === 'hq';
  const briefing = managerSurface ? await loadManagerBriefing(identity) : null;
  const date = new Intl.DateTimeFormat('ko-KR', {
    timeZone: 'Asia/Seoul',
    year: 'numeric',
    month: 'long',
    day: 'numeric',
    weekday: 'long',
  }).format(new Date());
  // 🔒 `identity.role` 을 그대로 그리면 화면에 `owner` 가 뜬다. 새 셸(`AppShell`)은
  //    `loadShellIdentity` 로 사람 말을 만들고 있었는데 이 구 셸만 원문이었다.
  const role = identity ? (await loadShellIdentity()).role : '로그인 필요';
  const actor = identity?.actorId ?? '확인되지 않은 사용자';
  return (
    <div className="app-shell">
      <AppNav active={surface} />
      <main className="main">
        <header className="topbar">
          <span>{date}</span>
          <div className="identity">
            <div><strong>{actor}</strong><br /><small>{role}</small></div>
            <span className="avatar" aria-hidden="true">{actor.slice(0, 1).toUpperCase()}</span>
          </div>
        </header>
        {surface === 'policies' ? (
          <DelegationPolicySurface definition={surfaces.policies} />
        ) : surface === 'incidents' ? (
          <IncidentOwnerSurface definition={surfaces.incidents} />
        ) : isLiveSurface(surface) ? (
          <LiveFeatureSurface definition={surfaces[surface]} surface={surface} />
        ) : managerSurface ? (
          <ManagerBriefingSurface briefing={briefing} definition={surfaces[surface]} />
        ) : (
          <SurfaceClient surface={surface} definition={surfaces[surface]} />
        )}
      </main>
    </div>
  );
}
