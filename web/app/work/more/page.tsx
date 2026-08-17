import type { Metadata } from 'next';
import Link from 'next/link';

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
                <h3><Link href={link.href}>{link.label}</Link></h3>
                <span className="reg-hint">{link.description}</span>
              </div>
            </li>
          ))}
        </ul>
      </section>

      <section className="staff-card">
        <h2 className="staff-card-title">아직 준비 중</h2>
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
      </section>
    </StaffShell>
  );
}
