import type { Metadata } from 'next';
import Link from 'next/link';

import { StaffShell } from '@/components/StaffShell';
import { loadShellIdentity } from '@/lib/shell-identity';
import { staffMoreLinks } from '@/lib/staff-nav';

/**
 * 더보기 `F3a` (`SPEC_화면_배선` §7.2 · 스토리보드 `A-SMORE`).
 *
 * 🔒 **만든 화면만 링크로 둔다.** 아직 없는 화면을 링크로 두면 눌러서 404 가 나고, 직원은 앱이
 *    고장났다고 읽는다. 아직 없는 기능을 따로 적는 "준비 중" 절은 두지 않는다 — 그 절이 이미
 *    열려 있는 공석 지원·철회를 "준비 중" 이라고 말하고 있었다(2026-10-08 PLAN_70 D-36).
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
                    결함이 이 화면에도 있었다). 그래서 `h2` 다. */}
                <h2><Link href={link.href}>{link.label}</Link></h2>
                <span className="reg-hint">{link.description}</span>
              </div>
            </li>
          ))}
        </ul>
      </section>
    </StaffShell>
  );
}
