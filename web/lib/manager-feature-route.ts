import {
  featureMutation,
  managerError,
  managerRequestMaxBytes,
  proxyManagerJson,
  proxyManagerPatch,
  proxyManagerPut,
  type FeatureMutationKind,
} from '@/lib/manager-bff';
import { managerProxyContext } from '@/lib/manager-route';

type Forward = typeof proxyManagerJson;

async function proxyFeatureWrite(
  forward: Forward,
  request: Request,
  path: string,
  kind: FeatureMutationKind,
  query?: Readonly<Record<string, string>>,
  e2eFixture?: () => Promise<Response | undefined>,
  upstreamDetails?: ReadonlySet<string>,
) {
  let payload: unknown;
  try {
    const raw = await request.text();
    if (Buffer.byteLength(raw, 'utf8') > managerRequestMaxBytes) {
      return managerError(400, 'manager_request_too_large', '요청 범위가 너무 큽니다.', false, '입력 내용을 줄여 다시 시도해 주세요.');
    }
    payload = JSON.parse(raw);
  } catch {
    return managerError(400, 'invalid_json_body', '요청 본문이 올바른 JSON이 아닙니다.', false, '입력 내용을 다시 확인해 주세요.');
  }
  const body = featureMutation(kind, payload);
  if (!body) {
    return managerError(400, 'invalid_feature_mutation', '요청 항목 또는 형식이 올바르지 않습니다.', false, '표시된 필드만 입력해 주세요.');
  }
  // E2E 서버측 mock 훅(SSOT §5) — 본문 검증 통과 후 단락한다. 훅 자체가 세션 인증을
  // 게이트하며, upstream(apiUrl) 구성만 불요하므로 managerProxyContext보다 앞이다.
  const fixture = e2eFixture ? await e2eFixture() : undefined;
  if (fixture) return fixture;
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  return forward({
    ...context,
    path,
    requestSignal: request.signal,
    query,
    body,
    upstreamDetails,
  });
}

export async function proxyFeaturePost(
  request: Request,
  path: string,
  kind: FeatureMutationKind,
  query?: Readonly<Record<string, string>>,
  e2eFixture?: () => Promise<Response | undefined>,
  upstreamDetails?: ReadonlySet<string>,
) {
  return proxyFeatureWrite(
    proxyManagerJson,
    request,
    path,
    kind,
    query,
    e2eFixture,
    upstreamDetails,
  );
}

/**
 * 같은 POST 인데 **인자를 이름으로** 받는다 (PLAN_54 C6 Phase 5).
 *
 * 🔒 이유는 스타일이 아니라 **감시 범위**다. BFF↔백엔드 경로 대조 센서는 `path:` 명명
 *    인자만 통째로 읽는다. 자리인자 + 동적 세그먼트는 *"아직 대조 못 함"* 목록으로
 *    떨어지는데, `/v1/schedules/drafts/${'{'}draftId{'}'}/approval-request` 처럼 **변수가
 *    id 이고 마지막 칸이 리터럴**인 경로는 사실 그냥 대조할 수 있다 — 자리인자로 쓰면
 *    그 사실이 사라진다. `proxyFeaturePut`·`proxyFeaturePatch` 가 같은 이유로 이 모양이다.
 *
 * ⚠️ 정적 경로에는 굳이 쓰지 않는다. 그쪽은 자리인자로도 이미 대조된다.
 */
export async function proxyFeaturePostAt(input: {
  request: Request;
  path: string;
  kind: FeatureMutationKind;
  query?: Readonly<Record<string, string>>;
  e2eFixture?: () => Promise<Response | undefined>;
  upstreamDetails?: ReadonlySet<string>;
}) {
  return proxyFeatureWrite(
    proxyManagerJson,
    input.request,
    input.path,
    input.kind,
    input.query,
    input.e2eFixture,
    input.upstreamDetails,
  );
}

/**
 * PLAN_54 C5 Phase 6 — 업무 지시 상태 변경.
 *
 * 🔒 **본문 검증은 POST 와 똑같은 문을 지난다.** 메서드가 다르다고 검증을 건너뛰면
 *    `FeatureMutationKind` 가 지키는 것이 절반만 지켜지고, 그 절반이 어느 쪽인지는
 *    호출부를 다 읽어야만 알 수 있다.
 *
 * ⚠️ **인자를 이름으로 받는 이유는 스타일이 아니다.** BFF↔백엔드 경로 대조 센서는
 *    `path:` 명명인자만 통째로 읽고, 자리인자 + 동적 세그먼트는 *"아직 대조 못 함"*
 *    목록으로 떨어진다. `/v1/staff-tasks/${'{'}taskId{'}'}` 는 백엔드
 *    `/v1/staff-tasks/{task_id}` 와 정확히 대응해 **대조할 수 있는데**, 자리인자로
 *    쓰면 그 사실이 사라진다. 같은 이유가 이미 `operation-routes.ts` 에 적혀 있다 —
 *    *"허용목록은 한 줄씩 통째로 읽혀야 한다: 사람이 grep 할 때도, 센서가 셀 때도."*
 */
export async function proxyFeaturePatch(input: {
  request: Request;
  path: string;
  kind: FeatureMutationKind;
  query?: Readonly<Record<string, string>>;
}) {
  return proxyFeatureWrite(
    proxyManagerPatch,
    input.request,
    input.path,
    input.kind,
    input.query,
  );
}

/**
 * PLAN_54 C6 Phase 3 — 직원 근무 가능 입력(전체 교체).
 *
 * ⚠️ `proxyFeaturePatch` 와 **같은 이유로 인자를 이름으로 받는다** — BFF↔백엔드 경로 대조
 *    센서가 `path:` 명명인자만 통째로 읽는다. 자리인자로 쓰면 대조할 수 있는 경로가
 *    *"아직 대조 못 함"* 목록으로 조용히 떨어진다.
 */
export async function proxyFeaturePut(input: {
  request: Request;
  path: string;
  kind: FeatureMutationKind;
  query?: Readonly<Record<string, string>>;
}) {
  return proxyFeatureWrite(proxyManagerPut, input.request, input.path, input.kind, input.query);
}
