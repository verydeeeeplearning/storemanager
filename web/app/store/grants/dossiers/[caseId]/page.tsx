import type { Metadata } from 'next';

import { CaseDetailShell } from '@/components/CaseDetailShell';
import { parseGrantDossier } from '@/lib/grant-dossier';

/**
 * **준비실** — 서류 초안 하나 (PLAN_54 C9 Phase 5 · PLAN_04).
 *
 * 🔴 이 제품에서 가장 깊은 표면인데 **웹에 파일이 한 줄도 없었다.** 읽기 모델 28필드,
 *    쓰기 6종, 상태 9개, 전용 마이그레이션(`0060`)에 테이블 여섯과 RLS 트리거까지 있는데
 *    화면이 0장이라 그 전부가 도착한 적이 없다.
 *
 * ⚠️ **아직 들어오는 문이 없다.** 준비를 시작하는 쓰기(동의 + `POST /v1/grants/{id}/
 *    dossiers`)는 Phase 6 이 붙인다. 그때까지 이 화면은 주소를 알아야만 열린다 —
 *    그 공백은 `test_deep_screens_are_reachable` 에 이유와 함께 등재했고,
 *    `test_grant_dossier_entrance.py` 가 **문이 생기는 날 빨개진다.**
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
    />
  );
}
