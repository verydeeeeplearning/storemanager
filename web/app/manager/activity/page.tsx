import type { Metadata } from 'next';
import { AgentOwnerShell } from '@/components/AgentOwnerShell';
import { ManagerActivitySurface } from '@/components/ManagerActivitySurface';
import { probeManagerConversations } from '@/lib/manager-server';
import { loadStoreContext } from '@/lib/store-context-server';
import { managerShellGate } from '../shell-gate';

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '활동 기록' };

export default async function ManagerActivityPage() {
  const [probe, { selected }] = await Promise.all([probeManagerConversations(), loadStoreContext()]);
  const gate = await managerShellGate(probe);
  if (gate.kind === 'closed') return gate.page;
  return <AgentOwnerShell active="work" title="활동 기록" subtitle="진행 중인 일과 다음 확인을 살펴봐요"
    role={gate.role} degraded={gate.degraded}>
    <ManagerActivitySurface key={selected?.id ?? 'no-store'} store={selected} />
  </AgentOwnerShell>;
}
