import { forwardSalesImport } from '@/lib/sales-import-bff';

/**
 * 가져오기 이력(GET)과 확정(POST) — P71-F050.
 *
 * 🔒 확정 본문은 미리보기의 `approval_digest`를 포함해야 한다. 같은 파일을 다시 확정하면 새 행 없이
 *    200으로 기존 배치를 돌려준다.
 */
export async function GET(request: Request) {
  return forwardSalesImport(request, {
    path: '/v1/finance/sales-imports',
    method: 'GET',
    query: ['store_id', 'limit'],
  });
}

export async function POST(request: Request) {
  return forwardSalesImport(request, {
    path: '/v1/finance/sales-imports',
    method: 'POST',
    command: 'confirm',
  });
}
