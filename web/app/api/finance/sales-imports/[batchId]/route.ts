import { NextResponse } from 'next/server';
import { isUuid } from '@/lib/bff-input';
import { forwardSalesImport } from '@/lib/sales-import-bff';

/** 가져오기 한 건의 행별 결과. 원본 파일 바이트는 돌려주지 않는다. */
export async function GET(request: Request, context: { params: Promise<{ batchId: string }> }) {
  const { batchId } = await context.params;
  if (!isUuid(batchId)) return NextResponse.json({ detail: 'not_found' }, { status: 404 });
  return forwardSalesImport(request, {
    path: `/v1/finance/sales-imports/${batchId}`,
    method: 'GET',
  });
}
