import type { Metadata } from 'next';
import Link from 'next/link';
import { redirect } from 'next/navigation';

import { AppShell } from '@/components/AppShell';
import { GraceBanner } from '@/components/GraceBanner';
import { MemberInvites } from '@/components/MemberInvites';
import { getVerifiedIdentity } from '@/lib/auth';
import { loadOnboardingStatus } from '@/lib/onboarding-server';
import { loadShellIdentity } from '@/lib/shell-identity';
import { loadStoreContext } from '@/lib/store-context-server';

/**
 * 구성원 · 초대 — 데모 `W-MEMBERS` (PLAN_49 M3 · `_설계브리프` §4.1 E5b · `F0`).
 *
 * ## 🔴 2026-08-17 — 절반이 열렸다
 *
 * 이 화면은 오래 *"명부를 그릴 백엔드가 없다"* 는 사실만 말하는 화면이었다. 그 진단은
 * **여전히 맞다** — `/v1/control/memberships` 는 `user_id=본인 AND role=본인역할` 로 걸러
 * 자기 것만 준다. 명부가 아니다.
 *
 * 바뀐 것은 **초대**다. `F0` 백엔드(`staff_invitations` + 발급·미리보기·수락)가 생겨
 * 여기서 직원·매니저를 실제로 부를 수 있다. 그리고 그것이 **매장 범위 멤버십을 만드는
 * 유일한 경로**라, 이 화면이 없으면 직원 화면 5장은 영원히 도달할 사용자가 없다.
 *
 * 🔒 **명부와 초대를 한 덩어리로 말하지 않는다.** "구성원 관리" 라고 뭉뚱그리면 들어온
 *    사람이 명부를 찾다가 못 찾는다. 있는 것과 없는 것을 각각 말한다.
 *
 * ⚠️ **[R3] 은 더 이상 막지 않는다** — *"일단 수락만 넣자"* (태환 2026-08-17, D-D).
 *    거부는 만들지 않았고, 무시하면 만료되는 것이 곧 거부다.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '구성원 · 초대' };

/** 🔒 매니저는 매니저를 만들 수 없다(D-A: 매니저 임명은 점주 결정). 백엔드도 403 이다. */
const MANAGER_INVITERS = new Set(['owner', 'hq_admin']);

export default async function SettingsMembersPage() {
  const [identity, shellIdentity, status, context] = await Promise.all([
    getVerifiedIdentity(),
    loadShellIdentity(),
    loadOnboardingStatus(),
    loadStoreContext(),
  ]);
  if (!identity) redirect('/login');

  return (
    <AppShell
      active="settings"
      title="구성원 · 초대"
      subtitle="직원 초대와 초대 상태"
      identity={shellIdentity}
      banner={<GraceBanner status={status} />}
    >
      <p className="pending-wiring-owner">
        <Link href="/settings">← 설정</Link>
      </p>

      {/* 🔒 `E0` 스위처가 고른 매장에 초대한다. 화면이 `stores[0]` 를 집으면 다점포 점주가
          2호점 직원을 1호점으로 부르게 된다 — 오류 없이, 그리고 되돌리기 번거롭게. */}
      <MemberInvites
        storeId={context.selected?.id ?? null}
        storeName={context.selected?.name ?? null}
        canInviteManagers={MANAGER_INVITERS.has(identity.role)}
      />

      <section className="pending-wiring">
        {/* 🔒 없는 것을 **명시적으로** 말한다. 초대만 되는 화면에 "구성원 관리" 라고 써 두면
            명부를 찾으러 들어온 사람이 계속 찾는다. */}
        <p className="pending-wiring-what">
          구성원 명부(이미 합류한 사람 목록)는 아직 조회할 수 없습니다 — 서버가 돌려주는 것은
          본인의 권한뿐입니다.
        </p>
        <p className="pending-wiring-owner">
          테넌트 명부 조회가 생기면 이 화면에서 함께 보입니다. 지금 확인할 수 있는 것:{' '}
          <b>{shellIdentity.name}</b> · {shellIdentity.role}
        </p>
      </section>
    </AppShell>
  );
}
