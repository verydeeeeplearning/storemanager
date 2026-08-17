import { redirect } from 'next/navigation';

import { getVerifiedIdentity } from '@/lib/auth';
import { requiresConsent } from '@/lib/consent-server';
import { entryDestination } from '@/lib/entry-routing';
import { loadOnboardingStatus } from '@/lib/onboarding-server';

/**
 * 도메인 루트 — `B0` 진입 분기 (`22` §2 라우팅 가드).
 *
 * 🔒 **구 표면(`/owner`)으로 보내지 않는다.** 여기가 대부분의 사용자가 실제로 들어오는
 *    문이다. 구 셸로 보내면 새 셸은 URL 을 아는 사람만 도달하게 되고, 그 상태로도
 *    빌드·타입체크·유닛·E2E 가 전부 통과한다 — E2E 는 화면으로 **직접 진입**하므로
 *    루트를 아예 지나지 않는다.
 *
 * 🔴 **2026-08-17: 그 경고가 직원 표면에서 그대로 실현됐다.** 여기가 역할과 무관하게
 *    `/today`(점주 셸)로 보내고 있었고, 새로 만든 `/work` 로 가는 링크가 앱 코드에
 *    0건이라 **직원은 URL 을 아는 사람만 자기 화면에 갈 수 있었다.** 분기를
 *    `lib/entry-routing.ts` 로 떼어 유닛으로 고정했다.
 */

export const dynamic = 'force-dynamic';

export default async function Home() {
  const identity = await getVerifiedIdentity();
  // 🔒 미인증이면 온보딩 상태를 부르지 않는다 — 어차피 `null` 이고, 부르면 로그인 전
  //    사용자에게 상류 왕복 비용만 든다.
  if (!identity) redirect(entryDestination(null, null));

  // 🔒 **동의 게이트가 온보딩 분기보다 앞이다** (`B1a`). 뒤에 두면 아직 약관에 동의하지
  //    않은 사람이 매장 등록·결제를 먼저 밟게 된다. 읽기에 실패하면 막지 않는다 —
  //    동의 기록은 인가 경계가 아니라 준수 기록이고, fail-closed 는 상류가 한 번
  //    삐끗할 때 **전원을 제품에서 잠근다**(`lib/consent-server.ts`).
  if (await requiresConsent()) redirect('/consent-terms');

  const status = await loadOnboardingStatus();
  redirect(entryDestination(identity.role ?? null, status));
}
