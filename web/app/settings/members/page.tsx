import type { Metadata } from 'next';
import Link from 'next/link';
import { AppShell } from '@/components/AppShell';
import { GraceBanner } from '@/components/GraceBanner';
import { loadOnboardingStatus } from '@/lib/onboarding-server';
import { SETTINGS_ENTRIES } from '@/lib/settings-nav';
import { loadShellIdentity } from '@/lib/shell-identity';

/**
 * 구성원 · 초대 — 데모 `W-MEMBERS` (PLAN_49 M3 · `_설계브리프` §4.1 E5b).
 *
 * 🔴 **이 화면은 비어 있는 것이 정직한 상태다.** 명부를 그릴 백엔드가 없다:
 *    `/v1/control/memberships` 는 `user_id=본인 AND role=본인역할 AND status='active'` 로
 *    걸러 **자기 자신의 멤버십만** 돌려준다(`control_plane.py:137-147`, 2026-08-17 실측).
 *    그 위에 "구성원 1명"을 그리면 **명부가 있다는 거짓말**이 된다.
 *
 * 🔒 그래서 사유와 **해제 조건**을 말한다. 이 문구의 출처는 `settings-nav` 레지스트리이며,
 *    거기 하나로 허브와 이 화면이 같은 말을 한다 — 두 군데 적으면 한쪽만 갱신된다.
 *
 * ⚠️ 초대 거부 로직은 정책 미결이다([R3] · `71_정책_결정_대기목록.md:87`). 명부 조회가
 *    생겨도 초대는 그 결정 뒤다 — 두 게이트를 하나로 접지 마라.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '구성원 · 초대' };

const ENTRY = SETTINGS_ENTRIES.find((item) => item.id === 'members');

export default async function SettingsMembersPage() {
  const [identity, status] = await Promise.all([loadShellIdentity(), loadOnboardingStatus()]);
  const blocked = ENTRY?.state.kind === 'blocked' ? ENTRY.state : null;

  return (
    <AppShell
      active="settings"
      title="구성원 · 초대"
      subtitle="함께 일하는 사람과 역할"
      identity={identity}
      banner={<GraceBanner status={status} />}
    >
      <section className="pending-wiring">
        <p className="pending-wiring-what">
          {blocked?.reason ?? '구성원 명부를 아직 조회할 수 없습니다.'}
        </p>
        <p className="pending-wiring-owner">{blocked?.unblock ?? ''}</p>
        <p className="pending-wiring-owner">
          지금 확인할 수 있는 것: <b>{identity.name}</b> · {identity.role}
        </p>
        <p className="pending-wiring-owner">
          <Link href="/settings">설정으로 돌아가기</Link>
        </p>
      </section>
    </AppShell>
  );
}
