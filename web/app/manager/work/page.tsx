import type { Metadata } from 'next';
import Link from 'next/link';

import { AgentOwnerShell } from '@/components/AgentOwnerShell';
import { displayDateTime } from '@/lib/display-date';
import { loadManagerWork, probeManagerConversations } from '@/lib/manager-server';
import { managerWorkView } from '@/lib/manager-work-view';
import { loadStoreContext } from '@/lib/store-context-server';

import { managerShellGate } from '../shell-gate';

/**
 * 맡긴 일 (PLAN68 U02 · M1).
 *
 * 🔒 업무 상세는 기존 `/cases/[caseId]` 를 쓴다. 계속 살피기(지속 책임)는 아직 서버 소비자가
 *    없으므로 활성 기능처럼 그리지 않고, 없다는 사실을 적는다.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '맡긴 일' };

export default async function ManagerWorkPage() {
  const [probe, { selected }] = await Promise.all([
    probeManagerConversations(),
    loadStoreContext(),
  ]);
  const gate = await managerShellGate(probe);
  if (gate.kind === 'closed') return gate.page;
  // 판정 뒤에 조회한다. 직원이나 닫힌 사용자에게 업무 목록을 읽히지 않는다.
  const work = managerWorkView(await loadManagerWork(selected?.id ?? null));
  return (
    <AgentOwnerShell
      active="work"
      title="맡긴 일"
      subtitle="이번 업무의 상태를 확인해요"
      role={gate.role}
      // 업무 목록 장애는 셸 안내 1곳에만 표시한다.
      degraded={gate.degraded || work.kind === 'failed'}
    >
      <section className="manager-panel" aria-labelledby="manager-work-title">
        <h2 id="manager-work-title">
          이번 업무{selected ? '' : ' · 허용된 모든 매장'}
        </h2>
        {work.kind === 'closed' ? (
          <p className="reg-hint">{work.message}</p>
        ) : work.kind === 'failed' ? null : work.rows.length === 0 ? (
          <p className="reg-hint">아직 맡긴 업무가 없어요. 매니저 화면에서 맡길 일을 적어 주세요.</p>
        ) : (
          <ul className="manager-work-list">
            {work.rows.map((row) => (
              <li key={row.id}>
                <Link href={row.href}>{row.title}</Link>
                <span className="reg-hint">
                  {row.state} · {displayDateTime(row.updatedAt) ?? '시각 확인 불가'}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>
      <section className="manager-panel" aria-labelledby="manager-watch-title">
        <h2 id="manager-watch-title">계속 살피기</h2>
        <p className="reg-hint">계속 살피는 업무는 아직 맡길 수 없어요.</p>
      </section>
    </AgentOwnerShell>
  );
}
