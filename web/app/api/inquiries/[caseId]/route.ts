import { NextResponse } from 'next/server';

import { getVerifiedIdentity } from '@/lib/auth';
import { isUuid } from '@/lib/bff-input';
import { supportCaseId } from '@/lib/support-inquiry';
import { proxyUpstream } from '@/lib/upstream';

type Context = { params: Promise<{ caseId: string }> };

function scopedStore(request: Request): string | null {
  const value = new URL(request.url).searchParams.get('storeId');
  return isUuid(value) ? value : null;
}

function upstreamBase(): string | null {
  const value = process.env.STOREOS_API_URL;
  return value ? value.replace(/\/$/, '') : null;
}

export async function GET(request: Request, { params }: Context) {
  const identity = await getVerifiedIdentity();
  if (!identity) return NextResponse.json({ detail: '로그인이 필요합니다.' }, { status: 401 });
  const caseId = supportCaseId((await params).caseId);
  const storeId = scopedStore(request);
  const base = upstreamBase();
  if (!caseId || !storeId) {
    return NextResponse.json({ detail: '문의 사건번호와 매장을 확인해 주세요.' }, { status: 422 });
  }
  if (!base || !identity.accessToken) {
    return NextResponse.json({ detail: '운영 API 또는 인증 토큰이 구성되지 않았습니다.' }, { status: 503 });
  }
  return proxyUpstream(
    `${base}/v1/inquiries/${encodeURIComponent(caseId)}?storeId=${encodeURIComponent(storeId)}`,
    { headers: { authorization: `Bearer ${identity.accessToken}` } },
  );
}
