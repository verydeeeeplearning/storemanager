import type { Metadata } from 'next';
import Link from 'next/link';
import { BackLink } from '@/components/BackLink';

import { AppShell } from '@/components/AppShell';
import { GraceBanner } from '@/components/GraceBanner';
import { InspectionSession } from '@/components/InspectionSession';
import { OperationSessionScopeGate } from '@/components/OperationSessionScopeGate';
import { NoStoreYet } from '@/components/NoStoreYet';
import { getVerifiedIdentity } from '@/lib/auth';
import { loadShellIdentity } from '@/lib/shell-identity';
import { loadStoreContext } from '@/lib/store-context-server';
import { isDistributionId } from '@/lib/operation-distributions';
import { notFound } from 'next/navigation';

/**
 * 점검 세션 상세 — F02 `W-CHK` 계열 (PLAN_54 C5 Phase 3).
 *
 * ## 🔴 이 화면이 없어서 생긴 일
 *
 * F02 백엔드는 완비돼 있고 BFF 도 7경로를 연결해 뒀는데 **쓰는 화면이 0장**이었다.
 * `/ops/checklist-status` 는 다른 서비스(`/v1/operations/daily-status`)를 읽는 **읽기 전용**
 * 보드라, 화면에 *"예외 판정과 면제는 점주가 승인해야 반영됩니다"* 라고 적어 두고도
 * 면제할 자리가 없었다.
 *
 * 🔒 명시 storeId는 허가된 매장 목록으로 검증하고, 현재 매장과 다르면 전환 후 표시한다.
 *    쿼리가 없으면 E0 스위처의 선택을 유지한다. `stores[0]` 를 집으면 다점포 점주가 2호점
 *    점검을 열었을 때 1호점 범위로 질의해 403 을 본다 — 그리고 그 403 은 인가 결함과
 *    구별되지 않는다.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '점검 상세' };

export default async function InspectionSessionPage({
  params,
  searchParams,
}: {
  params: Promise<{ sessionId: string }>;
  searchParams?: Promise<{ storeId?: string | string[] }>;
}) {
  const [{ sessionId }, identity, verifiedIdentity, context, query] = await Promise.all([
    params,
    loadShellIdentity(),
    getVerifiedIdentity(),
    loadStoreContext(),
    searchParams ?? Promise.resolve({ storeId: undefined }),
  ]);
  const { status } = context;
  const store = query.storeId === undefined ? context.selected
    : isDistributionId(query.storeId) ? context.stores.find((item) => item.id === query.storeId) : null;
  if (query.storeId !== undefined && !store) notFound();
  const scopeMismatch = store && store.id !== context.selected?.id;

  return (
    <AppShell
      active="ops"
      title="점검 상세"
      subtitle={scopeMismatch ? `${context.selected?.name ?? '선택한 매장 없음'} · 다른 매장 점검 열기` : store ? store.name : '점검 항목과 조치'}
      identity={identity}
      banner={<GraceBanner status={status} />}
    >
      <BackLink href="/ops/checklist-status" label="체크리스트 현황" />

      {store && scopeMismatch ? <OperationSessionScopeGate currentName={context.selected?.name ?? null} target={store} /> : store ? (
        <InspectionSession key={`${store.id}:${sessionId}`} sessionId={sessionId} storeId={store.id} canManage={['owner','hq_admin','store_manager'].includes(verifiedIdentity?.role ?? '')} canSubmitEvidence={['owner','hq_admin','store_manager','staff'].includes(verifiedIdentity?.role ?? '')} />
      ) : (
        /* 🔒 매장이 없으면 **부르지 않는다.** 빈 storeId 로 질의하면 400 이 뜨고, 화면은
            "매장을 다시 선택해 주세요" 라고 말하는데 사용자에게는 고를 매장이 없다. */
        <NoStoreYet>
          <Link href="/onboarding">등록 진행</Link>에서 매장을 먼저 등록해 주세요.
        </NoStoreYet>
      )}
    </AppShell>
  );
}
