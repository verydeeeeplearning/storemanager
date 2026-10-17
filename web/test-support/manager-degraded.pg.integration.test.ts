import { afterEach, describe, expect, it, vi } from 'vitest';

import { managerTimeoutMs, proxyManagerGet } from '@/lib/manager-bff';
import { loadManagerBriefing } from '@/lib/manager-server';

/**
 * 관통 스모크의 **저하 경로** - `AGENTS.md` §C 의 세 신호 (PLAN_49 M6.2 · D-7).
 *
 * p8e2(2026-10-11, 사용자 결정): 브라우저가 부르지 않는 브리핑 BFF route 를 제거했다.
 * 세 신호를 만드는 곳은 route 가 아니라 서버 로더도 쓰는 `proxyManagerGet` 이므로, 이 시험은 로더가 부르는
 * 같은 호출(`/v1/manager/briefings/today`)로 신호를 확인한다. 로더 `loadManagerBriefing` 은 세 경우 모두
 * 정직한 비가용(null)을 돌려줘야 한다.
 *
 * 🔒 행복 경로만으로는 부족하다. 인접한 `manager-briefing.pg.integration.test.ts` 가
 *    200 을 관통시키지만, 실제로 사용자를 막는 것은 **잠긴 기능·만료된 세션·끊긴 연결**이고
 *    셋은 서로 **다른 처방**을 요구한다. 셋을 한 덩어리로 접으면 영구 차단에 "잠시 후 다시"
 *    를 권하게 된다 - 그 잠시 후는 오지 않는다.
 *
 * 🔒 fixture 로 단락하지 않는다. `E2E_MOCK` 훅은 끄고, 이 시험이 보는 것은 **실 FastAPI 응답**이다.
 *
 * 502(도달 실패)는 401·503 과 **반드시 구분돼야 한다.** 502 가 보이면 배선 자체가
 * 끊긴 것이고, 나머지 둘은 배선이 살아 있다는 증거다.
 */

vi.mock('server-only', () => ({}));
vi.mock('@/lib/auth', () => ({ getVerifiedIdentity: vi.fn() }));
vi.mock('@/lib/manager-briefing-e2e', () => ({ e2eManagerBriefing: async () => undefined }));

const originalApiUrl = process.env.STOREOS_API_URL;

function requireEnv(name: string): string {
  const value = process.env[name];
  if (!value) throw new Error(`degraded loader integration input missing: ${name}`);
  return value;
}

/** 로더가 부르는 호출과 같은 모양으로 상류를 친다. 응답 본문은 정제된 오류 계약이다. */
async function briefing(apiUrl: string, accessToken: string) {
  const response = await proxyManagerGet({
    accessToken,
    apiUrl,
    path: '/v1/manager/briefings/today',
    requestSignal: new AbortController().signal,
    timeoutMs: managerTimeoutMs(undefined),
  });
  return { response, body: await response.json() };
}

/** 같은 상류를 서버 로더로 읽는다. 저하 경로에서는 항상 null 이어야 한다. */
async function loaded(apiUrl: string, accessToken: string) {
  process.env.STOREOS_API_URL = apiUrl;
  return loadManagerBriefing({
    actorId: 'bff-live-owner',
    tenantId: '11111111-1111-1111-1111-111111111111',
    role: 'owner',
    accessToken,
  });
}

describe.skipIf(process.env.STOREOS_BFF_DEGRADED_INTEGRATION !== '1')(
  'Server loader -> FastAPI: 저하 경로 세 신호',
  () => {
    afterEach(() => {
      if (originalApiUrl === undefined) delete process.env.STOREOS_API_URL;
      else process.env.STOREOS_API_URL = originalApiUrl;
    });

    it('🔒 fetch 가 스텁되지 않았다 - 실제 HTTP 를 탄다', () => {
      // 이 확인이 없으면 아래 셋이 스텁 응답을 보고 통과할 수 있다.
      expect(vi.isMockFunction(globalThis.fetch)).toBe(false);
    });

    it('플래그 off → 503, 그리고 재시도를 권하지 않는다', async () => {
      const apiUrl = requireEnv('STOREOS_BFF_GATED_API_URL');
      const { response, body } = await briefing(apiUrl, 'bff-owner-token');
      expect(response.status).toBe(503);
      expect(body.code).toBe('manager_upstream_feature_disabled');
      expect(body.retryable).toBe(false);
      expect(body.featureFlag).toBe('MANAGER_BRIEFING_READ');
      // 🔒 문구와 플래그가 서로 반대를 가리키면 사용자는 문구를 믿는다.
      expect(body.next_safe_action).not.toContain('잠시 후');
      expect(await loaded(apiUrl, 'bff-owner-token')).toBeNull();
    });

    it('플래그 on + 위조 토큰 → 401, 재로그인 안내', async () => {
      const apiUrl = requireEnv('STOREOS_BFF_LIVE_API_URL');
      const { response, body } = await briefing(apiUrl, 'forged-token');
      expect(response.status).toBe(401);
      expect(body.code).toBe('manager_upstream_401');
      expect(body.next_safe_action).toContain('다시 로그인');
      expect(body.retryable).toBe(false);
      expect(await loaded(apiUrl, 'forged-token')).toBeNull();
    });

    it('연결 실패 → 502, 위 둘과 다른 신호', async () => {
      const apiUrl = requireEnv('STOREOS_BFF_DEAD_API_URL');
      const { response, body } = await briefing(apiUrl, 'bff-owner-token');
      expect(response.status).toBe(502);
      expect(body.code).toBe('manager_upstream_unavailable');
      // 도달 실패는 일시적이다 - 여기서는 재시도가 옳은 처방이다.
      expect(body.retryable).toBe(true);
      expect(await loaded(apiUrl, 'bff-owner-token')).toBeNull();
    });
  },
);
