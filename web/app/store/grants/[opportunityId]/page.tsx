import type { Metadata } from 'next';

import { CaseDetailShell } from '@/components/CaseDetailShell';
import { parseGrantOpportunity } from '@/lib/grant-opportunity';

/**
 * 공고 **상세** (PLAN_54 C9 Phase 4 · PLAN_04).
 *
 * 🔴 이 화면이 없어서 `GET /v1/grants/opportunities/{id}` 와 그 BFF 가 **소비자 0명**
 *    으로 서 있었다. 목록은 링크조차 만들지 않았다 — 게다가 `id` 를 없는 키에서 읽어
 *    제목으로 떨어뜨리고 있었으므로(C9 Phase 2 에서 고쳤다), 링크를 붙였더라도
 *    착지하지 못했을 것이다.
 *
 * 🔒 **조치를 그리지 않는다.** 서류 초안(dossier)은 `F06_DOSSIER_ROOM` 게이트 뒤의
 *    별도 걸음이다(C9 Phase 5·6). 배선 없이 버튼만 두면 100% 실패하는 자리가 된다.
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
    />
  );
}
