import type { Metadata } from 'next';
import { AppShell } from '@/components/AppShell';
import { GraceBanner } from '@/components/GraceBanner';
import { PendingWiring } from '@/components/PendingWiring';
import { loadOnboardingStatus } from '@/lib/onboarding-server';
import { loadShellIdentity } from '@/lib/shell-identity';

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '설정' };

export default async function Page() {
  const [identity, status] = await Promise.all([loadShellIdentity(), loadOnboardingStatus()]);
  return (
    <AppShell
      active="settings"
      title="설정"
      subtitle="매장 · 구성원 · 정책 · 알림"
      identity={identity}
      banner={<GraceBanner status={status} />}
    >
      <PendingWiring what="설정 허브" owner="PLAN_49 M3" />
    </AppShell>
  );
}
