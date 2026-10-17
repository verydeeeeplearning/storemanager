import { forwardSalesImport } from '@/lib/sales-import-bff';

/**
 * 판매 원천 대사 — 같은 날짜·메뉴를 POS, 파일, 직접 입력이 어떻게 말하는지 비교한다(P71-F051).
 * 읽기 전용이며 집계에 쓰인 원천과 쓰이지 않은 원천을 구분해 돌려준다.
 */
export async function GET(request: Request) {
  return forwardSalesImport(request, {
    path: '/v1/finance/sales-reconciliation',
    method: 'GET',
    query: ['store_id', 'date_from', 'date_to'],
  });
}
