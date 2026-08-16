import { NextResponse } from 'next/server';
import { getVerifiedIdentity } from '@/lib/auth';
import { e2eBranch } from '@/lib/e2e-branch';
import { shouldServeFixture } from '@/lib/e2e-mock';
import { proxyUpstream } from '@/lib/upstream';

export async function POST(request: Request) {
  const identity = await getVerifiedIdentity();
  if (!identity) return NextResponse.json({ detail: '로그인이 필요합니다.' }, { status: 401 });
  const body = await request.json().catch(() => null) as { surface?: string; action?: string; idempotencyKey?: string; storeId?: string } | null;
  if (!body?.surface || !body.action || !body.idempotencyKey) return NextResponse.json({ detail: '요청 형식이 올바르지 않습니다.' }, { status: 422 });
  if (shouldServeFixture(await e2eBranch())) return NextResponse.json({ status: 'proposal_pending', store_id: body.storeId ?? null, external_effect: false, execution_performed: false, execution_authorized: false, detail: `${body.action} 제안이 저장되었습니다. 실행은 수행되지 않았습니다.` });
  const apiUrl = process.env.STOREOS_API_URL;
  if (!apiUrl || !identity.accessToken) return NextResponse.json({ detail: '운영 API 또는 인증 토큰이 구성되지 않았습니다.' }, { status: 503 });
  // 클라이언트 본문 전체를 그대로 전달하지 않고, 허용 필드만 추려 재구성한다.
  const forwarded = { surface: body.surface, action: body.action, idempotencyKey: body.idempotencyKey, storeId: body.storeId };
  return proxyUpstream(`${apiUrl.replace(/\/$/, '')}/v1/actions`, {
    method: 'POST',
    headers: { authorization: `Bearer ${identity.accessToken}`, 'content-type': 'application/json' },
    body: JSON.stringify(forwarded),
  });
}
