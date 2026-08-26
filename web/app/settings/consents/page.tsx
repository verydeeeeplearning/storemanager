import type { Metadata } from 'next';
import { AppShell } from '@/components/AppShell';
import { BackLink } from '@/components/BackLink';
import { ConsentSurface } from '@/components/ConsentSurface';
import { GraceBanner } from '@/components/GraceBanner';
import { getVerifiedIdentity } from '@/lib/auth';
import { loadOnboardingStatus } from '@/lib/onboarding-server';
import { loadShellIdentity } from '@/lib/shell-identity';

/**
 * 동의 관리 — 데모 `W-CONSENT` (PLAN_49 M3 · `_설계브리프` §4.1 E5c).
 *
 * ⚠️ D10 이 지운 것은 **온보딩 동의 절차**(`/v1/consents`)이지 목적별 동의 기록이 아니다.
 *    이 화면이 쓰는 것은 존치된 control plane(`/v1/control/consents`)이며, 조회·철회가
 *    이미 BFF 에 배선돼 있다(`app/api/consents/route.ts`).
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '동의 관리' };

export default async function SettingsConsentsPage() {
  const [identity, status, verified] = await Promise.all([
    loadShellIdentity(),
    loadOnboardingStatus(),
    getVerifiedIdentity(),
  ]);

  /*
    🔒 **이 화면이 할 수 있는 일만 적는다** (리뷰 A-01 · DC-03 ①). 종전 부제는
       `수집 목적별 동의와 철회` 였는데 본사는 고객 기록을 하나도 철회할 수 없다 —
       백엔드가 `subject_id == actor_id` 를 요구한다. 철회가 **본인 기록에 한한다**는
       단서가 없으면 부제가 다시 거짓말이 된다.
  */
  return (
    <AppShell
      active="settings"
      title="고객 동의 기록"
      subtitle="목적별 동의 이력 · 본인 기록만 철회할 수 있습니다"
      identity={identity}
      banner={<GraceBanner status={status} />}
    >
      <BackLink href="/settings" label="설정" />
      {/* 🔒 철회 가능 여부는 **주체 일치**로 갈린다. 신원을 모르면 `null` 을 넘겨 아무것도
          철회할 수 없게 한다 — 모름을 허용으로 접지 않는다. */}
      <ConsentSurface viewerId={verified?.actorId ?? null} />
    </AppShell>
  );
}
