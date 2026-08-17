import { NextResponse } from 'next/server';
import { getVerifiedIdentity } from '@/lib/auth';
import { e2eBranch } from '@/lib/e2e-branch';
import { shouldServeFixture } from '@/lib/e2e-mock';
import { allPresent, boundedText, isUuid } from '@/lib/bff-input';
import { proxyUpstream } from '@/lib/upstream';

type InquiryBody = { storeId?: string; subject?: string; message?: string };

export async function GET(request: Request) {
  const identity = await getVerifiedIdentity();
  if (!identity) return NextResponse.json({ detail: '로그인이 필요합니다.' }, { status: 401 });

  const storeId = new URL(request.url).searchParams.get('storeId');
  // 🔒 UUID 를 요구한다. 예전에는 존재만 봐서 임의 문자열이 업스트림 질의로 갔다.
  if (!isUuid(storeId)) return NextResponse.json({ detail: '매장을 선택해 주세요.' }, { status: 422 });
  if (shouldServeFixture(await e2eBranch())) {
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
  return proxyUpstream(
    `${apiUrl.replace(/\/$/, '')}/v1/inquiries?storeId=${encodeURIComponent(storeId)}`,
    { headers: { authorization: `Bearer ${identity.accessToken}` } },
  );
}

export async function POST(request: Request) {
  const identity = await getVerifiedIdentity();
  if (!identity) return NextResponse.json({ detail: '로그인이 필요합니다.' }, { status: 401 });

  const body = await request.json().catch(() => null) as InquiryBody | null;
  // 🔒 길이 상한은 업스트림 `InquiryBody` 와 맞춘다. 상한이 없으면 2MB 짜리 문의가
  //    업스트림까지 갔다가 거절되고, 그 왕복이 로그에 그대로 남는다.
  const fields = allPresent({
    storeId: isUuid(body?.storeId) ? body!.storeId : null,
    subject: boundedText(body?.subject, 120),
    message: boundedText(body?.message, 2000),
  });
  if (!fields) {
    return NextResponse.json({ detail: '문의 내용과 매장을 확인해 주세요.' }, { status: 422 });
  }
  if (shouldServeFixture(await e2eBranch())) {
    return NextResponse.json({
      status: 'created',
      item: { id: 'inquiry:e2e', store_id: fields.storeId, subject: fields.subject },
    }, { status: 201 });
  }

  const apiUrl = process.env.STOREOS_API_URL;
  if (!apiUrl || !identity.accessToken) {
    return NextResponse.json({ detail: '운영 API 또는 인증 토큰이 구성되지 않았습니다.' }, { status: 503 });
  }
  return proxyUpstream(`${apiUrl.replace(/\/$/, '')}/v1/inquiries`, {
    method: 'POST',
    headers: { authorization: `Bearer ${identity.accessToken}`, 'content-type': 'application/json' },
    body: JSON.stringify(fields),
  });
}
