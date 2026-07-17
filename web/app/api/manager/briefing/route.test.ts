import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { getVerifiedIdentity } from '@/lib/auth';

import { GET } from './route';

vi.mock('@/lib/auth', () => ({ getVerifiedIdentity: vi.fn() }));

const identity = vi.mocked(getVerifiedIdentity);
const originalApiUrl = process.env.STOREOS_API_URL;

describe('GET /api/manager/briefing', () => {
  beforeEach(() => {
    process.env.STOREOS_API_URL = 'https://api.example.com';
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    if (originalApiUrl === undefined) delete process.env.STOREOS_API_URL;
    else process.env.STOREOS_API_URL = originalApiUrl;
  });

  it('returns 401 without a verified server session and never calls upstream', async () => {
    identity.mockResolvedValue(null);
    const upstream = vi.fn();
    vi.stubGlobal('fetch', upstream);

    const response = await GET(new Request('http://localhost/api/manager/briefing'));

    expect(response.status).toBe(401);
    expect(upstream).not.toHaveBeenCalled();
  });

  it('forwards the verified token without client-supplied authority headers', async () => {
    identity.mockResolvedValue({
      actorId: 'actor-1',
      tenantId: 'tenant-server-owned',
      role: 'owner',
      accessToken: 'verified-token',
    });
    const upstream = vi.fn(
      async (_input: RequestInfo | URL, _init?: RequestInit) =>
        new Response(JSON.stringify({ status: 'ok', briefing: { decision_items: [] } }), {
          status: 200,
          headers: { 'content-type': 'application/json' },
        }),
    );
    vi.stubGlobal('fetch', upstream);

    const response = await GET(
      new Request(
        'http://localhost/api/manager/briefing?storeId=aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
        { headers: { 'x-tenant-id': 'attacker', 'x-role': 'owner' } },
      ),
    );

    expect(response.status).toBe(200);
    const [, init] = upstream.mock.calls[0];
    expect(init?.headers).toEqual({ authorization: 'Bearer verified-token' });
  });
});
