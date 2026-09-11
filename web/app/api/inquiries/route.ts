import { NextResponse } from 'next/server';
import { getVerifiedIdentity } from '@/lib/auth';
import { e2eBranch } from '@/lib/e2e-branch';
import { shouldServeFixture } from '@/lib/e2e-mock';
import { allPresent, boundedText, isUuid } from '@/lib/bff-input';
import { proxyUpstream } from '@/lib/upstream';

type InquiryBody = { storeId?: string; subject?: string; message?: string; idempotencyKey?: string };

// Synthetic receipt metadata is used only inside the existing nonproduction fixture gate.
function fixtureTarget(role: string): string | null {
  const targets: Record<string, string> = { staff: 'store_manager', store_manager: 'hq_admin', owner: 'hq_admin', hq_admin: 'platform' };
  return targets[role] ?? null;
}

export async function GET(request: Request) {
  const identity = await getVerifiedIdentity();
  if (!identity) return NextResponse.json({ detail: '로그인이 필요합니다.' }, { status: 401 });

  const storeId = new URL(request.url).searchParams.get('storeId');
  // 🔒 UUID 를 요구한다. 예전에는 존재만 봐서 임의 문자열이 업스트림 질의로 갔다.
  if (!isUuid(storeId)) return NextResponse.json({ detail: '매장을 선택해 주세요.' }, { status: 422 });
  if (shouldServeFixture(await e2eBranch())) {
    const target = fixtureTarget(identity.role);
    if (!target) return NextResponse.json({ detail: 'forbidden' }, { status: 403 });
    return NextResponse.json({
      status: 'ok',
      items: [{
        id: '00000000-0000-4000-8000-000000000019',
        case_number: 'SUP-E2E000000019',
        subject: '근태 정정 절차 확인',
        store_id: storeId,
        actor_id: identity.actorId,
        from_role: identity.role,
        to_role: target,
        status: 'received',
        version: 1,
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
  if (
    !body ||
    typeof body !== 'object' ||
    Object.keys(body).some((key) => !['storeId', 'subject', 'message', 'idempotencyKey'].includes(key))
  ) {
    return NextResponse.json({ detail: '지원하지 않는 문의 필드가 있습니다.' }, { status: 422 });
  }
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
  const hasIdempotencyKey = body?.idempotencyKey !== undefined;
  const idempotencyKey = hasIdempotencyKey ? boundedText(body?.idempotencyKey, 200) : null;
  if (hasIdempotencyKey && !idempotencyKey) {
    return NextResponse.json({ detail: '문의 재전송 키를 확인해 주세요.' }, { status: 422 });
  }
  if (shouldServeFixture(await e2eBranch())) {
    const target = fixtureTarget(identity.role);
    if (!target) return NextResponse.json({ detail: 'forbidden' }, { status: 403 });
    return NextResponse.json({
      status: 'created',
      item: {
        id: '00000000-0000-4000-8000-000000000019', case_number: 'SUP-E2E000000019',
        store_id: fields.storeId, subject: fields.subject, idempotency_key: idempotencyKey,
        actor_id: identity.actorId, from_role: identity.role, to_role: target, status: 'received', version: 1,
      },
    }, { status: 201 });
  }

  const apiUrl = process.env.STOREOS_API_URL;
  if (!apiUrl || !identity.accessToken) {
    return NextResponse.json({ detail: '운영 API 또는 인증 토큰이 구성되지 않았습니다.' }, { status: 503 });
  }
  return proxyUpstream(`${apiUrl.replace(/\/$/, '')}/v1/inquiries`, {
    method: 'POST',
    headers: { authorization: `Bearer ${identity.accessToken}`, 'content-type': 'application/json' },
    body: JSON.stringify(idempotencyKey ? { ...fields, idempotencyKey } : fields),
  });
}
