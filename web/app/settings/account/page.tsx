import type { Metadata } from 'next';
import Link from 'next/link';

import { AppShell } from '@/components/AppShell';
import { StaffAccount } from '@/components/StaffAccount';
import { loadShellIdentity } from '@/lib/shell-identity';

/**
 * `E5f` 계정 (스토리보드 `E5f` · `SPEC_화면_배선` §7.10 · `32` §1·§3 · `42` §1.3).
 *
 * ## 설계에서 만들지 **않은** 것 — 전부 백엔드가 없다
 *
 * | 설계 액션 | 왜 없나 |
 * |---|---|
 * | **직원 역할로 전환** · 워크스페이스 전환 | `list_memberships` 가 `role = 호출자의 현재 역할` 로 걸러 돌려준다 — 다른 역할의 멤버십은 **구조적으로 나오지 않는다.** 전환 후보를 세는 것 자체가 불가능하다 |
 * | **회원 탈퇴** | `DELETE /v1/me` 가 없다. 버튼을 달면 누를 때마다 404 이고, 사용자는 자기가 뭘 잘못했다고 생각한다 |
 * | 내가 동의한 권한(명의자) → `D5` | 명의 관계·명의자 동의 전체가 [D10] 으로 소멸 |
 *
 * 🔒 **없는 능력을 버튼으로 그리지 않는다.** 실패하는 버튼은 없는 버튼보다 나쁘다 —
 *    설계서가 아니라 **엔드포인트 코드**가 인가 조건의 정본이다.
 *
 * 🔒 **본문은 `F3c` 와 같은 컴포넌트다.** 점주용을 따로 쓰면 파싱과 403 판정이 두 벌이
 *    되고, 그중 하나는 반드시 403 을 빈 목록으로 접는다.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '계정' };

export default async function OwnerAccountPage() {
  const identity = await loadShellIdentity();

  return (
    <AppShell
      active="settings"
      title="계정"
      subtitle="내 역할과 소속"
      identity={identity}
    >
      <p className="pending-wiring-owner">
        <Link href="/settings">← 설정</Link>
      </p>

      <StaffAccount
        role={identity.role}
        switchNotice="다른 역할로 전환하는 기능은 아직 없습니다 — 서버가 다른 역할의 소속을 돌려주지 않습니다."
      />

      <section className="staff-card">
        <h2 className="staff-card-title">계정 관리</h2>
        {/* 🔒 로그아웃은 **POST** 다. GET 링크로 두면 남의 사이트 이미지 태그 하나로
            로그아웃당한다 — 위험하진 않아도 "앱이 자꾸 로그아웃돼요" 로 돌아온다. */}
        <form action="/auth/signout" method="post" className="actions">
          <button className="button secondary" type="submit">
            로그아웃
          </button>
        </form>
        {/* 🔒 탈퇴 버튼을 만들지 않는다 — 부를 곳이 없다. 없다는 사실을 말하는 편이
            404 나는 버튼보다 낫다. */}
        <p className="reg-hint">
          회원 탈퇴는 아직 앱에서 처리할 수 없습니다. 남은 매장과 구성원 이양 절차가 정해진
          뒤에 열립니다.
        </p>
      </section>
    </AppShell>
  );
}
