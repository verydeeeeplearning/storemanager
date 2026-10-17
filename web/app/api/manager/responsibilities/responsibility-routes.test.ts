import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
vi.mock('@/lib/manager-route', () => ({ managerProxyContext: vi.fn() }));
import { managerProxyContext } from '@/lib/manager-route';
import { GET as list } from './route';
import { GET as detail } from './[responsibilityId]/route';
import { POST as stop } from './[responsibilityId]/stop/route';

const STORE = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const ID = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const context = { params: Promise.resolve({ responsibilityId: ID }) };
beforeEach(() => vi.mocked(managerProxyContext).mockResolvedValue({ ok: true,
  accessToken: 'verified-token', apiUrl: 'https://api.example.com', timeoutMs: 5000 }));
afterEach(() => { vi.unstubAllGlobals(); vi.mocked(managerProxyContext).mockReset(); });
const ok = () => new Response('{"items":[]}', { headers: { 'content-type': 'application/json' } });
const post = (body: unknown, url = 'http://web.test/api/manager/responsibilities/x/stop') => new Request(url, {
  method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) });
const STOP = { store_id: STORE, expected_version: 1, expected_stop_epoch: 0, idempotency_key: 'responsibility-stop-0001' };

describe('responsibility BFF routes', () => {
  it('reads the list and the detail with the verified session and one explicit store', async () => {
    const fetch = vi.fn(async (_url: RequestInfo | URL, _init?: RequestInit) => ok()); vi.stubGlobal('fetch', fetch);
    const response = await list(new Request(`http://web.test/api/manager/responsibilities?store_id=${STORE}`));
    await detail(new Request(`http://web.test/api/manager/responsibilities/${ID}?store_id=${STORE}`), context);
    expect(String(fetch.mock.calls[0][0])).toBe(`https://api.example.com/v1/manager/responsibilities?store_id=${STORE}`);
    expect(String(fetch.mock.calls[1][0])).toBe(`https://api.example.com/v1/manager/responsibilities/${ID}?store_id=${STORE}`);
    expect(new Headers(fetch.mock.calls[0][1]?.headers).get('Authorization')).toBe('Bearer verified-token');
    expect(fetch.mock.calls.every(([, init]) => init?.method === 'GET' && init.body === undefined)).toBe(true);
    expect(response.headers.get('cache-control')).toContain('no-store');
  });

  it('rejects an absent store, forged authority or a non-UUID id before any upstream call', async () => {
    const fetch = vi.fn(); vi.stubGlobal('fetch', fetch);
    expect((await list(new Request('http://web.test/api/manager/responsibilities'))).status).toBe(400);
    expect((await list(new Request(`http://web.test/api/manager/responsibilities?store_id=${STORE}&tenant_id=${STORE}`))).status).toBe(400);
    const bad = { params: Promise.resolve({ responsibilityId: '../cases' }) };
    expect((await detail(new Request(`http://web.test/x?store_id=${STORE}`), bad)).status).toBe(400);
    expect((await stop(post(STOP), bad)).status).toBe(400);
    expect(fetch).not.toHaveBeenCalled();
  });

  it('sends the stop body with the key as a header and never the browser key in the body', async () => {
    const fetch = vi.fn(async (_url: RequestInfo | URL, _init?: RequestInit) => ok()); vi.stubGlobal('fetch', fetch);
    await stop(post(STOP), context);
    expect(String(fetch.mock.calls[0][0])).toBe(`https://api.example.com/v1/manager/responsibilities/${ID}/stop`);
    const init = fetch.mock.calls[0][1];
    expect(init?.method).toBe('POST');
    expect(new Headers(init?.headers).get('Idempotency-Key')).toBe('responsibility-stop-0001');
    expect(JSON.parse(String(init?.body))).toEqual({ store_id: STORE, expected_version: 1, expected_stop_epoch: 0 });
  });

  it.each([{ actor_id: ID }, { expected_version: 0 }, { idempotency_key: 'short' }])(
    'refuses a forged or malformed stop body %j', async (change) => {
      const fetch = vi.fn(); vi.stubGlobal('fetch', fetch);
      expect((await stop(post({ ...STOP, ...change }), context)).status).toBe(400);
      expect(fetch).not.toHaveBeenCalled();
    });

  it('keeps the fixed conflict code and drops private upstream text', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response('{"detail":"responsibility_conflict","note":"PRIVATE"}', {
      status: 409, headers: { 'content-type': 'application/json' } })));
    const response = await stop(post(STOP), context);
    expect(response.status).toBe(409);
    expect(await response.text()).not.toContain('PRIVATE');
  });
});
