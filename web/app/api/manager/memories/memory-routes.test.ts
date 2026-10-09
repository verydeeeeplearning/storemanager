import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('@/lib/manager-route', () => ({ managerProxyContext: vi.fn() }));

import { managerProxyContext } from '@/lib/manager-route';

import { DELETE, PATCH } from './[memoryId]/route';
import { GET, POST } from './route';

const STORE = 'aaaaaaaa-1111-1111-1111-111111111111';
const ID = '33333333-3333-3333-3333-333333333333';
const KEY = 'memory-key-0001';
const route = { params: Promise.resolve({ memoryId: ID }) };
function request(body: unknown, method = 'POST') {
  return new Request('http://web.test/api/manager/memories', { method,
    headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) });
}
function fetcher(status = 200) {
  const mock = vi.fn(async (_url: RequestInfo | URL, _init?: RequestInit) => new Response('{}', {
    status, headers: { 'content-type': 'application/json' },
  }));
  vi.stubGlobal('fetch', mock);
  return mock;
}
beforeEach(() => vi.mocked(managerProxyContext).mockResolvedValue({ ok: true, accessToken: 'verified-token', apiUrl: 'https://api.example.com', timeoutMs: 5000 }));
afterEach(() => { vi.unstubAllGlobals(); vi.mocked(managerProxyContext).mockReset(); });

describe('memory BFF routes', () => {
  it('lists exactly one validated store and creates with the trusted header', async () => {
    const fetch = fetcher();
    await GET(new Request(`http://web.test/api/manager/memories?store_id=${STORE}&tenant_id=${ID}`));
    expect(String(fetch.mock.calls[0][0])).toBe(`https://api.example.com/v1/manager/memories?store_id=${STORE}`);
    await POST(request({ store_id: STORE, category: 'store_fact', text: '휴무 정보', idempotency_key: KEY }));
    const init = fetch.mock.calls[1][1];
    expect(new Headers(init?.headers).get('Idempotency-Key')).toBe(KEY);
    expect(JSON.parse(String(init?.body))).not.toHaveProperty('idempotency_key');
    expect(new Headers(init?.headers).get('Authorization')).toBe('Bearer verified-token');
  });

  it('edits with PATCH and forgets with DELETE query and no upstream body', async () => {
    const fetch = fetcher();
    await PATCH(request({ store_id: STORE, category: 'store_fact', text: '새 내용', expected_version: 2, idempotency_key: KEY }, 'PATCH'), route);
    expect(fetch.mock.calls[0][1]?.method).toBe('PATCH');
    await DELETE(request({ store_id: STORE, expected_version: 2, idempotency_key: KEY }, 'DELETE'), route);
    const [url, init] = fetch.mock.calls[1];
    expect(String(url)).toBe(`https://api.example.com/v1/manager/memories/${ID}?store_id=${STORE}&expected_version=2`);
    expect(init?.method).toBe('DELETE');
    expect(init?.body).toBeUndefined();
    expect(new Headers(init?.headers).get('Idempotency-Key')).toBe(KEY);
  });

  it('rejects forged authority, storeless requests and unsafe path tokens before fetch', async () => {
    const fetch = fetcher();
    expect((await GET(new Request('http://web.test/api/manager/memories'))).status).toBe(400);
    expect((await POST(request({ store_id: STORE, category: 'behavior_rule', text: '규칙', idempotency_key: KEY, approved: true }))).status).toBe(400);
    expect((await DELETE(request({ store_id: STORE, expected_version: 1, idempotency_key: KEY }, 'DELETE'), { params: Promise.resolve({ memoryId: '../policies' }) })).status).toBe(400);
    expect(fetch).not.toHaveBeenCalled();
  });
});
