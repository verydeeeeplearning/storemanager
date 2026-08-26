import type { Metadata } from 'next';
import Link from 'next/link';
import { BackLink } from '@/components/BackLink';
import { AppShell } from '@/components/AppShell';
import { ApprovalQueue } from '@/components/ApprovalQueue';
import { GraceBanner } from '@/components/GraceBanner';
import { loadOnboardingStatus } from '@/lib/onboarding-server';
import { loadShellIdentity } from '@/lib/shell-identity';

/**
 * 승인 검토함 — 새 셸 (PLAN_49 M4 잔여).
 *
 * 🔒 **`/approvals` 가 아니라 `/notifications/approvals` 다.** `approvals` 는 구 셸
 *    `app/[surface]` 의 표면 키라, 같은 이름의 정적 라우트를 만들면 구 표면이 **삭제가
 *    아니라 가림**으로 도달 불가가 된다. build·tsc·유닛이 전부 통과하므로 눈에 띄지도
 *    않는다 — `lib/surfaces.test.ts` 의 섀도잉 센서가 이것을 막는다.
 *
 * 알림함 아래에 둔 이유: 알림함이 이미 사건을 긴급·**결정**·대기·정보로 나눈다. 승인은
 * 그 "결정"이므로 1차 내비를 늘리지 않고 결정이 사는 자리에 붙인다.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '승인 검토함' };

export default async function ApprovalsPage() {
  const [identity, status] = await Promise.all([loadShellIdentity(), loadOnboardingStatus()]);

  return (
    <AppShell
      active="notifications"
      title="승인 검토함"
      subtitle="제안 채택·반려 · 실행 승인"
      identity={identity}
      banner={<GraceBanner status={status} />}
    >
      <BackLink href="/notifications" label="알림함" />
      <ApprovalQueue />
    </AppShell>
  );
}
