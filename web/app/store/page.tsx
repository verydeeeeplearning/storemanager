import type { Metadata } from 'next';
import Link from 'next/link';
import { AppShell } from '@/components/AppShell';
import { GraceBanner } from '@/components/GraceBanner';
import { featureLabel, isUnlocked, unlockHint } from '@/lib/entitlements';
import { featureScreenOf } from '@/lib/feature-screens';
import { loadEntitlements } from '@/lib/onboarding-server';
import { loadShellIdentity } from '@/lib/shell-identity';
import { loadStoreContext } from '@/lib/store-context-server';

/**
 * 매장 — 기능 5+ 게이트 허브 (PLAN_49 M2 · 데모 `W-STORE` · `42` §1.1 탭3).
 *
 * 🔒 **잠긴 기능을 숨기지 않는다** (`42` §3 · 회의 49:03 합의). 자물쇠와 **해제 조건**을
 *    함께 보여준다 — 숨기면 점주는 "없는 기능"으로 이해하고 해제 조건을 볼 기회가 없다.
 *
 * 🔒 **여기서 판정하지 않는다.** 서버의 `entitlements` 를 그대로 그린다. 프론트가
 *    "결제했으니 열렸겠지"를 계산하면 실제 게이트와 화면이 어긋난다.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '매장' };

export default async function StorePage() {
  // 🔒 **선택된 매장**이다. `stores[0]` 를 쓰면 다점포 점주가 2호점을 영원히 못 본다(`E0`).
  const [identity, { status, selected: store }] = await Promise.all([
    loadShellIdentity(),
    loadStoreContext(),
  ]);
  const entitlements = store ? await loadEntitlements(store.id) : null;

  return (
    <AppShell
      active="store"
      title="매장"
      subtitle={store ? `${store.name} · 기능 5+ 게이트` : '기능 5+ 게이트 허브'}
      identity={identity}
      banner={<GraceBanner status={status} />}
    >
      {!store ? (
        <section className="pending-wiring">
          <p className="pending-wiring-what">아직 등록한 매장이 없습니다.</p>
          <p className="pending-wiring-owner">등록 진행에서 매장을 먼저 등록해 주세요.</p>
        </section>
      ) : entitlements === null ? (
        // 🔒 빈 배열로 떨어뜨리지 않는다 — "잠긴 기능이 없다"로 읽힌다.
        <section className="pending-wiring">
          <p className="pending-wiring-what">기능 상태를 확인하지 못했습니다.</p>
          <p className="pending-wiring-owner">잠시 후 다시 시도해 주세요.</p>
        </section>
      ) : (
        <ul className="gate-list">
          {entitlements.map((item) => {
            const hint = unlockHint(item.state);
            const unlocked = isUnlocked(item.state);
            // 🔒 **열렸을 때만 링크한다.** 잠긴 기능에 링크를 달면 눌러서 들어간 뒤
            //    다시 잠금 문구를 보게 된다 — 해제 조건은 여기서 이미 말했다.
            // 🔒 화면이 없는 기능에도 링크하지 않는다. 없는 곳으로 보내는 링크는
            //    404 가 아니라 **신뢰 손실**이다(§7.5 D-2 가 그 반대 실수였다 — 화면도
            //    링크도 없어 게이트만 열리고 갈 곳이 없었다).
            const screen = unlocked ? featureScreenOf(item.feature) : null;
            return (
              <li key={item.feature} className="gate-row" data-unlocked={unlocked}>
                <div>
                  <b>
                    {screen ? (
                      <Link href={screen.href}>{featureLabel(item.feature)}</Link>
                    ) : (
                      featureLabel(item.feature)
                    )}
                  </b>
                  {/* 🔒 해제 조건을 **숨기지 않는다**. 자물쇠만 그리면 왜 잠겼는지 모른다. */}
                  {hint && <span className="reg-hint">🔒 {hint}</span>}
                </div>
                <span
                  className={`state-badge state-badge--${isUnlocked(item.state) ? 'done' : 'wait'}`}
                >
                  {isUnlocked(item.state) ? '사용 가능' : '잠김'}
                </span>
              </li>
            );
          })}
        </ul>
      )}
    </AppShell>
  );
}
