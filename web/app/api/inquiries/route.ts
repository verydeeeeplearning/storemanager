import { NextResponse } from 'next/server';
import { getVerifiedIdentity } from '@/lib/auth';
import { isE2EMockEnabled } from '@/lib/e2e-mock';

type InquiryBody = { storeId?: string; subject?: string; message?: string };

export async function GET(request: Request) {
  const identity = await getVerifiedIdentity();
  if (!identity) return NextResponse.json({ detail: '로그인이 필요합니다.' }, { status: 401 });

  const storeId = new URL(request.url).searchParams.get('storeId');
  if (!storeId) return NextResponse.json({ detail: '매장을 선택해 주세요.' }, { status: 422 });
  if (isE2EMockEnabled()) {
    return NextResponse.json({
      status: 'ok',
      items: [{
        id: 'inquiry:e2e-visible',
        subject: '근태 정정 절차 확인',
        to_role: 'hq_admin',
        created_at: '2026-07-13T00:00:00Z',
      }],
    });
  }

  const apiUrl = process.env.STOREOS_API_URL;
  if (!apiUrl || !identity.accessToken) {
    return NextResponse.json({ detail: '운영 API 또는 인증 토큰이 구성되지 않았습니다.' }, { status: 503 });
  }
  const upstream = await fetch(
    `${apiUrl.replace(/\/$/, '')}/v1/inquiries?storeId=${encodeURIComponent(storeId)}`,
    { headers: { authorization: `Bearer ${identity.accessToken}` }, cache: 'no-store' },
  );
  return new NextResponse(await upstream.text(), {
    status: upstream.status,
    headers: { 'content-type': upstream.headers.get('content-type') ?? 'application/json' },
  });
}

export async function POST(request: Request) {
  const identity = await getVerifiedIdentity();
  if (!identity) return NextResponse.json({ detail: '로그인이 필요합니다.' }, { status: 401 });

  const body = await request.json().catch(() => null) as InquiryBody | null;
  if (!body?.storeId || !body.subject?.trim() || !body.message?.trim()) {
    return NextResponse.json({ detail: '문의 내용과 매장을 확인해 주세요.' }, { status: 422 });
  }
  if (isE2EMockEnabled()) {
    return NextResponse.json({
      status: 'created',
      item: { id: 'inquiry:e2e', store_id: body.storeId, subject: body.subject },
    }, { status: 201 });
  }

  const apiUrl = process.env.STOREOS_API_URL;
  if (!apiUrl || !identity.accessToken) {
    return NextResponse.json({ detail: '운영 API 또는 인증 토큰이 구성되지 않았습니다.' }, { status: 503 });
  }
  const upstream = await fetch(`${apiUrl.replace(/\/$/, '')}/v1/inquiries`, {
    method: 'POST',
    headers: { authorization: `Bearer ${identity.accessToken}`, 'content-type': 'application/json' },
    body: JSON.stringify({
      storeId: body.storeId,
      subject: body.subject.trim(),
      message: body.message.trim(),
    }),
    cache: 'no-store',
  });
  return new NextResponse(await upstream.text(), {
    status: upstream.status,
    headers: { 'content-type': upstream.headers.get('content-type') ?? 'application/json' },
  });
}
