import { NextResponse } from 'next/server';
import { getVerifiedIdentity } from '@/lib/auth';
import { e2eBranch } from '@/lib/e2e-branch';
import { shouldServeFixture } from '@/lib/e2e-mock';
import { allPresent, boundedText, isUuid } from '@/lib/bff-input';
import { proxyUpstream } from '@/lib/upstream';

export async function POST(request: Request) {
  const identity = await getVerifiedIdentity();
  if (!identity) return NextResponse.json({ detail: '로그인이 필요합니다.' }, { status: 401 });
  const body = await request.json().catch(() => null) as { surface?: string; action?: string; idempotencyKey?: string; storeId?: string } | null;
  // 🔒 상한은 업스트림 `ProductActionBody` 와 같다(`main.py:166-169`). 여기서 자르면
  //    거절될 요청이 업스트림까지 가지 않고, 로그·트레이스도 그만큼 작아진다.
  const fields = allPresent({
    surface: boundedText(body?.surface, 50),
    action: boundedText(body?.action, 200),
    idempotencyKey: boundedText(body?.idempotencyKey, 200),
  });
  // 🔒 `storeId` 는 선택이지만, **있으면 UUID 여야 한다.** 형태가 틀린 값을 흘려보내면
  //    업스트림이 422 를 주고 화면에는 "불러오지 못했습니다" 로만 보인다.
  const storeId = body?.storeId === undefined ? undefined : (isUuid(body.storeId) ? body.storeId : null);
  if (!fields || storeId === null) return NextResponse.json({ detail: '요청 형식이 올바르지 않습니다.' }, { status: 422 });
  if (shouldServeFixture(await e2eBranch())) return NextResponse.json({ status: 'proposal_pending', store_id: storeId ?? null, external_effect: false, execution_performed: false, execution_authorized: false, detail: `${fields.action} 제안이 저장되었습니다. 실행은 수행되지 않았습니다.` });
  const apiUrl = process.env.STOREOS_API_URL;
  if (!apiUrl || !identity.accessToken) return NextResponse.json({ detail: '운영 API 또는 인증 토큰이 구성되지 않았습니다.' }, { status: 503 });
  // 클라이언트 본문 전체를 그대로 전달하지 않고, 허용 필드만 추려 재구성한다.
  const forwarded = { ...fields, storeId };
  return proxyUpstream(`${apiUrl.replace(/\/$/, '')}/v1/actions`, {
    method: 'POST',
    headers: { authorization: `Bearer ${identity.accessToken}`, 'content-type': 'application/json' },
    body: JSON.stringify(forwarded),
  });
}
