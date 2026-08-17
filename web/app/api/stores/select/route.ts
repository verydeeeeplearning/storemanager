import { NextResponse } from 'next/server';

import { getVerifiedIdentity } from '@/lib/auth';
import { loadOnboardingStatus } from '@/lib/onboarding-server';
import { STORE_COOKIE, isSwitchableTo } from '@/lib/store-context';

/**
 * 매장 전환 `E0` — 보고 있는 매장을 바꾼다 (`SPEC_화면_배선` §7.5).
 *
 * 🔒 **브라우저가 보낸 id 를 그대로 심지 않는다.** 서버가 온보딩 상태를 다시 읽어 그
 *    목록 안에 있을 때만 쿠키를 쓴다. 아무 값이나 심으면 그 뒤 모든 조회가 403 이 되고
 *    점주는 **아무 화면도 못 보는 상태에 갇힌다** — 쿠키는 `httpOnly` 라 콘솔로도 못 지운다.
 *    (같은 자리를 `storeos_e2e_branch` 에서 한 번 겪었다.)
 *
 * 🔒 **POST 다.** GET 링크로 두면 남의 사이트 이미지 태그 하나로 점주가 보는 매장이 바뀐다.
 */
export async function POST(request: Request) {
  const identity = await getVerifiedIdentity();
  if (!identity) {
    return NextResponse.json({ detail: '로그인이 필요합니다.' }, { status: 401 });
  }

  let payload: unknown;
  try {
    payload = await request.json();
  } catch {
    return NextResponse.json({ detail: '요청 형식이 올바르지 않습니다.' }, { status: 400 });
  }
  const storeId = (payload as { storeId?: unknown } | null)?.storeId;

  const status = await loadOnboardingStatus();
  if (!status) {
    // 🔒 목록을 못 읽었으면 **바꾸지 않는다.** 검증할 근거가 없는 채로 심는 것과 같다.
    return NextResponse.json({ detail: '매장 목록을 확인하지 못했습니다.' }, { status: 503 });
  }
  if (!isSwitchableTo(status.stores, storeId)) {
    return NextResponse.json({ detail: '선택할 수 없는 매장입니다.' }, { status: 400 });
  }

  const response = NextResponse.json({ status: 'ok', storeId });
  response.cookies.set(STORE_COOKIE, String(storeId), {
    httpOnly: true,
    sameSite: 'lax',
    path: '/',
    // 🔒 세션 쿠키가 아니다 — 설계가 "마지막 선택 매장 persist" 를 명시한다. 브라우저를
    //    닫을 때마다 1호점으로 돌아가면 다점포 점주는 매번 다시 고른다.
    maxAge: 60 * 60 * 24 * 180,
  });
  return response;
}
