import { NextResponse } from 'next/server';
import { getVerifiedIdentity } from '@/lib/auth';
import { e2eBranch } from '@/lib/e2e-branch';
import { shouldServeFixture } from '@/lib/e2e-mock';
import { onboardingStoresTarget } from '@/lib/onboarding-routes';
import { proxyUpstream } from '@/lib/upstream';

/**
 * 매장 등록 BFF (PLAN_49 M2 · `23` §2.3).
 *
 * 🔒 **경로를 허용목록으로 고정한다.** catch-all 을 그대로 이어 붙이면 이 라우트가
 *    "백엔드 아무 데나 부를 수 있는 프록시"가 된다. 사용자가 준 조각이 업스트림 경로가
 *    되는 순간 그건 우리 인증을 붙여주는 SSRF 창구다.
 *
 * 🔒 **유사 매장 응답을 손대지 않는다** [D3]. 200 + `similar[]` 를 그대로 통과시킨다 —
 *    여기서 409 로 바꾸면 분점·양수도라는 정상 경로가 막힌다.
 */

async function forward(
  operation: string[] | undefined,
  method: 'GET' | 'POST',
  body?: string,
): Promise<NextResponse> {
  const identity = await getVerifiedIdentity();
  if (!identity) return NextResponse.json({ detail: '로그인이 필요합니다.' }, { status: 401 });

  const target = onboardingStoresTarget(operation ?? []);
  if (!target) return NextResponse.json({ detail: 'not_found' }, { status: 404 });

  const apiUrl = process.env.STOREOS_API_URL;
  if (!apiUrl || !identity.accessToken) {
    return NextResponse.json(
      { detail: '운영 API 또는 인증 토큰이 구성되지 않았습니다.' },
      { status: 503 },
    );
  }
  return proxyUpstream(`${apiUrl.replace(/\/$/, '')}${target}`, {
    method,
    headers: {
      authorization: `Bearer ${identity.accessToken}`,
      ...(body ? { 'content-type': 'application/json' } : {}),
    },
    ...(body ? { body } : {}),
  });
}

type Context = { params: Promise<{ operation?: string[] }> };

export async function GET(_request: Request, context: Context) {
  const { operation } = await context.params;
  return forward(operation, 'GET');
}

export async function POST(request: Request, context: Context) {
  const { operation } = await context.params;
  // 🔒 E2E mock 에서도 **쓰기는 단락하지 않는다.** 쓰기를 가짜로 성공시키면 등록 흐름이
  //    초록인데 백엔드에는 아무것도 안 남는다 — 가장 오래 숨는 종류의 거짓 GREEN 이다.
  // 🔒 `&& !process.env.STOREOS_API_URL` 을 뗐다 — 이제 `shouldServeFixture` 자체가
  //    그것을 본다(PLAN_53 Phase 3). **이 라우트가 그 규칙의 원조**였고, 한 곳에만
  //    있던 판단을 공용 술어로 올리면서 여기 사본이 중복이 됐다.
  if (shouldServeFixture(await e2eBranch())) {
    return NextResponse.json({ detail: '운영 API가 구성되지 않았습니다.' }, { status: 503 });
  }
  return forward(operation, 'POST', await request.text());
}
