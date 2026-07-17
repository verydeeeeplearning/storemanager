import {
  delegationPolicyMutation,
  delegationPolicyQuery,
  managerError,
  managerRequestMaxBytes,
  proxyManagerGet,
  proxyManagerJson,
} from '@/lib/manager-bff';
import { managerProxyContext } from '@/lib/manager-route';

export async function GET(request: Request) {
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  const query = delegationPolicyQuery(new URL(request.url).searchParams);
  if (!query) {
    return managerError(
      400,
      'invalid_delegation_policy_query',
      '정책 조회 범위가 올바르지 않습니다.',
      false,
      '매장과 기능 범위를 다시 선택해 주세요.',
    );
  }
  return proxyManagerGet({
    ...context,
    path: '/v1/manager/policies',
    requestSignal: request.signal,
    query,
  });
}

export async function POST(request: Request) {
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  let payload: unknown;
  try {
    const raw = await request.text();
    if (Buffer.byteLength(raw, 'utf8') > managerRequestMaxBytes) {
      return managerError(
        400,
        'manager_request_too_large',
        '요청 범위가 너무 큽니다.',
        false,
        '입력 내용을 줄여 다시 시도해 주세요.',
      );
    }
    payload = JSON.parse(raw);
  } catch {
    return managerError(
      400,
      'invalid_json_body',
      '요청 본문이 올바른 JSON이 아닙니다.',
      false,
      '입력 내용을 다시 확인해 주세요.',
    );
  }
  const body = delegationPolicyMutation(payload);
  if (!body) {
    return managerError(
      400,
      'invalid_delegation_policy_mutation',
      '정책 변경 항목 또는 범위가 올바르지 않습니다.',
      false,
      '현재 version과 표시된 override 필드만 입력해 주세요.',
    );
  }
  return proxyManagerJson({
    ...context,
    path: '/v1/manager/policies',
    requestSignal: request.signal,
    body,
  });
}
