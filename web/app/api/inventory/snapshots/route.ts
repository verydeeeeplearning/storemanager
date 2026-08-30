import { proxyFeaturePost } from '@/lib/manager-feature-route';

/**
 * 재고 스냅샷 등록 (PLAN_54 C8 Phase 3).
 *
 * 🔴 재고 화면의 첫 화면은 *"재고 스냅샷이 아직 없습니다 — POS 또는 수기 재고 입력이
 *    필요합니다"* 였다. 그 **수기 입력을 받는 문이 웹에 없었다.** 백엔드
 *    `POST /v1/inventory/snapshots` 는 처음부터 있었다.
 *
 * 🔒 `sourceMode` 는 `USER_INPUT | CSV` 둘뿐이다(백엔드 `Literal`). 손으로 넣은 수치를
 *    자동 수집으로 기록하면 그 뒤의 모든 판단이 **근거를 잘못 안다** — 신선도 경고가
 *    특히 그렇다.
 */
export async function POST(request: Request) {
  return proxyFeaturePost(request, '/v1/inventory/snapshots', 'inventory-snapshot');
}
