import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { managerProxyContext } from '@/lib/manager-route';

import { GET as connections } from './connections/route';

vi.mock('@/lib/manager-route', () => ({ managerProxyContext: vi.fn() }));

const context = vi.mocked(managerProxyContext);

describe('manager connection BFF route', () => {
  beforeEach(() => {
    context.mockResolvedValue({
      ok: true, accessToken: 'verified-token', apiUrl: 'https://api.example.com', timeoutMs: 5000,
    });
  });

  afterEach(() => vi.unstubAllGlobals());

  it('forwards only bounded identifiers and server-owned authority', async () => {
    const upstream = vi.fn(
      async (_input: RequestInfo | URL, _init?: RequestInit) =>
        new Response(JSON.stringify({ items: [] }), {
          status: 200, headers: { 'content-type': 'application/json' },
        }),
    );
    vi.stubGlobal('fetch', upstream);
    const storeId = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
    const listed = await connections(new Request(
      `http://localhost/api/manager/connections?storeId=${storeId}&tenantId=attacker`,
    ));

    expect(listed.status).toBe(200);
    expect(String(upstream.mock.calls[0][0])).toBe(
      `https://api.example.com/v1/manager/connections?storeId=${storeId}`,
    );
    expect(upstream.mock.calls[0][1]?.headers).toEqual({ authorization: 'Bearer verified-token' });
  });

  it('rejects malformed store scope before upstream', async () => {
    const upstream = vi.fn();
    vi.stubGlobal('fetch', upstream);
    const badStore = await connections(new Request(
      'http://localhost/api/manager/connections?storeId=../../tenant-b',
    ));

    expect(badStore.status).toBe(400);
    expect(upstream).not.toHaveBeenCalled();
  });
});
