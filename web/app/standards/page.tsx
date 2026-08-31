import type { Metadata } from 'next';
import { redirect } from 'next/navigation';

import { AppShell } from '@/components/AppShell';
import { BackLink } from '@/components/BackLink';
import { StandardConfirmation } from '@/components/StandardConfirmation';
import { getVerifiedIdentity } from '@/lib/auth';
import { loadShellIdentity } from '@/lib/shell-identity';
import { loadStoreContext } from '@/lib/store-context-server';

/**
 * 기준 확인 — 임시로 심어 둔 운영 기준을 점주가 자기 것으로 만드는 자리 (`PLAN_61` P6.13).
 *
 * ## 🔴 저작 화면이 **아니다**
 *
 * *"매뉴얼 전체를 편집"* 하는 화면은 정보구조 결정이 필요해 기획(D-1)을 기다린다. 이
 * 화면은 그것을 기다리지 않는다 — 묻는 것이 한 문장뿐이라 구조를 정할 것이 없다.
 *
 * ## 🔒 왜 화면이 따로 있나
 *
 * 이 제품은 기준이 0인 매장에서 켜진다. 업종 기본값을 심어 첫날부터 돌게 만들었지만
 * (`P6.9`), 그 값은 **우리가 지어낸 숫자**다. 사람이 확인하기 전까지는 M1(추정)이라
 * 제품이 그것으로 막지 않는다. 여기가 그 확인이 일어나는 유일한 자리다.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '기준 확인' };

export default async function StandardsPage() {
  const [identity, shellIdentity, context] = await Promise.all([
    getVerifiedIdentity(),
    loadShellIdentity(),
    loadStoreContext(),
  ]);
  if (!identity) redirect('/login');

  return (
    <AppShell
      active="ops"
      title="기준 확인"
      subtitle={
        context.selected
          ? `${context.selected.name} · 임시 기준을 이 매장 기준으로`
          : '임시 기준을 이 매장 기준으로'
      }
      identity={shellIdentity}
    >
      <BackLink href="/ops" label="운영" />
      {/* 🔒 `E0` 스위처가 고른 매장을 넘긴다. 화면이 스스로 `stores[0]` 를 집으면
          다점포 점주가 2호점 기준을 1호점에 세우게 된다 — 오류 없이. */}
      <StandardConfirmation storeId={context.selected?.id ?? null} />
    </AppShell>
  );
}
