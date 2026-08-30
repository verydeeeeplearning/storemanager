import { managerError, managerSkuToken } from '@/lib/manager-bff';
import { proxyFeaturePut } from '@/lib/manager-feature-route';

type Context = { params: Promise<{ sku: string }> };

/**
 * 재고 발주 정책 등록·갱신 (PLAN_54 C8 Phase 3).
 *
 * 🔴 **이 라우트가 없어서 `PUT /v1/inventory/policies/{sku}` 는 부를 수 없는 문이었다.**
 *    그 사이 재고 화면은 품목마다 *"발주 정책이 없어 판단하지 못했습니다"* 를 띄우고
 *    있었다 — 정책을 넣을 방법을 주지 않으면서. 읽기(`/v1/inventory/status`)만 뚫려
 *    있던 것이 원인이고, 증상은 결함이 아니라 **정상 안내처럼** 보였다.
 *
 * 🔒 `PUT` 인 이유는 제출이 **전체 교체**이기 때문이다(`expectedVersion` CAS + 새 버전
 *    행). 부분 갱신처럼 보이는 `PATCH` 로 감싸면 화면이 "한 칸만 고치면 되겠지" 로
 *    읽고, 빠진 칸이 조용히 옛 값으로 남는다.
 */
export async function PUT(request: Request, { params }: Context) {
  const sku = managerSkuToken((await params).sku ?? '');
  if (!sku) {
    return managerError(400, 'invalid_inventory_sku', '품목 이름이 올바르지 않습니다.', false, '재고 목록에서 품목을 다시 선택해 주세요.');
  }
  return proxyFeaturePut({
    request,
    path: `/v1/inventory/policies/${encodeURIComponent(sku)}`,
    kind: 'inventory-policy',
  });
}
