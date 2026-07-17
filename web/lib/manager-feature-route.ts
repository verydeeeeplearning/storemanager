import {
  featureMutation,
  managerError,
  managerRequestMaxBytes,
  proxyManagerJson,
  type FeatureMutationKind,
} from '@/lib/manager-bff';
import { managerProxyContext } from '@/lib/manager-route';

export async function proxyFeaturePost(
  request: Request,
  path: string,
  kind: FeatureMutationKind,
  query?: Readonly<Record<string, string>>,
  e2eFixture?: () => Promise<Response | undefined>,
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
  return proxyManagerJson({ ...context, path, requestSignal: request.signal, query, body });
}
