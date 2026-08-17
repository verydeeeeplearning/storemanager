import type { Metadata } from 'next';

import { StaffAccount } from '@/components/StaffAccount';
import { StaffShell } from '@/components/StaffShell';
import { loadShellIdentity } from '@/lib/shell-identity';

/**
 * 내 계정 · 소속 `F3c` (`SPEC_화면_배선` §7.3).
 *
 * ⚠️ **스토리보드에 이 화면의 ID 가 없다.** 직원 8장(`A-SHOME`·`A-SATT`·`A-SMORE` …)에
 *    계정 화면이 빠져 있는데, 로그아웃과 소속 확인은 어디엔가 있어야 한다. 다음 스토리보드
 *    개정에서 ID 를 받아야 한다(`/store/incidents` 가 같은 상태다 — `SPEC` §3 주석).
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '내 계정' };

export default async function StaffAccountPage() {
  const identity = await loadShellIdentity();

  return (
    <StaffShell title="내 계정" identity={identity} active="more">
      <StaffAccount role={identity.role} />
      <section className="staff-card">
        {/* 🔒 로그아웃은 **POST** 다. GET 링크로 두면 남의 사이트 이미지 태그 하나로
            로그아웃당한다 — 위험하진 않아도 "앱이 자꾸 로그아웃돼요" 로 돌아온다. */}
        <form action="/auth/signout" method="post" className="actions">
          <button className="button secondary" type="submit">로그아웃</button>
        </form>
      </section>
    </StaffShell>
  );
}
