import type { Metadata } from 'next';
import Link from 'next/link';

import { AppShell } from '@/components/AppShell';
import { ManagerMemoryPanel } from '@/components/ManagerMemoryPanel';
import { ManagerGoalProgressPanel } from '@/components/ManagerGoalProgressPanel';
import { ManagerInteractionDefault } from '@/components/ManagerTaskInteraction';
import { getVerifiedIdentity } from '@/lib/auth';
import { loadManagerConversations, loadManagerWork } from '@/lib/manager-server';
import { managerWorkView } from '@/lib/manager-work-view';
import { managerConversationLocation } from '@/lib/manager-return-context';
import { loadStoreContext } from '@/lib/store-context-server';

import { managerShellGate } from './shell-gate';

/**
 * 매니저 대화 (PLAN68 U02~U04 · M1 텍스트).
 *
 * 🔒 메시지 처리 완료는 업무 접수가 아니다. 서버의 접수 결과와 Case 연결을 확인한
 *    경우에만 업무 접수를 표시한다.
 * 대화는 공통 오른쪽 패널에 열고, 기존 대화 복귀의 원문·업무 대상은 유지한다.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '매니저 대화' };

export default async function ManagerPage({ searchParams }: {
  searchParams?: Promise<Record<string, string | string[] | undefined>>;
}) {
  const returnContext = managerConversationLocation(await searchParams);
  const [storeContext, conversations, identity] = await Promise.all([
    loadStoreContext(),
    loadManagerConversations(returnContext?.conversation_id),
    getVerifiedIdentity(),
  ]);
  const gate = await managerShellGate(conversations);
  if (gate.kind === 'closed') return gate.page;
  const selected = returnContext ? storeContext.stores.find((item) => item.id === returnContext.store_id) ?? null : storeContext.selected;
  const work = selected ? managerWorkView(await loadManagerWork(selected.id)) : null;
  const privateKey = `${identity?.tenantId}:${identity?.actorId}:${identity?.role}:${selected?.id ?? 'none'}`;
  return (
    <AppShell
      active="manager"
      title="매니저"
      subtitle="가게의 일을 함께 이어가는 대화"
      identity={{ initial: '', role: gate.role }}
      // 대화 화면은 불러오기 실패를 자기 자리에서 구체적으로 알린다. 셸 안내를 겹치지 않는다.
      degraded={false}
      managerRequest={{ initial: conversations, store: selected ? { id: selected.id, name: selected.name } : null, location: returnContext }}
    >
      <div className="manager-home">
      {returnContext && selected && selected.id !== storeContext.selected?.id && <p className="mgr-notice" role="status">
        이 대화는 {selected.name} 기준입니다. 상단의 기본 선택 매장은 바꾸지 않았습니다.
      </p>}
      <aside className="manager-home-context" aria-label="가게 업무와 기억">
        {selected && <ManagerGoalProgressPanel key={`goals:${privateKey}`} store={selected} />}
        {selected && <ManagerInteractionDefault key={`default:${privateKey}`} storeId={selected.id} />}
        {work && <section className="manager-panel" aria-label="현재 매장 업무 요약">
          <h2>맡긴 일</h2>
          <p className="reg-hint">{selected?.name}</p>
          {work.kind === 'rows' ? <>
            <dl className="manager-overview-counts">
              <div><dt>확인·진행</dt><dd>{work.rows.filter((row) => row.section === 'progress').length}<span>건</span></dd></div>
              <div><dt>준비·대기</dt><dd>{work.rows.filter((row) => row.section === 'waiting').length}<span>건</span></dd></div>
              <div><dt>사람 판단</dt><dd>{work.rows.filter((row) => row.section === 'attention').length}<span>건</span></dd></div>
            </dl>
            <p className="reg-hint">최근 조회한 {work.rows.length}건 기준입니다.</p>
            {work.rows.some((row) => row.section === 'unknown') && <p>상태 확인이 필요한 업무가 있습니다.</p>}
          </> : <p role="status">{work.kind === 'closed' ? work.message : '맡긴 일의 현재 상태를 불러오지 못했습니다.'}</p>}
          <Link className="manager-context-link" href="/manager/work">맡긴 일과 다음 행동 보기</Link>
        </section>}
        {identity?.role === 'owner' || identity?.role === 'hq_admin' ? (
        <ManagerMemoryPanel
          key={`memory:${privateKey}`}
          store={selected ? { id: selected.id, name: selected.name } : null}
        />
        ) : null}
      </aside>
      </div>
    </AppShell>
  );
}
