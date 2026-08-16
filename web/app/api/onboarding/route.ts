import { NextResponse } from 'next/server';
import { getVerifiedIdentity } from '@/lib/auth';
import { e2eBranch } from '@/lib/e2e-branch';
import { shouldServeFixture } from '@/lib/e2e-mock';
import { proxyUpstream } from '@/lib/upstream';

/**
 * 온보딩 진행 상태 BFF (PLAN_47 2.2 · 백엔드 `/v1/onboarding/status`).
 *
 * 🔒 **여기서 D-day 를 계산하지 않는다.** `23` §2.1 이 *"서버 설정값으로 외부화하고 응답에
 * 절대시각으로만 내려준다(클라이언트 계산 금지)"* 를 못박았다 — 브라우저가 세면 기기
 * 시계를 바꿔 유예를 늘릴 수 있다. 이 라우트는 통과시키기만 한다.
 */

// 🔒 mock 은 **잠긴 쪽**을 기본으로 둔다. 열린 상태를 기본으로 하면 게이트가 빠진
//    화면을 정상으로 보게 되고, 그 오해는 실 API 연결 전까지 드러나지 않는다.
const mockStatus = {
  workspaceState: 'WORKSPACE_TRIAL',
  ddayAt: '2026-08-30T00:00:00+09:00',
  daysRemaining: 14,
  billing: { state: 'PAYMENT_PENDING', billableStores: 1 },
  stores: [
    {
      id: '11111111-1111-4111-8111-111111111111',
      name: '성수점',
      address: '서울 성동구 성수동 1',
      mapState: 'MATCH_PENDING',
      onboardingState: 'STORE_DRAFT',
    },
  ],
};

export async function GET() {
  const identity = await getVerifiedIdentity();
  if (!identity) return NextResponse.json({ detail: '로그인이 필요합니다.' }, { status: 401 });
  if (shouldServeFixture(await e2eBranch())) return NextResponse.json(mockStatus);
  const apiUrl = process.env.STOREOS_API_URL;
  if (!apiUrl || !identity.accessToken) {
    return NextResponse.json(
      { detail: '운영 API 또는 인증 토큰이 구성되지 않았습니다.' },
      { status: 503 },
    );
  }
  return proxyUpstream(`${apiUrl.replace(/\/$/, '')}/v1/onboarding/status`, {
    headers: { authorization: `Bearer ${identity.accessToken}` },
  });
}
