import { NextResponse } from 'next/server';
import { proxyFeaturePostAt } from '@/lib/manager-feature-route';

/**
 * 확인 카드의 결정 — ✓ 확인 · ✗ 이번엔 아니오 · 철회 (`PLAN_61` P6.13).
 *
 * 🔴 **셋이 함께 있어야 한다.** 확인만 있고 철회가 없으면 잘못 누른 ✓ 하나가 되돌릴 수
 *    없는 결정이 되어 영업을 막는다. 그리고 거절(`decline`)은 철회가 **아니다** —
 *    성숙도는 그대로고 *"언제 다시 묻는가"* 만 바뀐다.
 *
 * 🔒 **허용 목록을 한 줄씩 통째로 적는다.** 경로를 `/v1/standards/${decision}` 로
 *    조립하면 BFF↔백엔드 대조 센서가 호출자를 못 본다([[assembled-paths-erase-the-caller]]).
 */
const ROUTES = {
  confirm: '/v1/standards/confirm',
  decline: '/v1/standards/decline',
  withdraw: '/v1/standards/withdraw',
} as const;

export async function POST(
  request: Request,
  { params }: { params: Promise<{ decision: string }> },
) {
  const { decision } = await params;
  const path = ROUTES[decision as keyof typeof ROUTES];
  if (!path) {
    return NextResponse.json({ detail: '알 수 없는 요청입니다.' }, { status: 404 });
  }
  return proxyFeaturePostAt({ request, path, kind: 'standard-decision' });
}
