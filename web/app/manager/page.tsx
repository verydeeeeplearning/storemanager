import type { Metadata } from 'next';

import { AgentOwnerShell } from '@/components/AgentOwnerShell';
import { ManagerConversationSurface } from '@/components/ManagerConversationSurface';
import { ManagerMemoryPanel } from '@/components/ManagerMemoryPanel';
import { getVerifiedIdentity } from '@/lib/auth';
import { loadManagerConversations } from '@/lib/manager-server';
import { loadStoreContext } from '@/lib/store-context-server';

import { managerShellGate } from './shell-gate';

/**
 * 매니저 대화 (PLAN68 U02~U04 · M1 텍스트).
 *
 * 🔒 메시지 처리 완료는 업무 접수가 아니다. 업무는 검토 카드에서 확정한 뒤 서버가
 *    Case 를 돌려줄 때만 '업무가 접수됐어요' 로 표시한다.
 * 🔒 기존 1차 내비 항목이 아니다(`nav.test.ts` 가 데모 정본 6개를 고정한다). 서버가 열림을
 *    확인한 점주에게만 오늘 화면의 진입 링크와 이 셸이 보인다.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '매니저 대화' };

export default async function ManagerPage() {
  const [storeContext, conversations, identity] = await Promise.all([
    loadStoreContext(),
    loadManagerConversations(),
    getVerifiedIdentity(),
  ]);
  const gate = await managerShellGate(conversations);
  if (gate.kind === 'closed') return gate.page;
  const selected = storeContext.selected;
  return (
    <AgentOwnerShell
      active="manager"
      title="매니저"
      subtitle="맡길 일을 적으면 매니저가 확인할 내용을 정리해요"
      role={gate.role}
      // 대화 화면은 불러오기 실패를 자기 자리에서 구체적으로 알린다. 셸 안내를 겹치지 않는다.
      degraded={false}
    >
      {/* 매장을 바꾸면 다시 마운트해 쓰던 초안이 다른 매장 대화에 붙지 않게 한다. */}
      <ManagerConversationSurface
        key={selected?.id ?? 'none'}
        initial={conversations}
        store={selected ? { id: selected.id, name: selected.name } : null}
        stores={storeContext.stores.map(({ id, name }) => ({ id, name }))}
      />
      {identity?.role === 'owner' || identity?.role === 'hq_admin' ? (
        <ManagerMemoryPanel
          key={`memory:${selected?.id ?? 'none'}`}
          store={selected ? { id: selected.id, name: selected.name } : null}
        />
      ) : null}
    </AgentOwnerShell>
  );
}
