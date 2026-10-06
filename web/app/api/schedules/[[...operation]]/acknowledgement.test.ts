import { afterEach, describe, expect, it, vi } from 'vitest';
import { GET, POST } from './route';
vi.mock('@/lib/manager-route', () => ({ managerProxyContext: vi.fn(async () => ({
  ok: true as const, accessToken: 'verified-token', apiUrl: 'https://api.example.com', timeoutMs: 5000,
})) }));
const confirmation = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const body = { expected_draft_version: 6, expected_content_sha256: 'a'.repeat(64), idempotency_key: 'self-ack-1' };
function post(value: unknown = body, who = 'me') {
  const parts = ['confirmations', confirmation, 'acknowledgements', who];
  return POST(new Request(`http://localhost/api/schedules/${parts.join('/')}`, {
    method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(value),
  }), { params: Promise.resolve({ operation: parts }) });
}
afterEach(() => vi.unstubAllGlobals());
describe('U08 exact self schedule acknowledgement BFF', () => {
  it('uses verified token, exact self path and bounded store query', async () => {
    const fetcher = vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) => new Response('{"items":[]}', {status: 200, headers: { 'content-type': 'application/json' }}));
    vi.stubGlobal('fetch', fetcher);
    const response = await GET(new Request('http://localhost/api/schedules/confirmations/me?storeId=AAAAAAAA-AAAA-4AAA-8AAA-AAAAAAAAAAAA&dateFrom=2026-10-05&dateTo=2026-10-11&actor_id=other'),
      { params: Promise.resolve({ operation: ['confirmations', 'me'] }) });
    expect(response.status).toBe(200);
    const [url, init] = fetcher.mock.calls[0];
    expect(String(url)).toBe('https://api.example.com/v1/schedules/confirmations/me?store_id=aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa&date_from=2026-10-05&date_to=2026-10-11');
    expect(init?.headers).toEqual({ authorization: 'Bearer verified-token' });
  });
  it('sends exactly the explicit receipt command and preserves backend conflict', async () => {
    const fetcher = vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) => new Response('{"detail":"schedule_acknowledgement_conflict"}', {status: 409}));
    vi.stubGlobal('fetch', fetcher);
    const response = await post();
    expect(response.status).toBe(409);
    const [url, init] = fetcher.mock.calls[0];
    expect(String(url)).toBe(`https://api.example.com/v1/schedules/confirmations/${confirmation}/acknowledgements/me`);
    expect(init?.method).toBe('POST');
    expect(JSON.parse(String(init?.body))).toEqual(body);
    expect((init?.headers as Record<string, string>).authorization).toBe('Bearer verified-token');
  });
  it('does not expose another actor acknowledgement route', async () => {
    const fetcher = vi.fn(); vi.stubGlobal('fetch', fetcher);
    expect((await post(body, 'someone-else')).status).toBe(404);
    expect(fetcher).not.toHaveBeenCalled();
  });
  it.each([{ actor_id: 'other' }, { store_id: 'other' }, { acknowledged_at: '2026-10-05T00:00:00Z' },
    { expected_draft_version: true }, { expected_content_sha256: 'invalid' }, { idempotency_key: ' ' }])(
    'rejects forged or malformed content before upstream: %j', async (change) => {
      const fetcher = vi.fn(); vi.stubGlobal('fetch', fetcher);
      expect((await post({ ...body, ...change })).status).toBe(400);
      expect(fetcher).not.toHaveBeenCalled();
    });
});
