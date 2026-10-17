import { afterEach, expect, it, vi } from 'vitest';
import { GET } from './route';

vi.mock('@/lib/manager-route', () => ({ managerProxyContext: vi.fn(async () => ({
  ok: true, accessToken: 'verified-token', apiUrl: 'https://api.example.com', timeoutMs: 5000,
})) }));
afterEach(() => vi.unstubAllGlobals());
const storeId = '22222222-2222-4222-8222-222222222222';

it('매장·품목·조회 한도를 검증해 상류에 전달한다', async () => {
  const urls: string[] = [];
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    urls.push(String(url)); return new Response(JSON.stringify({ items: [], truncated: false }), {
      headers: { 'content-type': 'application/json' },
    });
  }));
  const params = new URLSearchParams({ storeId, sku: ' 원두 & 우유 ', limit: '20' });
  expect((await GET(new Request(`http://localhost/api/inventory/demands?${params}`))).status).toBe(200);
  const upstream = new URL(urls[0]);
  expect(upstream.pathname).toBe('/v1/inventory/demands');
  expect(upstream.searchParams.get('store_id')).toBe(storeId);
  expect(upstream.searchParams.get('sku')).toBe('원두 & 우유');
  expect(upstream.searchParams.get('limit')).toBe('20');
});

it.each(['limit=0', 'limit=101', 'sku=%20', 'limit=20&limit=40', 'tenantId=forged'])('잘못된 범위 %s를 상류 호출 전에 거절한다', async query => {
  const fetcher = vi.fn(); vi.stubGlobal('fetch', fetcher);
  const response = await GET(new Request(`http://localhost/api/inventory/demands?storeId=${storeId}&${query}`));
  expect(response.status).toBe(400); expect(fetcher).not.toHaveBeenCalled();
});
