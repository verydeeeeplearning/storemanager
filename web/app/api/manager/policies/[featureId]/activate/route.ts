import {
  delegationPolicyActivationMutation,
  managerError,
  managerFeatureId,
  managerRequestMaxBytes,
  proxyManagerJson,
} from '@/lib/manager-bff';
import { managerProxyContext } from '@/lib/manager-route';

type Context = { params: Promise<{ featureId: string }> };

export async function POST(request: Request, { params }: Context) {
  const featureId = managerFeatureId((await params).featureId);
  if (!featureId) {
    return managerError(400, 'invalid_feature_id', '기능 범위가 올바르지 않습니다.', false, '정책 기능을 다시 선택해 주세요.');
  }
  let raw: unknown;
  try {
    const text = await request.text();
    if (Buffer.byteLength(text, 'utf8') > managerRequestMaxBytes) throw new Error('too large');
    raw = JSON.parse(text);
  } catch {
    raw = null;
  }
  const body = delegationPolicyActivationMutation(raw);
  if (!body) {
    return managerError(400, 'invalid_policy_activation', '정책 활성화 요청이 올바르지 않습니다.', false, 'version과 현재 version을 다시 확인해 주세요.');
  }
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  return proxyManagerJson({
    ...context,
    path: `/v1/manager/policies/${featureId}/activate`,
    requestSignal: request.signal,
    body,
  });
}
