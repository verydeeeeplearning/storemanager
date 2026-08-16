import { NextResponse } from 'next/server';
import { getVerifiedIdentity } from '@/lib/auth';

/**
 * E2E 갈래 시딩. `branch: null` 을 주면 **해제**한다.
 *
 * 🔒 해제 경로가 필요한 이유: 이 쿠키는 `httpOnly` 라 **브라우저 콘솔에서 못 지운다.**
 *    한 번 갈래를 심으면 그 탭은 계속 고정 fixture 를 보게 되고, 로컬에서 실 백엔드를
 *    붙여 놓고도 "왜 실데이터가 아니지?" 로 헤매게 된다(2026-08-17 실제로 그랬다).
 *    시크릿 창을 새로 여는 것 말고는 빠져나올 길이 없었다.
 */
export async function POST(request: Request) {
  if (process.env.NODE_ENV === 'production' || process.env.E2E_MOCK !== '1') return NextResponse.json({ detail: 'not_found' }, { status: 404 });
  const identity = await getVerifiedIdentity();
  if (!identity) return NextResponse.json({ detail: 'unauthorized' }, { status: 401 });
  const body = await request.json() as { branch?: string | null };

  // 🔒 `null` 은 **명시적 해제**다. `undefined`(키 자체가 없음)와 구분한다 — 후자는
  //    실수로 빠뜨린 것이므로 종전대로 422 로 막는다.
  if (body.branch === null) {
    const cleared = NextResponse.json({ status: 'cleared', tenantId: identity.tenantId });
    cleared.cookies.delete('storeos_e2e_branch');
    return cleared;
  }
  if (!body.branch) return NextResponse.json({ detail: 'branch_required' }, { status: 422 });

  const response = NextResponse.json({ status: 'seeded', branch: body.branch, tenantId: identity.tenantId });
  response.cookies.set('storeos_e2e_branch', body.branch, { httpOnly: true, sameSite: 'lax', path: '/' });
  return response;
}
