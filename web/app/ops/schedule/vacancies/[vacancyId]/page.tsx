import { VacancyCoordination } from '@/components/VacancyCoordination';
import type { Metadata } from 'next';
import Link from 'next/link';

import { AppShell } from '@/components/AppShell';
import { BackLink } from '@/components/BackLink';
import { GraceBanner } from '@/components/GraceBanner';
import { NoStoreYet } from '@/components/NoStoreYet';
import { VacancyFairnessReview } from '@/components/VacancyFairnessReview';
import { getVerifiedIdentity } from '@/lib/auth';
import { loadShellIdentity } from '@/lib/shell-identity';
import { vacancyRequestId } from '@/lib/staff-vacancy';
import { loadStoreContext } from '@/lib/store-context-server';

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '직원 근무 요청 검토' };

export default async function VacancyReviewPage({ params }: { params: Promise<{ vacancyId: string }> }) {
  const [raw, identity, shell] = await Promise.all([params, getVerifiedIdentity(), loadShellIdentity()]);
  const vacancyId = vacancyRequestId(raw.vacancyId);
  if (!vacancyId || !identity || !['owner', 'hq_admin', 'store_manager'].includes(identity.role)) {
    return <main className="login-form-wrap"><section className="login-card">
      <h1>직원 근무 요청 검토</h1>
      <BackLink href={identity?.role === 'staff' ? '/work/schedule' : '/ops/schedule'} label="근무표" />
      {!vacancyId ? <p role="alert">요청 주소를 확인해 주세요.</p>
        : !identity ? <p>로그인이 필요합니다. <Link href="/login">로그인</Link></p>
          : <p role="alert">이 계정으로 점주 검토를 볼 수 없습니다.</p>}
    </section></main>;
  }
  const { status, selected: store } = await loadStoreContext();
  return <AppShell active="ops" title="직원 근무 요청 검토" identity={shell}
    subtitle={store?.name} banner={<GraceBanner status={status} />}>
    <BackLink href="/ops/schedule" label="근무표" />
    {store ? <div key={`${identity.tenantId}:${identity.actorId}:${vacancyId}:${store.id}`}
      ><VacancyCoordination vacancyId={vacancyId} storeId={store.id} />
      <VacancyFairnessReview vacancyId={vacancyId} storeId={store.id} /></div> : <NoStoreYet>매장을 선택하면 직원의 검토 요청을 확인할 수 있습니다.</NoStoreYet>}
  </AppShell>;
}
