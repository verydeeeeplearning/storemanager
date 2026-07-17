import 'server-only';

import { getVerifiedIdentity } from '@/lib/auth';
import { managerError, managerTimeoutMs } from '@/lib/manager-bff';

export async function managerProxyContext() {
  const identity = await getVerifiedIdentity();
  if (!identity) {
    return {
      ok: false as const,
      response: managerError(
        401,
        'unauthorized',
        '로그인이 필요합니다.',
        false,
        '다시 로그인해 주세요.',
      ),
    };
  }
  const apiUrl = process.env.STOREOS_API_URL;
  if (!identity.accessToken || !apiUrl) {
    return {
      ok: false as const,
      response: managerError(
        503,
        'manager_upstream_not_configured',
        '운영 API 또는 인증 토큰이 구성되지 않았습니다.',
        true,
        '잠시 뒤 다시 시도해 주세요.',
      ),
    };
  }
  return {
    ok: true as const,
    accessToken: identity.accessToken,
    apiUrl,
    timeoutMs: managerTimeoutMs(process.env.STOREOS_BFF_TIMEOUT_MS),
  };
}
