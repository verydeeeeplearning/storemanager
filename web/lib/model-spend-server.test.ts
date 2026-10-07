import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { getVerifiedIdentity } from '@/lib/auth';
import { loadModelSpendUsage } from '@/lib/model-spend-server';

/**
 * 이번 달 모델 비용 서버 로더 (PLAN_70 Phase 2 선행 P1).
 *
 * 구 화면은 브라우저가 BFF `/api/dashboard` 를 거쳐 읽었다. 그 BFF 는 이 칸이 유일한
 * 호출처였으므로(GS-1 에서 삭제), 새 셸 화면은 서버에서 상류를 직접 부른다.
 *
 * 🔒 **실패하면 `null` 이다.** 0 으로 떨어뜨리면 *"아직 안 썼다"* 로 읽힌다.
 */

vi.mock('server-only', () => ({}));
vi.mock('@/lib/auth', () => ({ getVerifiedIdentity: vi.fn() }));

const identity = vi.mocked(getVerifiedIdentity);
const originalApiUrl = process.env.STOREOS_API_URL;

function respond(status: number, body: unknown) {
  return vi.fn(
    async (_input: RequestInfo | URL, _init?: RequestInit) =>
      new Response(JSON.stringify(body), {
        status,
        headers: { 'content-type': 'application/json' },
      }),
  );
}

describe('loadModelSpendUsage', () => {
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

  it('대시보드 개요를 상류에서 읽어 사용액을 돌려준다', async () => {
    const upstream = respond(200, {
      status: 'ok',
      overview: { tenant_policy_quota: { model_budget_usage_krw: 1240 } },
    });
    vi.stubGlobal('fetch', upstream);

    const usage = await loadModelSpendUsage();

    expect(usage).toBe(1240);
    expect(upstream).toHaveBeenCalledTimes(1);
    expect(String(upstream.mock.calls[0][0])).toBe('https://api.example.com/v1/dashboard/overview');
    const headers = upstream.mock.calls[0][1]?.headers as Record<string, string>;
    expect(headers.authorization).toBe('Bearer verified-token');
  });

  it('집계가 없으면(null) null 이다 — 0 이 아니다', async () => {
    vi.stubGlobal(
      'fetch',
      respond(200, { status: 'ok', overview: { tenant_policy_quota: { model_budget_usage_krw: null } } }),
    );

    expect(await loadModelSpendUsage()).toBeNull();
  });

  it('상류가 거절하면(403) null 이다', async () => {
    vi.stubGlobal('fetch', respond(403, { detail: 'dashboard is restricted to operations roles' }));

    expect(await loadModelSpendUsage()).toBeNull();
  });

  it('상류에 닿지 못하면 null 이다', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => Promise.reject(new Error('network'))));

    expect(await loadModelSpendUsage()).toBeNull();
  });

  it('세션이 없으면 상류를 부르지 않는다', async () => {
    identity.mockResolvedValue(null);
    const upstream = vi.fn();
    vi.stubGlobal('fetch', upstream);

    expect(await loadModelSpendUsage()).toBeNull();
    expect(upstream).not.toHaveBeenCalled();
  });

  it('API 주소가 없으면 상류를 부르지 않는다', async () => {
    delete process.env.STOREOS_API_URL;
    const upstream = vi.fn();
    vi.stubGlobal('fetch', upstream);

    expect(await loadModelSpendUsage()).toBeNull();
    expect(upstream).not.toHaveBeenCalled();
  });
});
