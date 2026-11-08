import type { Metadata } from 'next';
import Link from 'next/link';
import { BackLink } from '@/components/BackLink';
import { notFound } from 'next/navigation';

import { AppShell } from '@/components/AppShell';
import { GraceBanner } from '@/components/GraceBanner';
import { StoreDetailPanel } from '@/components/StoreDetailPanel';
import { loadOnboardingStatus } from '@/lib/onboarding-server';
import { loadShellIdentity } from '@/lib/shell-identity';
import { findStore } from '@/lib/store-detail';

/**
 * `C7a` 업장 Item 상세 (스토리보드 `C7a` · `SPEC_화면_배선` §7.9 · `31` §3).
 *
 * 🔒 **전용 단건 엔드포인트가 없다.** `GET /v1/onboarding/status` 의 목록에서 골라 편다.
 *    없는 id 는 빈 화면이 아니라 **404** 다 — 빈 화면으로 두면 "이 매장은 아직 아무것도
 *    없다"로 읽힌다.
 *
 * 🔒 **상태를 못 읽으면 상세도 열지 않는다.** 상태 없이 상세를 그리면 잠금 사유·해제
 *    조건이 전부 빠진 껍데기가 되고, 그것은 "막는 것이 없다"로 보인다.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '업장 상세' };

export default async function StoreDetailPage({
  params,
}: {
  params: Promise<{ storeId: string }>;
}) {
  const { storeId } = await params;
  const [identity, status] = await Promise.all([loadShellIdentity(), loadOnboardingStatus()]);
  const store = status ? findStore(status.stores, storeId) : null;

  if (status && !store) notFound();

  return (
    <AppShell
      active="onboarding"
      title="업장 상세"
      subtitle={store ? store.name : '등록 진행 중인 매장'}
      identity={identity}
      banner={<GraceBanner status={status} startCta={false} />}
    >
      <BackLink href="/onboarding" label="등록 진행" />
      {status && store ? (
        <StoreDetailPanel store={store} paid={status.billingState === 'PAYMENT_ACTIVE'} />
      ) : (
        <section className="pending-wiring">
          <p className="pending-wiring-what">등록 상태를 불러오지 못했습니다.</p>
          <p className="pending-wiring-owner">
            잠시 후 다시 시도해 주세요. 이미 추가한 매장은 그대로 보관되어 있습니다.
          </p>
        </section>
      )}
    </AppShell>
  );
}
