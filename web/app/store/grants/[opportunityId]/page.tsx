import type { Metadata } from 'next';

import { CaseDetailShell } from '@/components/CaseDetailShell';
import { GrantDossierStart } from '@/components/GrantDossierStart';
import { parseGrantOpportunity } from '@/lib/grant-opportunity';

/**
 * 공고 **상세** (PLAN_54 C9 Phase 4 · PLAN_04).
 *
 * 🔴 이 화면이 없어서 `GET /v1/grants/opportunities/{id}` 와 그 BFF 가 **소비자 0명**
 *    으로 서 있었다. 목록은 링크조차 만들지 않았다 — 게다가 `id` 를 없는 키에서 읽어
 *    제목으로 떨어뜨리고 있었으므로(C9 Phase 2 에서 고쳤다), 링크를 붙였더라도
 *    착지하지 못했을 것이다.
 *
 * 🔒 **준비 시작만** 그린다(C9 Phase 6). 나머지 조치는 준비실 안에 있다. 시작은
 *    `F06_DOSSIER_ROOM` 게이트 뒤이고, 준비할 수 없는 공고에는 버튼을 만들지 않는다 —
 *    눌러 봐야 거부인 버튼은 없는 것보다 나쁘다.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '공고' };

export default async function GrantOpportunityPage({
  params,
}: {
  params: Promise<{ opportunityId: string }>;
}) {
  const { opportunityId } = await params;
  return (
    <CaseDetailShell
      caseId={opportunityId}
      upstream="/v1/grants/opportunities"
      title="공고"
      subtitle="접수는 직접 · 이 화면은 준비까지"
      back="/store/grants"
      parse={parseGrantOpportunity}
      footer={({ storeId, detail }) => (
        <GrantDossierStart storeId={storeId} context={detail.grantStart} />
      )}
    />
  );
}
