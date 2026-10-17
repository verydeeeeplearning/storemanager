import { forwardSalesImport } from '@/lib/sales-import-bff';

/** 미리보기 — 아무것도 저장하지 않는다(P71-F050). */
export async function POST(request: Request) {
  return forwardSalesImport(request, {
    path: '/v1/finance/sales-imports/preview',
    method: 'POST',
    command: 'preview',
  });
}
