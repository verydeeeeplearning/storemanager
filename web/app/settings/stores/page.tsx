import type { Metadata } from 'next';
import Link from 'next/link';
import { AppShell } from '@/components/AppShell';
import { GraceBanner } from '@/components/GraceBanner';
import { loadOnboardingStatus, loadStoreHistory } from '@/lib/onboarding-server';
import { isMapConfirmed, STORE_STATE_LABEL } from '@/lib/onboarding-status';
import { loadShellIdentity } from '@/lib/shell-identity';
import { historyStepLabel, historyStepMoment } from '@/lib/store-history';

/**
 * 업장 관리 — 데모 `W-STORES` (PLAN_49 M3 · `_설계브리프` §4.1 E5a).
 *
 * 🔒 **지도 확인 상태를 등록 상태와 섞지 않는다.** `mapState` 는 "이 좌표가 맞는가"이고
 *    `onboardingState` 는 "이 매장이 살아 있는가"다. 하나로 합치면 지도만 못 붙은 매장이
 *    미등록으로 보이고, 점주는 멀쩡한 매장을 다시 등록한다.
 *
 * 🔒 상태를 못 읽으면 **빈 목록으로 떨어뜨리지 않는다** — "매장이 없다"로 읽힌다.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '업장 관리' };

export default async function SettingsStoresPage() {
  const [identity, status, history] = await Promise.all([
    loadShellIdentity(),
    loadOnboardingStatus(),
    loadStoreHistory(),
  ]);

  return (
    <AppShell
      active="settings"
      title="업장 관리"
      subtitle={status ? `등록 ${status.stores.length}곳 · 과금 대상 ${status.billableStores}곳` : '매장과 지도 확인 상태'}
      identity={identity}
      banner={<GraceBanner status={status} />}
    >
      {status === null ? (
        <section className="pending-wiring">
          <p className="pending-wiring-what">매장 상태를 확인하지 못했습니다.</p>
          <p className="pending-wiring-owner">잠시 후 다시 시도해 주세요.</p>
        </section>
      ) : status.stores.length === 0 ? (
        <section className="pending-wiring">
          <p className="pending-wiring-what">아직 등록한 매장이 없습니다.</p>
          <p className="pending-wiring-owner">
            <Link href="/onboarding">등록 진행</Link>에서 첫 매장을 등록해 주세요.
          </p>
        </section>
      ) : (
        <ul className="gate-list">
          {status.stores.map((store) => (
            <li key={store.id} className="gate-row" data-unlocked={isMapConfirmed(store)}>
              <div>
                <b>{store.name}</b>
                <span className="reg-hint">{store.address ?? '주소 미확인'}</span>
                {/* 🔒 확정 판정은 `isMapConfirmed` 하나가 한다 — 여기서 다시 묻지 않는다. */}
                {!isMapConfirmed(store) && (
                  <span className="reg-hint">
                    🔒 지도 확인 전입니다 — <Link href="/onboarding">등록 진행</Link>에서 위치를
                    확인해 주세요.
                  </span>
                )}
              </div>
              <span className={`state-badge state-badge--${isMapConfirmed(store) ? 'done' : 'wait'}`}>
                {STORE_STATE_LABEL[store.onboardingState] ?? store.onboardingState}
              </span>
              {/* 🔴 **등록 이력** (PLAN_54 C4 Phase 7). 그 전에는 현재 상태 한 글자가
                  전부였다 — 점주가 "왜 아직 안 열렸나" 라고 물어도 어디서 멈췄는지
                  보여 줄 것이 없었다.
                  🔒 이력 없음(`[]`)과 못 불러옴(`null`)을 갈라 그린다. 이력이 없는 것은
                     이 기능 **이전에** 등록된 매장이라는 뜻이지 장애가 아니다. */}
              {history === null ? null : (history[store.id]?.length ?? 0) === 0 ? (
                <span className="reg-hint">
                  등록 이력이 없습니다 — 이 기능이 생기기 전에 등록된 매장입니다.
                </span>
              ) : (
                <ol className="reg-hint" aria-label={`${store.name} 등록 이력`}>
                  {history[store.id].map((step) => (
                    <li key={`${step.eventType}-${step.occurredAt}-${step.toState}`}>
                      {historyStepMoment(step)} · {historyStepLabel(step)}
                    </li>
                  ))}
                </ol>
              )}
            </li>
          ))}
        </ul>
      )}
    </AppShell>
  );
}
