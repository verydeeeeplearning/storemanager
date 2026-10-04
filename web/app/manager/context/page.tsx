import type { Metadata } from 'next';
import Link from 'next/link';

import { AgentOwnerShell } from '@/components/AgentOwnerShell';
import { managerScopeLabel } from '@/lib/agent-entry-routing';
import { probeManagerConversations } from '@/lib/manager-server';
import { loadStoreContext } from '@/lib/store-context-server';

import { managerShellGate } from '../shell-gate';

/**
 * 우리 가게 (PLAN68 U02 · M1).
 *
 * 🔒 매장 사실·선호·연결 정정은 아직 서버 계약이 없다. 지금은 선택 범위와 기존 화면으로 가는
 *    길만 보이고, 정정 기능을 활성 기능처럼 그리지 않는다.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '우리 가게' };

export default async function ManagerContextPage() {
  const [probe, { status, stores, selected }] = await Promise.all([
    probeManagerConversations(),
    loadStoreContext(),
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
          매장 정보와 자동 처리 권한을 매니저 화면에서 고치는 기능은 아직 준비 중이에요. 지금은 기존
          화면에서 확인할 수 있어요.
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
    </AgentOwnerShell>
  );
}
