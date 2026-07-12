import { NextResponse } from 'next/server';
import { getVerifiedIdentity } from '@/lib/auth';
import { isE2EMockEnabled } from '@/lib/e2e-mock';

type ConsentBody = {
  purpose?: string;
  channel?: string;
  version?: string;
  status?: 'granted' | 'objected';
};

const mockConsents = [
  ['11111111-1111-1111-1111-111111111111', 'attendance_tracking'],
  ['22222222-2222-2222-2222-222222222222', 'location_verification'],
  ['33333333-3333-3333-3333-333333333333', 'photo_evidence'],
  ['44444444-4444-4444-4444-444444444444', 'work_notifications'],
] as const;

function mockItem(id: string, purpose: string, status: 'granted' | 'objected' | 'revoked') {
  return { id, purpose, channel: 'web', version: '2026-07-13', status, recorded_at: '2026-07-13T00:00:00Z' };
}

function consentInput(body: ConsentBody | null): body is Required<ConsentBody> {
  return Boolean(
    body
    && body.purpose?.trim()
    && body.channel?.trim()
    && body.version?.trim()
    && (body.status === 'granted' || body.status === 'objected'),
  );
}

export async function GET() {
  const identity = await getVerifiedIdentity();
  if (!identity) return NextResponse.json({ detail: '로그인이 필요합니다.' }, { status: 401 });
  if (isE2EMockEnabled()) {
    return NextResponse.json({
      status: 'ok',
      items: mockConsents.map(([id, purpose]) => mockItem(id, purpose, 'granted')),
    });
  }

  const apiUrl = process.env.STOREOS_API_URL;
  if (!apiUrl || !identity.accessToken) {
    return NextResponse.json({ detail: '운영 API 또는 인증 토큰이 구성되지 않았습니다.' }, { status: 503 });
  }
  const upstream = await fetch(
    `${apiUrl.replace(/\/$/, '')}/v1/control/consents?subjectId=${encodeURIComponent(identity.actorId)}`,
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

  const body = await request.json().catch(() => null) as ConsentBody | null;
  if (!consentInput(body)) return NextResponse.json({ detail: '동의 요청 형식이 올바르지 않습니다.' }, { status: 422 });
  if (isE2EMockEnabled()) {
    const id = mockConsents.find(([, purpose]) => purpose === body.purpose)?.[0] ?? '99999999-9999-9999-9999-999999999999';
    return NextResponse.json({ status: 'created', item: mockItem(id, body.purpose, body.status) }, { status: 201 });
  }

  const apiUrl = process.env.STOREOS_API_URL;
  if (!apiUrl || !identity.accessToken) {
    return NextResponse.json({ detail: '운영 API 또는 인증 토큰이 구성되지 않았습니다.' }, { status: 503 });
  }
  const upstream = await fetch(`${apiUrl.replace(/\/$/, '')}/v1/control/consents`, {
    method: 'POST',
    headers: { authorization: `Bearer ${identity.accessToken}`, 'content-type': 'application/json' },
    body: JSON.stringify({ ...body, subjectId: identity.actorId }),
    cache: 'no-store',
  });
  return new NextResponse(await upstream.text(), {
    status: upstream.status,
    headers: { 'content-type': upstream.headers.get('content-type') ?? 'application/json' },
  });
}

export async function DELETE(request: Request) {
  const identity = await getVerifiedIdentity();
  if (!identity) return NextResponse.json({ detail: '로그인이 필요합니다.' }, { status: 401 });

  const body = await request.json().catch(() => null) as { consentId?: string } | null;
  if (!body?.consentId || !/^[0-9a-f-]{36}$/i.test(body.consentId)) {
    return NextResponse.json({ detail: '철회할 동의를 확인해 주세요.' }, { status: 422 });
  }
  if (isE2EMockEnabled()) {
    const purpose = mockConsents.find(([id]) => id === body.consentId)?.[1] ?? 'unknown';
    return NextResponse.json({ status: 'ok', item: mockItem(body.consentId, purpose, 'revoked') });
  }

  const apiUrl = process.env.STOREOS_API_URL;
  if (!apiUrl || !identity.accessToken) {
    return NextResponse.json({ detail: '운영 API 또는 인증 토큰이 구성되지 않았습니다.' }, { status: 503 });
  }
  const upstream = await fetch(
    `${apiUrl.replace(/\/$/, '')}/v1/control/consents/${encodeURIComponent(body.consentId)}/revoke`,
    { method: 'POST', headers: { authorization: `Bearer ${identity.accessToken}` }, cache: 'no-store' },
  );
  return new NextResponse(await upstream.text(), {
    status: upstream.status,
    headers: { 'content-type': upstream.headers.get('content-type') ?? 'application/json' },
  });
}
