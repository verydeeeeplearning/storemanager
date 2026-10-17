import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
vi.mock('@/lib/manager-route', () => ({ managerProxyContext: vi.fn() }));
import { managerProxyContext } from '@/lib/manager-route';
import { GET, POST } from './route';

const CASE = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const STORE = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const body = { store_id: STORE, accepted_snapshot_id: 'cccccccc-cccc-4ccc-8ccc-cccccccccccc',
  contract_hash: 'a'.repeat(64), expected_case_version: 3, confirmed: true, idempotency_key: 'confirm-key-001' };
const context = { params: Promise.resolve({ caseId: CASE }) };
function request(payload: unknown = body) {
  return new Request(`http://web.test/api/manager/cases/${CASE}/completion-attestation`, {
    method: 'POST', headers: { 'content-type': 'application/json', authorization: 'Bearer untrusted' },
    body: JSON.stringify(payload),
  });
}
function fetcher() {
  const fetch = vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) => new Response('{}', {
    headers: { 'content-type': 'application/json' },
  })); vi.stubGlobal('fetch', fetch); return fetch;
}
beforeEach(() => vi.mocked(managerProxyContext).mockResolvedValue({ ok: true, accessToken: 'verified-token',
  apiUrl: 'https://api.example.com', timeoutMs: 5000 }));
afterEach(() => { vi.unstubAllGlobals(); vi.mocked(managerProxyContext).mockReset(); });

describe('completion confirmation BFF', () => {
  it('reads one scoped private review and sends the exact human body with trusted identity and key', async () => {
    const fetch = fetcher();
    const response = await GET(new Request(`http://web.test/api?store_id=${STORE}`), context);
    expect(response.headers.get('cache-control')).toContain('no-store');
    expect(String(fetch.mock.calls[0][0])).toBe(`https://api.example.com/v1/manager/cases/${CASE}/completion-attestation?store_id=${STORE}`);
    await POST(request(), context);
    const init = fetch.mock.calls[1][1];
    const headers = new Headers(init?.headers);
    expect(headers.get('Authorization')).toBe('Bearer verified-token');
    expect(headers.get('Idempotency-Key')).toBe('confirm-key-001');
    expect(JSON.parse(String(init?.body))).toEqual({ store_id: STORE, accepted_snapshot_id: body.accepted_snapshot_id,
      contract_hash: body.contract_hash, expected_case_version: 3, confirmed: true });
  });

  it('rejects missing scope, forged time/evidence/actor and unsafe paths before requesting the API', async () => {
    const fetch = fetcher();
    expect((await GET(new Request('http://web.test/api'), context)).status).toBe(400);
    expect((await GET(new Request(`http://web.test/api?store_id=${STORE}&actor_id=${CASE}`), context)).status).toBe(400);
    for (const extra of [{ actor_id: CASE }, { recorded_at: '2026-10-09T00:00:00Z' }, { evidence_ref: 'model' }]) {
      expect((await POST(request({ ...body, ...extra }), context)).status).toBe(400);
    }
    expect((await POST(request(), { params: Promise.resolve({ caseId: '../cases' }) })).status).toBe(400);
    expect(fetch).not.toHaveBeenCalled();
  });
});
