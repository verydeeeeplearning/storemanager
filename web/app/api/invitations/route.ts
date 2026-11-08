import { NextResponse } from 'next/server';

import { getVerifiedIdentity } from '@/lib/auth';
import { proxyUpstream } from '@/lib/upstream';

/**
 * `F0` 초대 **발급·목록** BFF (`E5b` 구성원·초대가 쓴다).
 *
 * 🔒 **발급은 tenant-scope 다.** 초대를 내는 사람은 이미 소속이 있다. 수락(`/accept`)만
 *    user-scope 이고, 그쪽은 별도 라우트로 분리해 두 문이 섞이지 않게 했다.
 *
 * 🔒 **허용 필드만 재구성해 전달한다**(`SPEC` §5 절차 5). 본문을 그대로 흘리면 업스트림이
 *    `extra="forbid"` 로 422 를 주거나, 더 나쁘게는 우리가 검토하지 않은 필드가 지나간다.
 */

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
const INVITABLE_ROLES = new Set(['staff', 'store_manager']);

type IssueBody = {
  storeId?: unknown;
  role?: unknown;
  inviteeLabel?: unknown;
  ttlDays?: unknown;
  hireDate?: unknown;
  hourlyWageKrw?: unknown;
};

const DATE = /^\d{4}-\d{2}-\d{2}$/;

function upstreamBase(): string | null {
  const apiUrl = process.env.STOREOS_API_URL;
  return apiUrl ? apiUrl.replace(/\/$/, '') : null;
}

export async function GET(request: Request) {
  const identity = await getVerifiedIdentity();
  if (!identity) return NextResponse.json({ detail: '로그인이 필요합니다.' }, { status: 401 });

  const storeId = new URL(request.url).searchParams.get('storeId');
  if (!storeId || !UUID.test(storeId)) {
    return NextResponse.json({ detail: '매장을 선택해 주세요.' }, { status: 422 });
  }

  const base = upstreamBase();
  if (!base || !identity.accessToken) {
    return NextResponse.json({ detail: '운영 API 또는 인증 토큰이 구성되지 않았습니다.' }, { status: 503 });
  }
  return proxyUpstream(`${base}/v1/invitations?storeId=${encodeURIComponent(storeId)}`, {
    headers: { authorization: `Bearer ${identity.accessToken}` },
  });
}

export async function POST(request: Request) {
  const identity = await getVerifiedIdentity();
  if (!identity) return NextResponse.json({ detail: '로그인이 필요합니다.' }, { status: 401 });

  const body = (await request.json().catch(() => null)) as IssueBody | null;
  const storeId = typeof body?.storeId === 'string' ? body.storeId : '';
  const role = typeof body?.role === 'string' ? body.role : 'staff';
  if (!UUID.test(storeId)) {
    return NextResponse.json({ detail: '매장을 선택해 주세요.' }, { status: 422 });
  }
  // 🔒 `owner`·`hq_admin` 은 초대로 만들 수 없다 — 백엔드도 막지만, 여기서 먼저 막아
  //    "링크 하나가 테넌트 전역 권한을 민팅" 이라는 모양이 BFF 를 통과하지 않게 한다.
  if (!INVITABLE_ROLES.has(role)) {
    return NextResponse.json({ detail: '초대로 지정할 수 없는 역할입니다.' }, { status: 422 });
  }
  const label = typeof body?.inviteeLabel === 'string' ? body.inviteeLabel.trim().slice(0, 40) : '';
  const ttlDays =
    typeof body?.ttlDays === 'number' && Number.isInteger(body.ttlDays) ? body.ttlDays : undefined;
  if (ttlDays !== undefined && (ttlDays < 1 || ttlDays > 30)) {
    return NextResponse.json({ detail: '유효기간은 1~30일 사이여야 합니다.' }, { status: 422 });
  }

  const hireDate = typeof body?.hireDate === 'string' && body.hireDate ? body.hireDate : undefined;
  if (hireDate !== undefined && !DATE.test(hireDate)) {
    return NextResponse.json({ detail: '입사일 형식이 올바르지 않습니다.' }, { status: 422 });
  }
  const hourlyWageKrw =
    typeof body?.hourlyWageKrw === 'number' && Number.isInteger(body.hourlyWageKrw)
      ? body.hourlyWageKrw
      : undefined;
  if (body?.hourlyWageKrw !== undefined && body.hourlyWageKrw !== null && hourlyWageKrw === undefined) {
    return NextResponse.json({ detail: '시급은 원 단위 정수여야 합니다.' }, { status: 422 });
  }
  if (hourlyWageKrw !== undefined && (hourlyWageKrw < 1 || hourlyWageKrw > 1_000_000)) {
    return NextResponse.json({ detail: '시급 범위가 올바르지 않습니다.' }, { status: 422 });
  }

  const base = upstreamBase();
  if (!base || !identity.accessToken) {
    return NextResponse.json({ detail: '운영 API 또는 인증 토큰이 구성되지 않았습니다.' }, { status: 503 });
  }
  return proxyUpstream(`${base}/v1/invitations`, {
    method: 'POST',
    headers: {
      authorization: `Bearer ${identity.accessToken}`,
      'content-type': 'application/json',
    },
    body: JSON.stringify({
      storeId,
      role,
      ...(label ? { inviteeLabel: label } : {}),
      ...(ttlDays !== undefined ? { ttlDays } : {}),
      ...(hireDate !== undefined ? { hireDate } : {}),
      ...(hourlyWageKrw !== undefined ? { hourlyWageKrw } : {}),
    }),
  });
}
