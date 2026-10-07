import 'server-only';

import { getVerifiedIdentity } from '@/lib/auth';
import { parseModelSpendUsage } from '@/lib/model-spend';

/**
 * 이번 달 모델 비용 서버 로더 (PLAN_70 Phase 2 선행 P1).
 *
 * 구 화면은 브라우저가 BFF `/api/dashboard` 를 거쳐 읽었다. 그 BFF 는 이 칸이 유일한
 * 호출처였으므로 GS-1 에서 지우고, 새 셸 화면(`/settings/policy`)은 서버에서 상류
 * `GET /v1/dashboard/overview` 를 직접 부른다.
 *
 * 🔒 **실패하면 `null` 이다.** 세션 없음, API 주소 없음, 상류 거절(운영 역할이 아니면 403),
 *    도달 실패, 모양이 다른 응답을 모두 `null` 로 접는다. 화면은 `null` 을 `0원` 이 아니라
 *    `집계 없음` 으로 그린다 — 0 으로 떨어뜨리면 *"아직 안 썼다"* 로 읽힌다.
 */
export async function loadModelSpendUsage(): Promise<number | null> {
  const identity = await getVerifiedIdentity();
  const apiUrl = process.env.STOREOS_API_URL;
  if (!identity?.accessToken || !apiUrl) return null;
  try {
    const response = await fetch(`${apiUrl.replace(/\/$/, '')}/v1/dashboard/overview`, {
      headers: { authorization: `Bearer ${identity.accessToken}` },
      cache: 'no-store',
      signal: AbortSignal.timeout(10_000),
    });
    if (!response.ok) return null;
    return parseModelSpendUsage(await response.json().catch(() => null));
  } catch {
    return null;
  }
}
