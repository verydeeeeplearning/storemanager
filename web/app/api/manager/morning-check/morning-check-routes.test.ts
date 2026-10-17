import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
vi.mock('@/lib/manager-route', () => ({ managerProxyContext: vi.fn() }));
import { managerProxyContext } from '@/lib/manager-route';
import { GET, POST } from './route';

const STORE = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
beforeEach(() => vi.mocked(managerProxyContext).mockResolvedValue({ ok: true,
  accessToken: 'verified-token', apiUrl: 'https://api.example.com', timeoutMs: 5000 }));
afterEach(() => { vi.unstubAllGlobals(); vi.mocked(managerProxyContext).mockReset(); });
const ok = () => new Response('{}', { headers: { 'content-type': 'application/json' } });
const post = (body: unknown, url = 'http://web.test/api/manager/morning-check') => new Request(url, {
  method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) });
const SAVE = { store_id: STORE, enabled: true, check_time: '09:30', monthly_budget_krw: 30000,
  basis_confirmed: true, expected_version: 0, expected_epoch: 0, idempotency_key: 'morning-check-0001' };

describe('morning check BFF route', () => {
  it('reads one explicit store with the verified session', async () => {
    const fetch = vi.fn(async (_url: RequestInfo | URL, _init?: RequestInit) => ok()); vi.stubGlobal('fetch', fetch);
    const response = await GET(new Request(`http://web.test/api/manager/morning-check?store_id=${STORE}`));
    expect(String(fetch.mock.calls[0][0])).toBe(`https://api.example.com/v1/manager/morning-check?store_id=${STORE}`);
    expect(new Headers(fetch.mock.calls[0][1]?.headers).get('Authorization')).toBe('Bearer verified-token');
    expect(fetch.mock.calls[0][1]?.method).toBe('GET');
    expect(response.headers.get('cache-control')).toContain('no-store');
  });

  it('rejects an absent store, a forged tenant or a second store before any upstream call', async () => {
    const fetch = vi.fn(); vi.stubGlobal('fetch', fetch);
    expect((await GET(new Request('http://web.test/api/manager/morning-check'))).status).toBe(400);
    expect((await GET(new Request(`http://web.test/api/manager/morning-check?store_id=${STORE}&tenant_id=${STORE}`))).status).toBe(400);
    expect((await GET(new Request(`http://web.test/api/manager/morning-check?store_id=${STORE}&store_id=${STORE}`))).status).toBe(400);
    expect(fetch).not.toHaveBeenCalled();
  });

  it('sends every fact the owner chose, with the key as a header and never in the body', async () => {
    const fetch = vi.fn(async (_url: RequestInfo | URL, _init?: RequestInit) => ok()); vi.stubGlobal('fetch', fetch);
    await POST(post(SAVE));
    expect(String(fetch.mock.calls[0][0])).toBe('https://api.example.com/v1/manager/morning-check');
    const init = fetch.mock.calls[0][1];
    expect(init?.method).toBe('POST');
    expect(new Headers(init?.headers).get('Idempotency-Key')).toBe('morning-check-0001');
    expect(JSON.parse(String(init?.body))).toEqual({ store_id: STORE, enabled: true, check_time: '09:30',
      monthly_budget_krw: 30000, basis_confirmed: true, expected_version: 0, expected_epoch: 0 });
  });

  it('sends a turn-off without a time, a limit or a confirmation', async () => {
    const fetch = vi.fn(async (_url: RequestInfo | URL, _init?: RequestInit) => ok()); vi.stubGlobal('fetch', fetch);
    await POST(post({ ...SAVE, enabled: false, check_time: null, monthly_budget_krw: null, basis_confirmed: false,
      expected_version: 2, expected_epoch: 1 }));
    expect(JSON.parse(String(fetch.mock.calls[0][1]?.body))).toMatchObject({ enabled: false, check_time: null,
      monthly_budget_krw: null, basis_confirmed: false });
  });

  it.each([
    { actor_id: STORE }, { tenant_id: STORE }, { enabled: 'yes' }, { basis_confirmed: 1 },
    { check_time: '9:30' }, { check_time: 930 }, { monthly_budget_krw: 0 }, { monthly_budget_krw: 1.5 },
    { monthly_budget_krw: '30000' }, { expected_version: -1 }, { idempotency_key: 'short' }, { store_id: 'x' },
  ])('refuses a forged or malformed body %j', async (change) => {
    const fetch = vi.fn(); vi.stubGlobal('fetch', fetch);
    expect((await POST(post({ ...SAVE, ...change }))).status).toBe(400);
    expect(fetch).not.toHaveBeenCalled();
  });

  it('refuses a body with a missing field and a save that carries a query', async () => {
    const fetch = vi.fn(); vi.stubGlobal('fetch', fetch);
    const { basis_confirmed: _drop, ...partial } = SAVE;
    expect((await POST(post(partial))).status).toBe(400);
    expect((await POST(post(SAVE, `http://web.test/api/manager/morning-check?store_id=${STORE}`))).status).toBe(400);
    expect(fetch).not.toHaveBeenCalled();
  });

  it('keeps the fixed refusal code and drops private upstream text', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(
      '{"detail":"morning_check_budget_required","note":"PRIVATE"}',
      { status: 422, headers: { 'content-type': 'application/json' } })));
    const response = await POST(post(SAVE));
    expect(response.status).toBe(422);
    const text = await response.text();
    expect(text).not.toContain('PRIVATE');
    expect(text).toContain('morning_check_budget_required');
  });
});
