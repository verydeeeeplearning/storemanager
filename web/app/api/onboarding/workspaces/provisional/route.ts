import { NextResponse } from 'next/server';
import { getVerifiedIdentity } from '@/lib/auth';
import { e2eBranch } from '@/lib/e2e-branch';
import { shouldServeFixture } from '@/lib/e2e-mock';
import { proxyUpstream } from '@/lib/upstream';

/**
 * Provisional Workspace 생성 BFF (PLAN_49 M1.1·M1.4 · `23` §2.1 · [L3]).
 *
 * 🔒 **바디를 통과시키지 않는다.** 이 엔드포인트에는 요청 바디가 없다 — `tenant_id` 를
 *    클라이언트가 고를 수 있으면 남의 워크스페이스를 지목할 수 있다. BFF 가 바디를
 *    전달하면 백엔드가 무시하더라도 "보낼 수 있다"는 표면이 생긴다.
 *
 * 🔒 **user-scope 다.** 아직 tenant 가 없는 사용자가 부르는 유일한 경로이므로,
 *    `getVerifiedIdentity` 의 tenant 요구를 여기서 통과 조건으로 삼지 않는다 —
 *    다만 **로그인은 반드시 확인한다.** 그 검증은 백엔드가 토큰으로 다시 한다.
 */

export async function POST(request: Request) {
  const authorization = request.headers.get('authorization') ?? '';
  const identity = await getVerifiedIdentity();
  // 아직 tenant 가 없는 사용자는 `getVerifiedIdentity` 가 null 을 준다(tenant 를 요구하므로).
  // 그래서 bearer 토큰 자체를 대안 근거로 받는다 — 최종 판정은 백엔드가 한다.
  const token = identity?.accessToken ?? (authorization.startsWith('Bearer ') ? authorization.slice(7) : '');
  if (!token) return NextResponse.json({ detail: '로그인이 필요합니다.' }, { status: 401 });

  if (shouldServeFixture(await e2eBranch())) {
    return NextResponse.json({
      tenantId: '22222222-2222-4222-8222-222222222222',
      workspaceState: 'WORKSPACE_TRIAL',
      requiresTokenRefresh: true,
    });
  }

  const apiUrl = process.env.STOREOS_API_URL;
  if (!apiUrl) {
    return NextResponse.json({ detail: '운영 API가 구성되지 않았습니다.' }, { status: 503 });
  }
  return proxyUpstream(`${apiUrl.replace(/\/$/, '')}/v1/onboarding/workspaces/provisional`, {
    method: 'POST',
    headers: { authorization: `Bearer ${token}` },
  });
}
