import type { Metadata } from 'next';

import { AppShell } from '@/components/AppShell';
import { BackLink } from '@/components/BackLink';
import { ManagerConversationSurface } from '@/components/ManagerConversationSurface';
import { loadManagerConversations } from '@/lib/manager-server';
import { loadShellIdentity } from '@/lib/shell-identity';
import { loadStoreContext } from '@/lib/store-context-server';

/**
 * 매니저 대화 (PLAN68 U02~U04 · M1 텍스트).
 *
 * 🔒 메시지 처리 완료는 업무 접수가 아니다. 업무는 검토 카드에서 확정한 뒤 서버가
 *    Case 를 돌려줄 때만 '업무가 접수됐어요' 로 표시한다.
 * 🔒 1차 내비 항목이 아니다(`nav.test.ts` 가 데모 정본 6개를 고정한다). 오늘 화면에서 들어온다.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '매니저 대화' };

export default async function ManagerPage() {
  const [shellIdentity, storeContext, conversations] = await Promise.all([
    loadShellIdentity(),
    loadStoreContext(),
    loadManagerConversations(),
  ]);
  const selected = storeContext.selected;
  return (
    <AppShell
      active="today"
      title="매니저 대화"
      subtitle="맡길 일을 적으면 매니저가 확인할 내용을 정리해요"
      identity={shellIdentity}
    >
      <BackLink href="/today" label="오늘" />
      {/* 매장을 바꾸면 다시 마운트해 쓰던 초안이 다른 매장 대화에 붙지 않게 한다. */}
      <ManagerConversationSurface
        key={selected?.id ?? 'none'}
        initial={conversations}
        store={selected ? { id: selected.id, name: selected.name } : null}
      />
    </AppShell>
  );
}
