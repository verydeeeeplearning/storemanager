import type { Metadata } from 'next';
import { AppShell } from '@/components/AppShell';
import { BackLink } from '@/components/BackLink';
import { BillingPanel } from '@/components/BillingPanel';
import { GraceBanner } from '@/components/GraceBanner';
import { loadOnboardingStatus } from '@/lib/onboarding-server';
import { loadShellIdentity } from '@/lib/shell-identity';
import { loadBillingDetails } from '@/lib/billing-server';

/**
 * 결제 · 구독 — 데모 `W-BILLING` (PLAN_49 M3).
 *
 * 🔒 **패널은 하나뿐이다.** 같은 `BillingPanel` 을 `/onboarding` 과 여기서 함께 쓴다 —
 *    설정용으로 따로 그리면 과금 대상 수 같은 숫자가 두 화면에서 갈라진다.
 *
 * 🔒 상태를 못 읽으면 **그리지 않는다.** 결제 상태를 모르는 채로 "체험 중"을 그리면
 *    이미 만료된 점주에게 열린 화면을 보여주게 된다.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '결제 · 구독' };

export default async function SettingsBillingPage() {
  const [identity, status, subscription] = await Promise.all([
    loadShellIdentity(), loadOnboardingStatus(), loadBillingDetails(),
  ]);

  /*
    🔴 **부제와 본문이 같은 사실을 두 번 말했다** (리뷰 A-08) — 본문 4줄 중 둘이
       `과금 대상 12곳` / `결제가 등록돼 있습니다. 과금 대상 매장 12곳.` 이었다.
       숫자는 본문이 상태와 함께 말하므로 부제는 이 화면이 무엇인지만 적는다.
  */
  return (
    <AppShell
      active="settings"
      title="결제 · 구독"
      subtitle="결제 상태와 과금 대상"
      identity={identity}
      banner={<GraceBanner status={status} />}
    >
      <BackLink href="/settings" label="설정" />
      {status === null ? (
        <section className="pending-wiring">
          <p className="pending-wiring-what">결제 상태를 확인하지 못했습니다.</p>
          <p className="pending-wiring-owner">잠시 후 다시 시도해 주세요.</p>
        </section>
      ) : (
        <BillingPanel state={status.billingState} billableStores={status.billableStores}
          subscription={subscription} />
      )}
    </AppShell>
  );
}
