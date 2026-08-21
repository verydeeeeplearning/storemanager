import { managerError, proxyManagerGet, storeDateQuery } from '@/lib/manager-bff';
import { managerProxyContext } from '@/lib/manager-route';

/**
 * 마진·매출 **추이** (PLAN_54 C2 Phase 5).
 *
 * 🔴 이 화면을 "매출 분석" 이라 부르기 어려웠다 — 기간 비교도 추이도 없는 **단일 시점
 *    마진표**였다.
 *
 * 🔒 **옆 라우트(`/api/finance/margins`)와 같은 모양으로 둔다.** 같은 상류·같은 인가·
 *    같은 오류 어휘인데 프록시만 손으로 다시 짜면, 저하 경로에서 한쪽만 다른 문구를
 *    말하게 된다 — 이 레포가 *"영구 차단 ≠ 일시 장애"* 로 이미 겪은 모양이다.
 *
 * ⚠️ `days` 는 `storeDateQuery` 가 모르는 값이라 여기서 자른다. 상류도 422 로 막지만,
 *    형태가 틀린 값을 흘려보내면 화면에는 "불러오지 못했습니다" 로만 보여 원인이 가려진다.
 */
export async function GET(request: Request) {
  const context = await managerProxyContext();
  if (!context.ok) return context.response;

  const params = new URL(request.url).searchParams;
  const query = storeDateQuery(params);
  const days = Number(params.get('days') ?? '7');
  if (!query || !Number.isInteger(days) || days < 1 || days > 30) {
    return managerError(
      400,
      'invalid_margin_trend_query',
      '추이 조회 조건이 올바르지 않습니다.',
      false,
      '매장과 기간을 다시 선택해 주세요.',
    );
  }
  return proxyManagerGet({
    ...context,
    path: '/v1/finance/margin-trend',
    requestSignal: request.signal,
    query: { ...query, days: String(days) },
  });
}
