import { forwardSalesImport } from '@/lib/sales-import-bff';

/** 지원하는 파일 형식과 각 형식의 근거 상태(검증됨, 초안, 대표 파일 필요). */
export async function GET(request: Request) {
  return forwardSalesImport(request, {
    path: '/v1/finance/sales-imports/formats',
    method: 'GET',
  });
}
