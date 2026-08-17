import type { Metadata } from 'next';
import { redirect } from 'next/navigation';

import { ConsentTermsForm } from '@/components/ConsentTermsForm';
import { getVerifiedIdentity } from '@/lib/auth';
import { requiresConsent } from '@/lib/consent-server';

/**
 * `B1a` 약관·개인정보 동의 (스토리보드 `B1a` · `SPEC_화면_배선` §7.7 · `71` B7).
 *
 * 🔒 **셸 밖에서 그린다.** 아직 제품을 쓰기로 하지 않은 사람에게 매장 스위처·내비를
 *    보여 주면 이미 들어온 것처럼 보이고, 그 상태에서 "동의하지 않고 나가기"는 앞뒤가
 *    맞지 않는다.
 *
 * ⚠️ **이 화면은 계정 생성보다 앞에 올 수 없다.** 설계 원문은 *"필수 3종 미동의 시
 *    UserAccount 생성 금지 — 이 화면 이전에는 계정이 없다"* 지만, 우리 동의 저장소는
 *    테넌트 범위이고 `POST /v1/control/consents` 는 **활성 멤버십을 요구**한다
 *    (`control_plane.py:137-147`). 계정 이전에 부르면 403 이다. 그래서 순서는
 *    OAuth → 워크스페이스 프로비저닝 → **여기** 가 된다. 기록의 목적(동의 시점·문구
 *    버전 증적)은 그대로 달성된다.
 */

export const dynamic = 'force-dynamic';

export const metadata: Metadata = { title: '약관 동의' };

export default async function ConsentPage() {
  const identity = await getVerifiedIdentity();
  if (!identity) redirect('/login');
  // 이미 받은 사람이 뒤로가기로 돌아오면 다시 묻지 않는다.
  if (!(await requiresConsent())) redirect('/');

  return (
    <main className="consent-page">
      <ConsentTermsForm />
    </main>
  );
}
