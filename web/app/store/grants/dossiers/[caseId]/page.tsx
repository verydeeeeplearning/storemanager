import type { Metadata } from 'next';

import { CaseDetailShell } from '@/components/CaseDetailShell';
import { GrantDossierActions } from '@/components/GrantDossierActions';
import { parseGrantDossier } from '@/lib/grant-dossier';

/**
 * **준비실** — 서류 초안 하나 (PLAN_54 C9 Phase 5 · PLAN_04).
 *
 * 🔴 이 제품에서 가장 깊은 표면인데 **웹에 파일이 한 줄도 없었다.** 읽기 모델 28필드,
 *    쓰기 6종, 상태 9개, 전용 마이그레이션(`0060`)에 테이블 여섯과 RLS 트리거까지 있는데
 *    화면이 0장이라 그 전부가 도착한 적이 없다.
 *
 * 🔒 들어오는 문은 **공고 상세의 '서류 준비 시작'** 이다(C9 Phase 6). 시작하면 그
 *    자리에서 만들어진 `case_id` 로 여기로 데려온다 — 안 데려가면 점주는 그 id 를
 *    알 방법이 없고, 그것이 이 표면이 오래 도달 불가였던 이유 그 자체였다.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '서류 준비' };

export default async function GrantDossierPage({
  params,
}: {
  params: Promise<{ caseId: string }>;
}) {
  const { caseId } = await params;
  return (
    <CaseDetailShell
      caseId={caseId}
      upstream="/v1/grants/dossiers"
      title="서류 준비"
      subtitle="초안까지 · 접수는 직접"
      back="/store/grants"
      parse={parseGrantDossier}
      footer={({ detail }) => <GrantDossierActions context={detail.dossier ?? null} />}
    />
  );
}
