import { NextResponse } from 'next/server';
import { getVerifiedIdentity } from '@/lib/auth';
import { isE2EMockEnabled } from '@/lib/e2e-mock';

export async function POST(request: Request) {
  const identity = await getVerifiedIdentity();
  if (!identity) return NextResponse.json({ detail: '로그인이 필요합니다.' }, { status: 401 });
  const body = await request.json() as { surface?: string; action?: string; idempotencyKey?: string; storeId?: string };
  if (!body.surface || !body.action || !body.idempotencyKey) return NextResponse.json({ detail: '요청 형식이 올바르지 않습니다.' }, { status: 422 });
  if (isE2EMockEnabled()) return NextResponse.json({ status: 'proposal_pending', store_id: body.storeId ?? null, external_effect: false, execution_performed: false, execution_authorized: false, detail: `${body.action} 제안이 저장되었습니다. 실행은 수행되지 않았습니다.` });
  const apiUrl = process.env.STOREOS_API_URL;
  if (!apiUrl || !identity.accessToken) return NextResponse.json({ detail: '운영 API 또는 인증 토큰이 구성되지 않았습니다.' }, { status: 503 });
  const upstream = await fetch(`${apiUrl.replace(/\/$/, '')}/v1/actions`, {
    method: 'POST', headers: { authorization: `Bearer ${identity.accessToken}`, 'content-type': 'application/json' },
    body: JSON.stringify(body), cache: 'no-store',
  });
  return new NextResponse(await upstream.text(), { status: upstream.status, headers: { 'content-type': upstream.headers.get('content-type') ?? 'application/json' } });
}
