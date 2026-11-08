import type { Metadata } from 'next';
import { AppShell } from '@/components/AppShell';
import { BillingPanel } from '@/components/BillingPanel';
import { GraceBanner } from '@/components/GraceBanner';
import { StoreRegistrationBoard } from '@/components/StoreRegistrationBoard';
import { loadIndustryOptions, loadOnboardingStatus } from '@/lib/onboarding-server';
import { loadShellIdentity } from '@/lib/shell-identity';

/**
 * 등록 진행 보드 (PLAN_49 M2 · `31` §2 · 데모 `W-ONB4`).
 *
 * 🔒 **한 매장의 지연이 다른 매장을 차단하지 않는다** — `31` §2 가 rev2 에서 살려낸
 *    원칙이다. 그래서 이 화면은 위저드가 아니라 **보드**다: 매장마다 자기 상태와 자기
 *    다음 행동을 갖는다.
 *
 * 🔒 **상태를 못 읽으면 등록 폼도 열지 않는다.** 상태 없이 폼만 그리면 이미 등록한
 *    매장을 모른 채 다시 등록하게 된다 — 과금이 매장 단위라 그게 곧 이중 청구다.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '등록 진행' };

export default async function OnboardingPage() {
  const [identity, status, industries] = await Promise.all([
    loadShellIdentity(),
    loadOnboardingStatus(),
    loadIndustryOptions(),
  ]);

  return (
    <AppShell
      active="onboarding"
      title="등록 진행"
      subtitle="매장별 등록 상태 — 한 매장의 지연이 다른 매장을 막지 않습니다"
      identity={identity}
      banner={<GraceBanner status={status} startCta={false} />}
    >
      {status ? (
        <>
          <StoreRegistrationBoard
            billing={<BillingPanel state={status.billingState} billableStores={status.billableStores} />}
            stores={status.stores}
            industries={industries}
            paid={status.billingState === 'PAYMENT_ACTIVE'}
          />
        </>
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
