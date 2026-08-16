import { NextResponse } from 'next/server';
import { getVerifiedIdentity } from '@/lib/auth';
import { billingTarget } from '@/lib/onboarding-routes';
import { proxyUpstream } from '@/lib/upstream';

/**
 * 결제 BFF (PLAN_49 M3 · `23` §2.5).
 *
 * 🔒 **카드 원문은 여기를 지나가지 않는다.** 백엔드가 받는 것은 PG 토큰뿐이고
 *    (`23` §2.5), 이 라우트는 그것을 그대로 통과시킬 뿐 저장하지도 로깅하지도 않는다.
 *
 * 🔒 **경로는 허용목록이다** — 이유는 `lib/onboarding-routes.ts` 참조.
 */

type Context = { params: Promise<{ operation?: string[] }> };

async function forward(
  operation: string[] | undefined,
  method: 'GET' | 'POST',
  body?: string,
): Promise<NextResponse> {
  const identity = await getVerifiedIdentity();
  if (!identity) return NextResponse.json({ detail: '로그인이 필요합니다.' }, { status: 401 });

  const target = billingTarget(operation ?? [], method);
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

export async function GET(_request: Request, context: Context) {
  const { operation } = await context.params;
  return forward(operation, 'GET');
}

export async function POST(request: Request, context: Context) {
  const { operation } = await context.params;
  return forward(operation, 'POST', await request.text());
}
