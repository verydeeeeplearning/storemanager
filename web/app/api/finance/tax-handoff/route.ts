import { forwardTaxHandoff } from '@/lib/tax-handoff-bff';

/**
 * 세무 담당자 전달 파일 미리보기 — 합계, 점검 목록, 미리볼 행(P71-F027).
 * 읽기 전용이며 어디에도 보내지 않는다.
 */
export async function GET(request: Request) {
  return forwardTaxHandoff(request, { path: '/v1/finance/tax-handoff' });
}
