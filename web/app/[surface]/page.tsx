import type { Metadata } from 'next';
import { notFound } from 'next/navigation';
import { AppShell } from '@/components/AppShell';
import { BackLink } from '@/components/BackLink';
import { DelegationPolicySurface } from '@/components/DelegationPolicySurface';
import { IncidentOwnerSurface } from '@/components/IncidentOwnerSurface';
import { LiveFeatureSurface } from '@/components/LiveFeatureSurface';
import { ManagerBriefingSurface } from '@/components/ManagerBriefingSurface';
import { SurfaceClient } from '@/components/SurfaceClient';
import { getVerifiedIdentity } from '@/lib/auth';
import { loadManagerBriefing } from '@/lib/manager-server';
import { loadShellIdentity } from '@/lib/shell-identity';
import { primaryNav } from '@/lib/nav';
import { surfaceHub } from '@/lib/surface-hub';
import { LIVE_FEATURE_FETCHABLE, type LiveFetchableSurface } from '@/lib/live-feature-types';
import { surfaces, type SurfaceKey } from '@/lib/surfaces';

/**
 * 심화 화면 22장 (PLAN_60 P6.2 · A12).
 *
 * 🔴 **여기가 제품 셸의 마지막 예외였다.** 다른 24개 페이지가 전부 `AppShell` 을 쓰는
 *    동안 이 라우트만 구 셸(`AppNav` + `.topbar`)이었고, 그래서 여기 사는 22장에는
 *    **매장 전환기가 없었다** — `AppShell` 이 스스로 경고한 상태 그대로다:
 *    *"27개 화면 중 하나는 반드시 잊고, 그 화면만 스위처 없이 늘 1호점을 보여 준다."*
 *    다점포 점주에게 `/labor`(인건비)는 늘 1호점이었고, **오류는 나지 않았다.**
 *
 * 🔒 **제목은 셸이 소유한다.** 본문 컴포넌트 다섯이 각자 `<h1>` 을 그리고 있었으므로
 *    그대로 얹으면 같은 제목이 두 번 뜬다. `shellOwnsHeading` 으로 본문의 `<h1>` 만
 *    빼고 eyebrow·요약은 남긴다 — `· 실시간` 처럼 그 줄에만 있는 신호가 있다.
 */

export const dynamic = 'force-dynamic';

type Props = { params: Promise<{ surface: string }> };

function isSurface(value: string): value is SurfaceKey {
  return Object.hasOwn(surfaces, value);
}

// 🔴 예전에는 이 자리에 같은 12개가 **손으로 적힌 배열**로 있었다. 목록이 둘이면
//    다음 화면을 더할 때 한쪽만 고쳐지고 둘 다 맞아 보인다 — 이제 정본은
//    `live-feature-types.ts` 하나다(`[[sync-list-cannot-count-itself]]`).
function isLiveSurface(value: SurfaceKey): value is LiveFetchableSurface {
  return (LIVE_FEATURE_FETCHABLE as readonly string[]).includes(value);
}

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { surface } = await params;
  return { title: isSurface(surface) ? surfaces[surface].title : '찾을 수 없음' };
}

export default async function SurfacePage({ params }: Props) {
  const { surface } = await params;
  if (!isSurface(surface)) notFound();
  const managerSurface = surface === 'owner' || surface === 'hq';
  const [identity, shellIdentity] = await Promise.all([
    getVerifiedIdentity(),
    loadShellIdentity(),
  ]);
  const briefing = managerSurface ? await loadManagerBriefing(identity) : null;
  const definition = surfaces[surface];
  // 🔒 **셸에 얹은 순간 되돌아가는 길이 필요해졌다.** 구 셸에서는 이 22장이 레일이
  //    가리키는 최상위처럼 서 있었지만, 이제는 허브 아래 화면이다 — `back-link.test.ts`
  //    가 그 자리에서 빨개져 알려 줬다(리뷰 A-05: 같은 깊이인데 어떤 화면엔 있고
  //    어떤 화면엔 없던 것이 원래 문제였다).
  const hub = surfaceHub(surface);
  const hubLabel = primaryNav.find((item) => item.key === hub)?.label ?? '오늘';
  return (
    <AppShell active={hub} title={definition.title} identity={shellIdentity}>
      <BackLink href={`/${hub}`} label={hubLabel} />
      {surface === 'policies' ? (
        <DelegationPolicySurface definition={definition} shellOwnsHeading />
      ) : surface === 'incidents' ? (
        <IncidentOwnerSurface definition={definition} shellOwnsHeading />
      ) : isLiveSurface(surface) ? (
        <LiveFeatureSurface definition={definition} surface={surface} shellOwnsHeading />
      ) : managerSurface ? (
        <ManagerBriefingSurface briefing={briefing} definition={definition} shellOwnsHeading />
      ) : (
        <SurfaceClient surface={surface} definition={definition} shellOwnsHeading />
      )}
    </AppShell>
  );
}
