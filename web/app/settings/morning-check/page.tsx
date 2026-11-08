import type { Metadata } from 'next';
import { AppShell } from '@/components/AppShell';
import { BackLink } from '@/components/BackLink';
import { GraceBanner } from '@/components/GraceBanner';
import { MorningCheckSettings } from '@/components/MorningCheckSettings';
import { loadStoreContext } from '@/lib/store-context-server';
import { getVerifiedIdentity } from '@/lib/auth';
import { selectedStoreFirst } from '@/lib/store-context';
import { StoreScopedForm } from '@/components/StoreScopedForm';
import { loadShellIdentity } from '@/lib/shell-identity';

/**
 * 아침 점검 설정 — `W-MORNING-CHECK` (PLAN_70 7.8 · 사용자 결정 D2-10).
 *
 * 🔒 **설정 허브 안에 둔다.** 아침 점검을 켤지, 몇 시에 할지, 한 달에 얼마까지 쓸지는 매장마다
 *    한 번 정해 두고 가끔 바꾸는 설정이다. 그래서 매니저 업무 화면이 아니라 같은 묶음의
 *    `/settings/policy` 와 같은 `AppShell` 을 쓴다. 진입 링크는 설정 허브 레지스트리(`settings-nav`)
 *    가 소유한다.
 *
 * 🔒 **값은 운영자가 아니라 점주가 정한다.** 기본은 꺼짐이고, 이 화면은 시각과 한도의 기본값을
 *    만들지 않는다. 권한이 없는 계정의 안내, 기능이 닫혀 있을 때의 안내, 읽기 전용 표시는 모두
 *    `MorningCheckSettings` 가 서버 응답(`can_change`, `feature_available`)을 따라 그린다.
 *
 * 🔒 매장 이름은 온보딩 상태에서 가져온다. 설정 응답에는 매장 ID 만 있다.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '아침 점검' };

export default async function SettingsMorningCheckPage() {
  const [identity, { status, stores, selected }, verified] = await Promise.all([loadShellIdentity(), loadStoreContext(), getVerifiedIdentity()]);

  return (
    <AppShell
      active="settings"
      title="아침 점검"
      subtitle="켜기, 점검 시각, 월 비용 한도를 직접 정합니다"
      identity={identity}
      banner={<GraceBanner status={status} />}
    >
      <BackLink href="/settings" label="설정" />
      <StoreScopedForm key={`${verified?.tenantId}:${verified?.actorId}:${verified?.role}:${selected?.id ?? 'none'}`}>
        <MorningCheckSettings stores={selectedStoreFirst(stores, selected?.id ?? null).map((store) => ({ id: store.id, name: store.name }))} />
      </StoreScopedForm>
    </AppShell>
  );
}
