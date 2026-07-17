import { NextResponse } from 'next/server';
import { getVerifiedIdentity } from '@/lib/auth';
import { isE2EMockEnabled } from '@/lib/e2e-mock';

// RFC-4122 유효 UUID(version·variant nibble) — LiveFeatureSurface의 strict UUID 검증을
// 통과해야 live 표면 store 선택이 동작한다(무효 id는 클라이언트에서 필터링된다).
const mockStores = [
  { id: '11111111-1111-4111-8111-111111111111', name: '성수점' },
  { id: '22222222-2222-4222-8222-222222222222', name: '연남점' },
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
