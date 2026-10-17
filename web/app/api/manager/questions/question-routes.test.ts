import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
vi.mock('@/lib/manager-route', () => ({ managerProxyContext: vi.fn() }));
import { managerProxyContext } from '@/lib/manager-route';
import { GET } from './route';
import { POST } from './[noteId]/reply/route';

const STORE = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const NOTE = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
beforeEach(() => vi.mocked(managerProxyContext).mockResolvedValue({ ok: true,
  accessToken: 'verified-token', apiUrl: 'https://api.example.com', timeoutMs: 5000 }));
afterEach(() => { vi.unstubAllGlobals(); vi.mocked(managerProxyContext).mockReset(); });
describe('private questions GET', () => {
  it('uses one scoped read with the verified session and no mutation', async () => {
    const fetch = vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) => new Response('{"items":[]}', {
      headers: { 'content-type': 'application/json' },
    })); vi.stubGlobal('fetch', fetch);
    const response = await GET(new Request(`http://web.test/api/manager/questions?store_id=${STORE}`));
    expect(String(fetch.mock.calls[0][0])).toBe(`https://api.example.com/v1/manager/questions?store_id=${STORE}`);
    expect(fetch.mock.calls[0][1]?.method).toBe('GET');
    expect(fetch.mock.calls[0][1]?.body).toBeUndefined();
    expect(new Headers(fetch.mock.calls[0][1]?.headers).get('Authorization')).toBe('Bearer verified-token');
    expect(response.headers.get('cache-control')).toContain('no-store');
  });
  it('rejects absent or forged scope before requesting the API', async () => {
    const fetch = vi.fn(); vi.stubGlobal('fetch', fetch);
    expect((await GET(new Request('http://web.test/api/manager/questions'))).status).toBe(400);
    expect((await GET(new Request(`http://web.test/api/manager/questions?store_id=${STORE}&actor_id=${STORE}`))).status).toBe(400);
    expect(fetch).not.toHaveBeenCalled();
  });
  it.each([401, 403, 404, 503])('preserves status %s without private upstream errors', async (status) => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response('{"detail":"PRIVATE database error"}', {
      status, headers: { 'content-type': 'application/json' },
    })));
    const response = await GET(new Request(`http://web.test/api/manager/questions?store_id=${STORE}`));
    expect(response.status).toBe(status);
    expect(await response.text()).not.toContain('PRIVATE');
  });
});

describe('bound question reply POST', () => {
  function send(body: unknown, suffix = '') { return POST(new Request(`http://web.test/api/manager/questions/${NOTE}/reply${suffix}`,
    { method: 'POST', body: JSON.stringify(body) }), { params: Promise.resolve({ noteId: NOTE }) }); }
  it('forwards only the selected store, answer and one-use retry key with verified session', async () => {
    const fetch = vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) => new Response('{}', {
      headers: { 'content-type': 'application/json' } })); vi.stubGlobal('fetch', fetch);
    await send({ store_id: STORE, body: '기존 기준', idempotency_key: 'reply-request-one' });
    const [url, init] = fetch.mock.calls[0];
    expect(String(url)).toBe(`https://api.example.com/v1/manager/questions/${NOTE}/reply`);
    expect(JSON.parse(String(init?.body))).toEqual({ store_id: STORE, body: '기존 기준' });
    expect(new Headers(init?.headers).get('Idempotency-Key')).toBe('reply-request-one');
    expect(new Headers(init?.headers).get('Authorization')).toBe('Bearer verified-token');
  });
  it('rejects injected authority, query scope and oversized UTF8 content before contacting the API', async () => {
    const fetch = vi.fn(); vi.stubGlobal('fetch', fetch);
    const valid = { store_id: STORE, body: '기준', idempotency_key: 'reply-request-one' };
    expect((await send({ ...valid, actor_id: NOTE })).status).toBe(400);
    expect((await send(valid, '?actor_id=other')).status).toBe(400);
    expect((await send({ ...valid, body: '가'.repeat(700) })).status).toBe(400);
    expect(fetch).not.toHaveBeenCalled();
  });
});
