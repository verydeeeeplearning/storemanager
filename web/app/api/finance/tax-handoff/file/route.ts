import { forwardTaxHandoff } from '@/lib/tax-handoff-bff';

/** 세무 담당자 전달 CSV 내려받기(P71-F027). UTF-8 BOM을 포함한 바이트를 그대로 전달한다. */
export async function GET(request: Request) {
  return forwardTaxHandoff(request, { path: '/v1/finance/tax-handoff/file', binary: true });
}
