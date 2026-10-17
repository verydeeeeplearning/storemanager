import type { Metadata } from 'next';
import Link from 'next/link';

import { AgentOwnerShell } from '@/components/AgentOwnerShell';
import { ManagerMemoryPanel } from '@/components/ManagerMemoryPanel';
import { getVerifiedIdentity } from '@/lib/auth';
import { managerScopeLabel } from '@/lib/agent-entry-routing';
import { probeManagerConversations } from '@/lib/manager-server';
import { loadStoreContext } from '@/lib/store-context-server';

import { managerShellGate } from '../shell-gate';

/**
 * 우리 가게 (PLAN68 U02 · M1).
 *
 * 기억은 기존 매장 범위·역할 계약을 재사용하며 연결·권한은 기존 상세로 이동합니다.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '우리 가게' };

export default async function ManagerContextPage() {
  const [probe, { status, stores, selected }, identity] = await Promise.all([
    probeManagerConversations(),
    loadStoreContext(),
    getVerifiedIdentity(),
  ]);
  const gate = await managerShellGate(probe);
  if (gate.kind === 'closed') return gate.page;
  return (
    <AgentOwnerShell
      active="context"
      title="우리 가게"
      subtitle="매니저가 참고하는 매장 범위를 확인해요"
      role={gate.role}
      degraded={gate.degraded}
    >
      <section className="manager-panel" aria-labelledby="manager-context-title">
        <h2 id="manager-context-title">지금 보고 있는 매장</h2>
        <p>{managerScopeLabel(status !== null, stores.length, selected)}</p>
        <p className="reg-hint">
          기억한 매장 정보와 선호는 아래에서 확인할 수 있어요. 연결과 자동 처리 권한은 기존 화면에서
          확인해 주세요.
        </p>
        <p className="manager-context-links">
          <Link className="button secondary" href="/store">
            매장 화면
          </Link>
          <Link className="button secondary" href="/settings/policy">
            자동 처리 권한
          </Link>
        </p>
      </section>
      {identity?.role === 'owner' || identity?.role === 'hq_admin' ? <ManagerMemoryPanel
        key={`memory:${selected?.id ?? 'none'}`}
        store={selected ? { id: selected.id, name: selected.name } : null}
      /> : null}
    </AgentOwnerShell>
  );
}
