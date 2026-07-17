import { afterEach, describe, expect, it, vi } from 'vitest';

import { GET } from './route';

vi.mock('@/lib/manager-route', () => ({
  managerProxyContext: vi.fn(async () => ({
    ok: true as const, accessToken: 'verified-token', apiUrl: 'https://api.example.com', timeoutMs: 5000,
  })),
}));

describe('GET /api/schedules', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('constructs the exact bounded upstream query and drops client authority', async () => {
    const upstream = vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) => new Response(JSON.stringify({ data: { cycles: [] } }), {
      status: 200, headers: { 'content-type': 'application/json' },
    }));
    vi.stubGlobal('fetch', upstream);
    const response = await GET(new Request(
      'http://localhost/api/schedules?storeId=AAAAAAAA-AAAA-4AAA-8AAA-AAAAAAAAAAAA&dateFrom=2026-07-13&dateTo=2026-07-19&tenantId=attacker&role=owner',
    ), { params: Promise.resolve({}) });

    expect(response.status).toBe(200);
    const [url, init] = upstream.mock.calls[0];
    expect(String(url)).toBe('https://api.example.com/v1/schedules?store_id=aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa&date_from=2026-07-13&date_to=2026-07-19');
    expect(init?.headers).toEqual({ authorization: 'Bearer verified-token' });
  });

  it('rejects an over-broad range before upstream', async () => {
    const upstream = vi.fn(); vi.stubGlobal('fetch', upstream);
    const response = await GET(new Request(
      'http://localhost/api/schedules?storeId=aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa&dateFrom=2026-01-01&dateTo=2026-07-19',
    ), { params: Promise.resolve({}) });
    expect(response.status).toBe(400);
    expect(upstream).not.toHaveBeenCalled();
  });
});
