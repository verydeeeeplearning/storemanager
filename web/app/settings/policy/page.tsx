import type { Metadata } from 'next';
import { AppShell } from '@/components/AppShell';
import { BackLink } from '@/components/BackLink';
import { DelegationPolicySurface } from '@/components/DelegationPolicySurface';
import { GraceBanner } from '@/components/GraceBanner';
import { ModelSpendCard } from '@/components/ModelSpendCard';
import { loadModelSpendUsage } from '@/lib/model-spend-server';
import { loadOnboardingStatus } from '@/lib/onboarding-server';
import { loadShellIdentity } from '@/lib/shell-identity';

/**
 * 자동 처리 권한 — 데모 `W-POLICY` (PLAN_49 M3 · `_설계브리프` §4.1 E5d).
 *
 * 🔒 **편집 로직을 복제하지 않았다.** 구 `[surface]` 셸이 쓰던 `DelegationPolicySurface` 를
 *    그대로 재사용한다(`definition` 을 넘기지 않아 헤더만 생략). 새 셸용으로 다시 짜면
 *    버전 활성화·CAS 처리 같은 위험한 부분이 두 벌이 되고, 한쪽만 고쳐진다.
 *
 * 🔒 **'이번 달 모델 비용' 칸이 여기에 산다** (PLAN_70 Phase 2 선행 P1). 구 `agent-ops`
 *    화면(Run inspector)에만 있던 칸이고, 그 표면을 정리하면서 같은 정책 블록
 *    (`tenant_policy_quota`)을 쓰는 이 화면으로 옮겼다. 값을 못 읽으면 `0원` 이 아니라
 *    `집계 없음` 이다(`ModelSpendCard`).
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '자동 처리 권한' };

export default async function SettingsPolicyPage() {
  const [identity, status, modelSpendKrw] = await Promise.all([
    loadShellIdentity(),
    loadOnboardingStatus(),
    loadModelSpendUsage(),
  ]);

  return (
    <AppShell
      active="settings"
      title="자동 처리 권한"
      subtitle="기능별로 어디까지 자동으로 할지"
      identity={identity}
      banner={<GraceBanner status={status} />}
    >
      <BackLink href="/settings" label="설정" />
      <ModelSpendCard usageKrw={modelSpendKrw} />
      <DelegationPolicySurface />
    </AppShell>
  );
}
