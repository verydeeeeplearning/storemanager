import { managerError, managerPathToken, proxyManagerGet } from '@/lib/manager-bff';
import { managerProxyContext } from '@/lib/manager-route';

type Context = { params: Promise<{ receiptId: string }> };

export async function GET(request: Request, { params }: Context) {
  const receiptId = managerPathToken((await params).receiptId, 200);
  if (!receiptId) {
    return managerError(400, 'invalid_receipt_id', '실행 영수증 식별자가 올바르지 않습니다.', false, '케이스에 연결된 영수증을 다시 선택해 주세요.');
  }
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  return proxyManagerGet({
    ...context,
    path: `/v1/manager/action-receipts/${encodeURIComponent(receiptId)}`,
    requestSignal: request.signal,
  });
}
