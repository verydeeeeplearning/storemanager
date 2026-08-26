import type { Metadata } from 'next';
import Link from 'next/link';

import { PendingWiring } from '@/components/PendingWiring';
import { StaffShell } from '@/components/StaffShell';
import { loadShellIdentity } from '@/lib/shell-identity';
import { staffMoreLinks, staffPending } from '@/lib/staff-nav';

/**
 * 더보기 `F3a` (`SPEC_화면_배선` §7.2 · 스토리보드 `A-SMORE`).
 *
 * 🔒 **아직 못 만든 것을 숨기지 않는다.** 숨기면 직원은 "이 앱에는 없는 기능" 으로 이해하고
 *    근무표를 계속 종이와 단톡방에서 찾는다. 사유를 적어 두면 적어도 점주에게 무엇을
 *    물어야 할지는 안다. 같은 규칙을 `/store` 게이트 허브와 `/settings` 가 이미 쓴다.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '더보기' };

export default async function StaffMorePage() {
  const identity = await loadShellIdentity();

  return (
    <StaffShell title="더보기" identity={identity} active="more">
      <section className="staff-card">
        <ul className="gate-list">
          {staffMoreLinks.map((link) => (
            <li className="gate-row" data-unlocked key={link.href}>
              <div>
                {/* 🔴 `h3` 였다 — `h1` 다음이라 **한 단을 건너뛰었다**(리뷰 D-09 와 같은
                    결함이 이 화면에도 있었다). 아래 '아직 준비 중' 절이 `h2` 이므로,
                    이 카드의 항목들도 같은 층이어야 순서가 성립한다. */}
                <h2><Link href={link.href}>{link.label}</Link></h2>
                <span className="reg-hint">{link.description}</span>
              </div>
            </li>
          ))}
        </ul>
      </section>

      {/*
        🔴 **점선 표시의 생산자가 이 제품에 하나도 없었다** (PLAN_59 Phase 9 · 리뷰 F-08).
           `.pending-wiring[data-pending] { border-style: dashed }` 는 *"이건 아직 만들지
           않았다"* 를 뜻하는데 그것을 다는 `PendingWiring` 을 아무도 부르지 않아서, 완성
           기능과 미완이 **화면에서 똑같이 생겼다.**

        🔒 여기가 제품에서 그 뜻이 참인 유일한 자리다 — 이 목록은 실제로 아직 없는 것들이다.
           반대로 *"아직 등록한 매장이 없습니다"* 같은 자리는 **만들어져 있고 볼 것이 없을**
           뿐이라 실선으로 남는다(`NoStoreYet`).
      */}
      <PendingWiring
        what="아직 준비 중"
        owner="여기 있는 것들은 아직 만들지 않았습니다. 필요하면 점주에게 알려 주세요."
      >
        <ul className="gate-list">
          {staffPending.map((item) => (
            <li className="gate-row" key={item.label}>
              <div>
                <h3>{item.label}</h3>
                <span className="reg-hint">{item.reason}</span>
              </div>
              <span className="state-badge state-badge--wait">준비 중</span>
            </li>
          ))}
        </ul>
      </PendingWiring>
    </StaffShell>
  );
}
