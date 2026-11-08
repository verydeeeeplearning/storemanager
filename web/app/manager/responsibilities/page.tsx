import type { Metadata } from 'next';
import { BackLink } from '@/components/BackLink';
import { AppShell } from '@/components/AppShell';
import { ManagerResponsibilitiesSurface } from '@/components/ManagerResponsibilitiesSurface';
import { probeManagerConversations } from '@/lib/manager-server';
import { loadStoreContext } from '@/lib/store-context-server';
import { managerShellGate } from '../shell-gate';

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '반복 책임' };

export default async function ManagerResponsibilitiesPage() {
  const [probe, { selected }] = await Promise.all([probeManagerConversations(), loadStoreContext()]);
  const gate = await managerShellGate(probe);
  if (gate.kind === 'closed') return gate.page;
  return <AppShell active="work" title="반복 책임" subtitle="정해진 간격마다 확인하는 일을 살펴보고 멈춰요"
    identity={{ initial: '', role: gate.role }} degraded={gate.degraded}>
    <BackLink href="/manager/work" label="맡긴 일" />
    <ManagerResponsibilitiesSurface key={selected?.id ?? 'no-store'} store={selected} />
  </AppShell>;
}
