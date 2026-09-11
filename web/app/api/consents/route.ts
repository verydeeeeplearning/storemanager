import { NextResponse } from 'next/server';
import { getVerifiedIdentity } from '@/lib/auth';
import { consentQuery } from '@/lib/consent-scope';
import { E2E_CONSENT_COOKIE } from '@/lib/consent-server';
import { e2eBranch } from '@/lib/e2e-branch';
import { shouldServeFixture } from '@/lib/e2e-mock';
import { boundedText, isUuid } from '@/lib/bff-input';
import { consentCommand, E2E_CONSENT_TERMS } from '@/lib/consent-contract';
import { proxyUpstream } from '@/lib/upstream';

const mockConsents = [
  // 🔒 **RFC 4122 형태여야 한다** — 이 id 들은 클라이언트가 그대로 `DELETE` 로 돌려보내고
  //    그때 `isUuid` 를 통과해야 한다. 예전 `1111-1111-1111` 자리표시자는 variant 자리가
  //    `1` 이라 **자기 라우트의 검증에 자기 픽스처가 걸렸다**(2026-08-18 E2E 3건 실패).
  //    대역은 실물과 같은 검증을 통과해야 한다. `memberships` 픽스처는 이미 이 형태다.
  ['11111111-1111-4111-8111-111111111111', 'attendance_tracking'],
  ['22222222-2222-4222-8222-222222222222', 'location_verification'],
  ['33333333-3333-4333-8333-333333333333', 'photo_evidence'],
  ['44444444-4444-4444-8444-444444444444', 'work_notifications'],
] as const;

function mockItem(id: string, purpose: string, status: 'granted' | 'objected' | 'revoked') {
  return { id, purpose, channel: 'web', version: '2026-07-13', status, recorded_at: '2026-07-13T00:00:00Z' };
}

export async function GET(request: Request) {
  const identity = await getVerifiedIdentity();
  if (!identity) return NextResponse.json({ detail: '로그인이 필요합니다.' }, { status: 401 });
  const view = new URL(request.url).searchParams.get('view');
  if (view !== null && view !== 'terms' && view !== 'history' && view !== 'mine') {
    return NextResponse.json({ detail: '조회 형식이 올바르지 않습니다.' }, { status: 422 });
  }
  if (shouldServeFixture(await e2eBranch())) {
    if (view === 'terms') return NextResponse.json({ status: 'ok', items: E2E_CONSENT_TERMS });
    if (view === 'history') return NextResponse.json({ status: 'ok', items: [] });
    return NextResponse.json({
      status: 'ok',
      items: mockConsents.map(([id, purpose]) => mockItem(id, purpose, 'granted')),
    });
  }

  const apiUrl = process.env.STOREOS_API_URL;
  if (!apiUrl || !identity.accessToken) {
    return NextResponse.json({ detail: '운영 API 또는 인증 토큰이 구성되지 않았습니다.' }, { status: 503 });
  }
  // 🔒 **범위를 여기서 좁히지 않는다** (2026-08-17 정정). 전에는 `subjectId=본인` 을 박아
  //    넣어, 테넌트 관리자가 요청자 관점으로 볼 수 있는 기록을 통째로 버렸다 — 점주에게는
  //    영원히 빈 목록이었다. 이 라우트의 소비자가 0건이라 아무도 몰랐다.
  //    넘기지 않는 것은 권한 확대가 아니다: 비관리자는 백엔드가 본인으로 **강제**한다
  //    (`control_plane.py:251-254`). 역할 판정의 주인은 백엔드 하나뿐이어야 한다.
  const query = consentQuery(view === 'mine' ? identity.actorId : new URL(request.url).searchParams.get('subjectId'));
  return proxyUpstream(
    `${apiUrl.replace(/\/$/, '')}/v1/control/consents${view && view !== 'mine' ? `/${view}` : ''}${query ? `?${query}` : ''}`,
    { headers: { authorization: `Bearer ${identity.accessToken}` } },
  );
}

export async function POST(request: Request) {
  const identity = await getVerifiedIdentity();
  if (!identity) return NextResponse.json({ detail: '로그인이 필요합니다.' }, { status: 401 });

  const fields = consentCommand(await request.json().catch(() => null));
  if (!fields) return NextResponse.json({ detail: '동의 요청 형식이 올바르지 않습니다.' }, { status: 422 });
  if (shouldServeFixture(await e2eBranch())) {
    const id = mockConsents.find(([, purpose]) => purpose === fields.purpose)?.[0] ?? '99999999-9999-4999-8999-999999999999';
    const created = NextResponse.json({ status: 'created', item: mockItem(id, fields.purpose, fields.status) }, { status: 201 });
    // 🔒 픽스처가 **쓰기를 반영해야** 한다. 안 그러면 `B1a` 에서 저장에 성공한 사용자가
    //    루트로 돌아왔다가 게이트에 다시 걸려 무한 왕복한다 — 화면이 아니라 픽스처 탓에
    //    나는 실패이고, 그 실패는 진짜 결함처럼 보인다.
    created.cookies.set(E2E_CONSENT_COOKIE, 'granted', { httpOnly: true, sameSite: 'lax', path: '/' });
    return created;
  }

  const apiUrl = process.env.STOREOS_API_URL;
  if (!apiUrl || !identity.accessToken) {
    return NextResponse.json({ detail: '운영 API 또는 인증 토큰이 구성되지 않았습니다.' }, { status: 503 });
  }
  return proxyUpstream(`${apiUrl.replace(/\/$/, '')}/v1/control/consents`, {
    method: 'POST',
    headers: { authorization: `Bearer ${identity.accessToken}`, 'content-type': 'application/json' },
    // 🔴 **본문을 spread 하지 않는다** (2026-08-17). 예전에는 `{ ...body, subjectId }` 라
    //    클라이언트가 보낸 임의 필드가 그대로 업스트림에 갔다 — `extra="forbid"` 덕에
    //    422 로 막히지만 그것은 **업스트림이 엄격해서** 안전한 것이지 우리가 막은 것이
    //    아니다(`SPEC_화면_배선` §5 절차 5).
    //    🔒 `subjectId` 는 **검증된 신원**에서만 온다 — 철회가 `subject_id == actor_id`
    //    를 요구하므로 여기서 어긋나면 나중에 100% 실패하는 철회 버튼이 된다.
    body: JSON.stringify({
      subjectId: identity.actorId,
      purpose: fields.purpose,
      channel: fields.channel,
      version: fields.version,
      status: fields.status,
      contentDigest: fields.contentDigest,
      expectedEventId: fields.expectedEventId,
      idempotencyKey: fields.idempotencyKey,
    }),
  });
}

export async function DELETE(request: Request) {
  const identity = await getVerifiedIdentity();
  if (!identity) return NextResponse.json({ detail: '로그인이 필요합니다.' }, { status: 401 });

  const body = await request.json().catch(() => null) as { consentId?: string; idempotencyKey?: string; expectedEventId?: string | null } | null;
  // 🔒 예전 정규식 `^[0-9a-f-]{36}$` 은 `------------------------------------` 도
  //    통과시켰다. UUID 형태를 실제로 요구한다.
  if (!isUuid(body?.consentId) || !boundedText(body?.idempotencyKey, 200)
    || (body?.expectedEventId !== null && !isUuid(body?.expectedEventId))) {
    return NextResponse.json({ detail: '철회할 동의를 확인해 주세요.' }, { status: 422 });
  }
  if (shouldServeFixture(await e2eBranch())) {
    const purpose = mockConsents.find(([id]) => id === body.consentId)?.[1] ?? 'unknown';
    return NextResponse.json({ status: 'ok', item: mockItem(body.consentId, purpose, 'revoked') });
  }

  const apiUrl = process.env.STOREOS_API_URL;
  if (!apiUrl || !identity.accessToken) {
    return NextResponse.json({ detail: '운영 API 또는 인증 토큰이 구성되지 않았습니다.' }, { status: 503 });
  }
  return proxyUpstream(
    `${apiUrl.replace(/\/$/, '')}/v1/control/consents/${encodeURIComponent(body.consentId)}/revoke`,
    { method: 'POST', headers: { authorization: `Bearer ${identity.accessToken}`, 'content-type': 'application/json' }, body: JSON.stringify({ idempotencyKey: body.idempotencyKey, expectedEventId: body.expectedEventId }) },
  );
}
