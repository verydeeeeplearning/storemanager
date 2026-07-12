import { NextResponse } from 'next/server';
import { getVerifiedIdentity } from '@/lib/auth';
import { isE2EMockEnabled } from '@/lib/e2e-mock';

const mockStores = [
  { id: '11111111-1111-1111-1111-111111111111', name: '성수점' },
  { id: '22222222-2222-2222-2222-222222222222', name: '연남점' },
];

export async function GET() {
  const identity = await getVerifiedIdentity();
  if (!identity) return NextResponse.json({ detail: '로그인이 필요합니다.' }, { status: 401 });
  if (isE2EMockEnabled()) return NextResponse.json({ status: 'ok', items: mockStores, default_store_id: mockStores[0].id });
  const apiUrl = process.env.STOREOS_API_URL;
  if (!apiUrl || !identity.accessToken) return NextResponse.json({ detail: '운영 API 또는 인증 토큰이 구성되지 않았습니다.' }, { status: 503 });
  const upstream = await fetch(`${apiUrl.replace(/\/$/, '')}/v1/stores`, {
    headers: { authorization: `Bearer ${identity.accessToken}` },
    cache: 'no-store',
  });
  return new NextResponse(await upstream.text(), { status: upstream.status, headers: { 'content-type': upstream.headers.get('content-type') ?? 'application/json' } });
}
