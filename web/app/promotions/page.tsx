import type { Metadata } from 'next';
import { redirect } from 'next/navigation';

import { AppShell } from '@/components/AppShell';
import { BackLink } from '@/components/BackLink';
import { PromotionReview } from '@/components/PromotionReview';
import { getVerifiedIdentity } from '@/lib/auth';
import { loadShellIdentity } from '@/lib/shell-identity';

/**
 * 자율도 승급 검토함 (`PLAN_61` P8.3/8.4 · Exit `S7`).
 *
 * ## 🔴 숫자에 갈 곳을 만든다
 *
 * 대시보드가 **승급 대기 N** 을 보여 주는데(그 숫자는 백엔드가 실제로 센다) 목록도 결정
 * 표면도 없었다. 점주는 *"N 건이 당신을 기다립니다"* 를 읽고 아무 데도 갈 수 없었다.
 *
 * ## 🔒 매장 선택이 필요 없다
 *
 * `autonomy_state` 의 키는 `(tenant_id, capability)` 다 — 매장이 아니라 **테넌트** 단위다.
 * 그래서 `E0` 스위처를 읽지 않는다. 기준 확인(`/standards`)이 매장 단위인 것과 다르다.
 *
 * ## 🔴 지금은 선택이 기록만 된다 (2026-10-08 PLAN_70 D-42)
 *
 * 승인이 쓰는 `autonomy_state` 를 읽는 코드가 없어서 맡기기로 해도 에이전트가 사람 확인 없이
 * 판단하는 범위는 바뀌지 않는다. 부제가 "매번 확인할지, 맡길지 정합니다" 라고 말하면 정하는
 * 순간 효력이 생긴다고 읽히므로 "기록합니다" 로 고쳤다. 읽는 쪽은 PLAN_70 Phase 5 에서 다시 정한다.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '에이전트에게 맡기기' };

export default async function PromotionsPage() {
  const [identity, shellIdentity] = await Promise.all([
    getVerifiedIdentity(),
    loadShellIdentity(),
  ]);
  if (!identity) redirect('/login');

  return (
    <AppShell
      active="ops"
      title="에이전트에게 맡기기"
      subtitle="맡길지 계속 확인할지 기록합니다"
      identity={shellIdentity}
    >
      <BackLink href="/ops" label="운영" />
      <PromotionReview />
    </AppShell>
  );
}
