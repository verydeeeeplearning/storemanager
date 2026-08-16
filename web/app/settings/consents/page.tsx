import type { Metadata } from 'next';
import { AppShell } from '@/components/AppShell';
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

  return (
    <AppShell
      active="settings"
      title="동의 관리"
      subtitle="수집 목적별 동의와 철회"
      identity={identity}
      banner={<GraceBanner status={status} />}
    >
      {/* 🔒 철회 가능 여부는 **주체 일치**로 갈린다. 신원을 모르면 `null` 을 넘겨 아무것도
          철회할 수 없게 한다 — 모름을 허용으로 접지 않는다. */}
      <ConsentSurface viewerId={verified?.actorId ?? null} />
    </AppShell>
  );
}
