import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { getVerifiedIdentity } from '@/lib/auth';
import { GET, POST } from './route';

vi.mock('@/lib/auth', () => ({ getVerifiedIdentity: vi.fn() }));
const identity = vi.mocked(getVerifiedIdentity);
const id = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const store = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const command = { storeId: store, expectedContentSha256: 'a'.repeat(64) };
const context = (operation: string[] = []) => ({ params: Promise.resolve({ operation }) });
const request = (body: unknown = command, headers: HeadersInit = { origin: 'http://next.local', 'content-type': 'application/json' }) => new Request('http://next.local/api/operation-distributions', { method: 'POST', headers, body: JSON.stringify(body) });

beforeEach(() => {
  vi.stubEnv('STOREOS_API_URL', 'http://backend.test');
  identity.mockResolvedValue({ actorId: 'hq', tenantId: id, role: 'hq_admin', accessToken: 'verified-token' });
});
afterEach(() => { vi.unstubAllGlobals(); vi.unstubAllEnvs(); vi.clearAllMocks(); });

describe('HQ-02 BFF request boundary', () => {
  it.each([undefined, 'null', 'https://hostile.local', 'http://next.local/path'])('rejects mutation origin %s', async (origin) => {
    const fetch = vi.fn(); vi.stubGlobal('fetch', fetch);
    const headers: Record<string, string> = { 'content-type': 'application/json' };
    if (origin !== undefined) headers.origin = origin;
    expect((await POST(request(command, headers), context([id, 'acknowledgements']))).status).toBe(403);
    expect(fetch).not.toHaveBeenCalled();
  });
  it('rejects non-JSON, oversized and forged authority before transport', async () => {
    const fetch = vi.fn(); vi.stubGlobal('fetch', fetch);
    expect((await POST(request(command, { origin: 'http://next.local', 'content-type': 'text/plain' }), context([id, 'acknowledgements']))).status).toBe(415);
    expect((await POST(request({ text: 'x'.repeat(600_000) }), context([id, 'acknowledgements']))).status).toBe(413);
    for (const body of [{ ...command, actorId: 'other' }, { ...command, tenantId: id }, { ...command, actorRole: 'owner' }, { ...command, expectedContentSha256: 'bad' }]) {
      expect((await POST(request(body), context([id, 'acknowledgements']))).status).toBe(422);
    }
    expect(fetch).not.toHaveBeenCalled();
  });
  it('forwards exact acknowledgement and preserves content conflict', async () => {
    const fetch = vi.fn().mockResolvedValue(new Response('{"detail":"distribution_content_changed"}', { status: 409 }));
    vi.stubGlobal('fetch', fetch);
    const response = await POST(request(), context([id, 'acknowledgements']));
    expect(response.status).toBe(409);
    expect(response.headers.get('cache-control')).toBe('no-store');
    expect(fetch.mock.calls[0][0]).toBe(`http://backend.test/v1/operations/distributions/${id}/acknowledgements`);
    expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual(command);
    expect(fetch.mock.calls[0][1].headers.authorization).toBe('Bearer verified-token');
  });
  it('normalizes canonical PostgreSQL UUID casing consistently in path, query and command', async () => {
    const fetch = vi.fn().mockImplementation(async () => new Response('{}')); vi.stubGlobal('fetch', fetch);
    const existing = 'AAAAAAAA-1111-1111-1111-111111111111';
    expect((await GET(new Request(`http://next.local/api/operation-distributions/${id}?storeId=${existing}`), context([id.toUpperCase()]))).status).toBe(200);
    expect(fetch.mock.calls[0][0]).toBe(`http://backend.test/v1/operations/distributions/${id}?storeId=${existing.toLowerCase()}`);
    expect((await POST(request({ ...command, storeId: existing }), context([id.toUpperCase(), 'acknowledgements']))).status).toBe(200);
    expect(JSON.parse(fetch.mock.calls[1][1].body).storeId).toBe(existing.toLowerCase());
  });
  it('uses preserved Host for standalone URLs, never a forged forwarded host', async () => {
    const fetch = vi.fn().mockImplementation(async () => new Response('{}')); vi.stubGlobal('fetch', fetch);
    const bound = (origin: string) => new Request('http://0.0.0.0:8080/api/operation-distributions', {
      method: 'POST', headers: { origin, host: 'next.local', 'x-forwarded-host': 'hostile.local', 'content-type': 'application/json' }, body: JSON.stringify(command),
    });
    expect((await POST(bound('http://next.local'), context([id, 'acknowledgements']))).status).toBe(200);
    expect((await POST(bound('http://hostile.local'), context([id, 'acknowledgements']))).status).toBe(403);
    expect(fetch).toHaveBeenCalledOnce();
  });
  it('permits bounded cursor pagination on acknowledgement history and denies malformed limits', async () => {
    const fetch = vi.fn().mockImplementation(async () => new Response('{"items":[]}')); vi.stubGlobal('fetch', fetch);
    const suffix = `?storeId=${store}&cursor=opaque%2Bcursor%2F%3D&limit=20`;
    expect((await GET(new Request(`http://next.local/api/operation-distributions/${id}/acknowledgements${suffix}`), context([id, 'acknowledgements']))).status).toBe(200);
    expect(fetch.mock.calls[0][0]).toBe(`http://backend.test/v1/operations/distributions/${id}/acknowledgements${suffix}`);
    for (const query of ['?limit=0', '?limit=101', '?limit=1.5', '?cursor=', `?cursor=${'x'.repeat(2049)}`]) {
      expect((await GET(new Request(`http://next.local/api/operation-distributions${query}`), context())).status).toBe(422);
    }
    expect(fetch).toHaveBeenCalledOnce();
  });
  it('restricts aggregate reads, requires explicit store for scoped reads, and leaves backend membership authoritative', async () => {
    const fetch = vi.fn().mockImplementation(async () => new Response('{"items":[]}'));
    vi.stubGlobal('fetch', fetch);
    identity.mockResolvedValue({ actorId: 'staff', tenantId: id, role: 'staff', accessToken: 'staff-token' });
    expect((await GET(new Request('http://next.local/api/operation-distributions'), context())).status).toBe(403);
    expect((await GET(new Request('http://next.local/api/operation-distributions/inbox'), context(['inbox']))).status).toBe(422);
    expect((await GET(new Request(`http://next.local/api/operation-distributions/inbox?storeId=${store}`), context(['inbox']))).status).toBe(200);
    expect(fetch.mock.calls[0][0]).toBe(`http://backend.test/v1/operations/distribution-inbox?storeId=${store}`);
    expect((await GET(new Request(`http://next.local/api/operation-distributions/${id}?storeId=${store}`), context([id]))).status).toBe(200);
    expect(fetch.mock.calls[1][0]).toBe(`http://backend.test/v1/operations/distributions/${id}?storeId=${store}`);
  });
  it('permits auditor reads but denies acknowledgements and unknown roles', async () => {
    const fetch = vi.fn().mockImplementation(async () => new Response('{"items":[]}'));
    vi.stubGlobal('fetch', fetch);
    identity.mockResolvedValue({ actorId: 'audit', tenantId: id, role: 'auditor', accessToken: 'audit-token' });
    expect((await GET(new Request('http://next.local/api/operation-distributions'), context())).status).toBe(200);
    expect((await POST(request(), context([id, 'acknowledgements']))).status).toBe(403);
    identity.mockResolvedValue({ actorId: 'unknown', tenantId: id, role: 'platform', accessToken: 'token' });
    expect((await GET(new Request(`http://next.local/api/operation-distributions/inbox?storeId=${store}`), context(['inbox']))).status).toBe(403);
    expect(fetch).toHaveBeenCalledOnce();
  });
  it('rejects unknown, duplicated and malformed selectors; does not widen missing configuration into fixtures', async () => {
    const fetch = vi.fn(); vi.stubGlobal('fetch', fetch);
    for (const query of [`?storeId=${store}&storeId=${id}`, '?actorId=other', '?storeId=bad']) {
      expect((await GET(new Request(`http://next.local/api/operation-distributions/inbox${query}`), context(['inbox']))).status).toBe(422);
    }
    expect((await GET(new Request('http://next.local/api/operation-distributions/secrets'), context(['secrets']))).status).toBe(404);
    vi.stubEnv('STOREOS_API_URL', ''); vi.stubEnv('E2E_MOCK', '1');
    expect((await GET(new Request('http://next.local/api/operation-distributions'), context())).status).toBe(503);
    expect(fetch).not.toHaveBeenCalled();
  });
});
