import { getVerifiedIdentity } from '@/lib/auth';
import {
  managerError,
  managerTimeoutMs,
  proxyManagerGet,
} from '@/lib/manager-bff';

export async function GET(request: Request) {
  const identity = await getVerifiedIdentity();
  if (!identity) {
    return managerError(
      401,
      'unauthorized',
      '로그인이 필요합니다.',
      false,
      '다시 로그인해 주세요.',
    );
  }
  if (!identity.accessToken || !process.env.STOREOS_API_URL) {
    return managerError(
      503,
      'manager_upstream_not_configured',
      '운영 API 또는 인증 토큰이 구성되지 않았습니다.',
      true,
      '잠시 후 다시 시도해 주세요.',
    );
  }
  return proxyManagerGet({
    accessToken: identity.accessToken,
    apiUrl: process.env.STOREOS_API_URL,
    path: '/v1/manager/briefings/today',
    requestSignal: request.signal,
    searchParams: new URL(request.url).searchParams,
    timeoutMs: managerTimeoutMs(process.env.STOREOS_BFF_TIMEOUT_MS),
  });
}
