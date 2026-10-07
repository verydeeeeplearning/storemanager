import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { getVerifiedIdentity } from '@/lib/auth';
import { loadStoreScopedRead } from '@/lib/feature-server';

/**
 * 매장 범위 단건 조회 로더 — **매장을 상류까지 싣는가** (PLAN_70 Phase 2 W2).
 *
 * 🔴 공고 상세 BFF(`/api/grants/opportunities/[opportunityId]`)는 `storeId` 를 받고도 버려서,
 *    상세가 어느 매장이 묻는지 모른 채 *"만들 수 있습니다"* 를 답한 적이 있다(2026-08-27).
 *    그 BFF 는 호출처가 없어 삭제했고, 같은 상세를 서버에서 직접 부르는 이 로더가 유일한
 *    경로가 됐다. 그 BFF 시험이 지키던 불변식(상류 URL 에 `?storeId=` 가 실린다)을 여기서 지킨다.
 *
 * 🔒 이름은 `storeId` 다 — `store_id` 로 보내면 상세가 통째로 422 가 된다.
 */

vi.mock('server-only', () => ({}));
vi.mock('@/lib/auth', () => ({ getVerifiedIdentity: vi.fn() }));

const identity = vi.mocked(getVerifiedIdentity);
const originalApiUrl = process.env.STOREOS_API_URL;
const OPPORTUNITY = 'bcb91802-1645-5f1c-a274-4ec16f2a0805';
const STORE = '22222222-2222-4222-8222-222222222222';

describe('loadStoreScopedRead', () => {
  beforeEach(() => {
    process.env.STOREOS_API_URL = 'https://api.example.com/';
    identity.mockResolvedValue({ accessToken: 'verified-token' } as Awaited<
      ReturnType<typeof getVerifiedIdentity>
    >);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    if (originalApiUrl === undefined) delete process.env.STOREOS_API_URL;
    else process.env.STOREOS_API_URL = originalApiUrl;
  });

  it('매장을 상류 URL 의 storeId 질의로 싣는다', async () => {
    const upstream = vi.fn(
      async (_input: RequestInfo | URL, _init?: RequestInit) =>
        new Response(JSON.stringify({ data: {} }), {
          status: 200,
          headers: { 'content-type': 'application/json' },
        }),
    );
    vi.stubGlobal('fetch', upstream);

    await loadStoreScopedRead(`/v1/grants/opportunities/${OPPORTUNITY}`, STORE, (value) => value);

    expect(upstream).toHaveBeenCalledTimes(1);
    expect(String(upstream.mock.calls[0][0])).toBe(
      `https://api.example.com/v1/grants/opportunities/${OPPORTUNITY}?storeId=${STORE}`,
    );
    const headers = upstream.mock.calls[0][1]?.headers as Record<string, string>;
    expect(headers.authorization).toBe('Bearer verified-token');
  });

  it('세션이 없으면 상류를 부르지 않고 signed_out 으로 답한다', async () => {
    identity.mockResolvedValue(null);
    const upstream = vi.fn();
    vi.stubGlobal('fetch', upstream);

    const result = await loadStoreScopedRead('/v1/x', STORE, (value) => value);

    expect(result).toEqual({ kind: 'unavailable', reason: 'signed_out' });
    expect(upstream).not.toHaveBeenCalled();
  });
});
