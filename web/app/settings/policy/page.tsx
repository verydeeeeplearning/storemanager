import type { Metadata } from 'next';
import { AppShell } from '@/components/AppShell';
import { BackLink } from '@/components/BackLink';
import { DelegationPolicySurface } from '@/components/DelegationPolicySurface';
import { GraceBanner } from '@/components/GraceBanner';
import { loadOnboardingStatus } from '@/lib/onboarding-server';
import { loadShellIdentity } from '@/lib/shell-identity';

/**
 * 자동 처리 권한 — 데모 `W-POLICY` (PLAN_49 M3 · `_설계브리프` §4.1 E5d).
 *
 * 🔒 **편집 로직을 복제하지 않았다.** 구 `[surface]` 셸이 쓰던 `DelegationPolicySurface` 를
 *    그대로 재사용한다(`definition` 을 넘기지 않아 헤더만 생략). 새 셸용으로 다시 짜면
 *    버전 활성화·CAS 처리 같은 위험한 부분이 두 벌이 되고, 한쪽만 고쳐진다.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '자동 처리 권한' };

export default async function SettingsPolicyPage() {
  const [identity, status] = await Promise.all([loadShellIdentity(), loadOnboardingStatus()]);

  return (
    <AppShell
      active="settings"
      title="자동 처리 권한"
      subtitle="기능별로 어디까지 자동으로 할지"
      identity={identity}
      banner={<GraceBanner status={status} />}
    >
      <BackLink href="/settings" label="설정" />
      <DelegationPolicySurface />
    </AppShell>
  );
}
