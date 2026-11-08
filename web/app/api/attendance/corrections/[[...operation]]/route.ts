import { e2eBranch } from '@/lib/e2e-branch';
import { shouldServeFixture } from '@/lib/e2e-mock';
import { e2eLaborFixture } from '@/lib/labor-e2e';
import { managerCaseId, managerError, proxyManagerGet, storeRangeQuery } from '@/lib/manager-bff';
import { proxyFeaturePost } from '@/lib/manager-feature-route';
import { managerProxyContext } from '@/lib/manager-route';

type Context = { params: Promise<{ operation?: string[] }> };

/**
 * 직원 정정 신청 `F3b` 의 E2E 갈래.
 *
 * 🔒 **409 갈래가 있어야 한다.** 같은 근태 행에 이미 열린 정정이 있으면 백엔드가 409 를
 *    주는데, 목록 엔드포인트가 없어 화면이 **미리 잠글 수 없다**. 그래서 그 갈래가 실제로
 *    "이미 접수됨" 으로 보이는지는 E2E 로만 확인할 수 있다.
 *
 * ⚠️ `proxyFeaturePost` 는 본문 검증 **뒤**에 이 훅을 부른다 — E2E 도 실제 검증을 지난다.
 */
async function staffCorrectionFixture(): Promise<Response | undefined> {
  const branch = await e2eBranch();
  if (!shouldServeFixture(branch)) return undefined;
  if (branch === 'staff-attendance-conflict') {
    return Response.json(
      {
        code: 'manager_upstream_409',
        message: '요청을 처리하지 못했습니다.',
        retryable: false,
        next_safe_action: '이미 접수되었거나 상태가 바뀌었습니다 — 최신 상태를 확인해 주세요.',
        trace_ref: null,
      },
      { status: 409 },
    );
  }
  if (branch === 'staff-attendance-month') {
    return Response.json({ id: 'bbbbbbbb-2222-4bbb-8bbb-bbbbbbbbbbb9', state: 'pending', version: 1 }, { status: 201 });
  }
  return undefined;
}

export async function GET(request: Request, { params }: Context) {
  const parts = (await params).operation ?? [];
  // 본인의 정정 요청 목록 (P71-F020). 서버가 로그인한 사람의 요청만 돌려준다.
  if (parts.length === 1 && parts[0] === 'mine') {
    const query = storeRangeQuery(new URL(request.url).searchParams);
    if (!query) return managerError(400, 'invalid_correction_query', '정정 요청 조회 범위가 올바르지 않습니다.', false, '매장과 기간을 다시 선택해 주세요.');
    const context = await managerProxyContext();
    if (!context.ok) return context.response;
    return proxyManagerGet({ ...context, path: '/v1/attendance/corrections/mine', requestSignal: request.signal, query });
  }
  const correctionId = parts.length === 1 ? managerCaseId(parts[0]) : null;
  if (!correctionId) return managerError(404, 'correction_route_not_found', '근태 정정 요청을 찾을 수 없습니다.', false, '예외 목록에서 다시 선택해 주세요.');
  // E2E fixture는 자체 인증 게이트를 가진다 — upstream 구성 없이 동작해야 하므로 context보다 앞.
  const fixture = await e2eLaborFixture('correction');
  if (fixture) return fixture;
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  return proxyManagerGet({ ...context, path: `/v1/attendance/corrections/${correctionId}`, requestSignal: request.signal });
}

export async function POST(request: Request, { params }: Context) {
  const parts = (await params).operation ?? [];
  if (parts.length === 0) {
    return proxyFeaturePost(
      request,
      '/v1/attendance/corrections',
      'attendance-correction',
      undefined,
      staffCorrectionFixture,
    );
  }
  const correctionId = parts.length === 2 ? managerCaseId(parts[0]) : null;
  const action = parts[1];
  const kinds = {
    decision: 'attendance-decision',
    dispute: 'attendance-dispute',
    withdraw: 'attendance-withdraw',
  } as const;
  const kind = action && Object.hasOwn(kinds, action) ? kinds[action as keyof typeof kinds] : null;
  if (!correctionId || !kind) return managerError(404, 'correction_route_not_found', '지원하지 않는 근태 정정 변경입니다.', false, '정정 요청에서 다시 선택해 주세요.');
  return proxyFeaturePost(
    request,
    `/v1/attendance/corrections/${correctionId}/${action}`,
    kind,
    undefined,
    action === 'decision' ? () => e2eLaborFixture('decision') : undefined,
  );
}
