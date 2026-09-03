import type { Metadata } from 'next';
import { Suspense } from 'react';
import { AppShell } from '@/components/AppShell';
import { BackLink } from '@/components/BackLink';
import { TossBillingReturn } from '@/components/TossBillingReturn';
import { loadShellIdentity } from '@/lib/shell-identity';

/**
 * 토스 결제창이 되돌아오는 자리 (`lib/toss-billing.ts` 의 `TOSS_RETURN_PATH`).
 *
 * 🔒 `/settings/billing` 아래에 두어 로그인 보호를 그대로 받는다. 세션 쿠키는 같은 origin 이라
 *    토스로 갔다 와도 남아 있고, BFF(`/api/billing/*`)가 그 쿠키로 백엔드에 붙는다.
 *
 * ⚠️ `useSearchParams` 를 쓰는 클라이언트 컴포넌트는 Suspense 경계가 필요하다(Next 규칙).
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '카드 등록 확인' };

export default async function TossBillingReturnPage() {
  const identity = await loadShellIdentity();
  return (
    <AppShell
      active="settings"
      title="카드 등록 확인"
      subtitle="토스페이먼츠에서 돌아왔습니다"
      identity={identity}
    >
      <BackLink href="/settings/billing" label="결제 · 구독" />
      <Suspense fallback={null}>
        <TossBillingReturn />
      </Suspense>
    </AppShell>
  );
}
