import { afterEach, beforeEach, expect, it, vi } from 'vitest';
vi.mock('@/lib/manager-route', () => ({ managerProxyContext: vi.fn() }));
import { managerProxyContext } from '@/lib/manager-route';
import { GET } from './route';

const STORE = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
beforeEach(() => vi.mocked(managerProxyContext).mockResolvedValue({ ok: true, accessToken: 'verified', apiUrl: 'https://api.example.com', timeoutMs: 5000 }));
afterEach(() => { vi.unstubAllGlobals(); vi.mocked(managerProxyContext).mockReset(); });

it('proxies only authenticated explicit store reads and preserves no-store', async () => {
  const fetch = vi.fn(async (_url: RequestInfo | URL, _init?: RequestInit) => new Response('{}', { headers: { 'content-type': 'application/json' } }));
  vi.stubGlobal('fetch', fetch);
  const response = await GET(new Request(`http://web.test/api/manager/activity?store_id=${STORE}`));
  expect(String(fetch.mock.calls[0][0])).toBe(`https://api.example.com/v1/manager/activity?store_id=${STORE}&limit=50`);
  expect(new Headers(fetch.mock.calls[0][1]?.headers).get('Authorization')).toBe('Bearer verified');
  expect(response.headers.get('cache-control')).toBe('no-store');
});

it('rejects unscoped and injected authority before any upstream read', async () => {
  const fetch = vi.fn(); vi.stubGlobal('fetch', fetch);
  for (const query of ['', `store_id=${STORE}&tenant_id=${STORE}`]) {
    expect((await GET(new Request(`http://web.test/api/manager/activity?${query}`))).status).toBe(400);
  }
  expect(fetch).not.toHaveBeenCalled();
});
