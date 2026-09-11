import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { getVerifiedIdentity } from '@/lib/auth';
import { GET, POST } from './route';

vi.mock('@/lib/auth', () => ({ getVerifiedIdentity: vi.fn() }));
const identity = vi.mocked(getVerifiedIdentity);
const id = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const body = { draftId: id, storeId: null, expectedBaseVersion: 0,
  body: { operationKind: 'open', timezone: null, calendarRule: null, items: [] } };
const context = (operation: string[]) => ({ params: Promise.resolve({ operation }) });
const request = (value: unknown) => new Request('http://next.local/api/operation-standards/drafts', {
  method: 'POST', headers: { origin: 'http://next.local', 'content-type': 'application/json' }, body: JSON.stringify(value),
});

beforeEach(() => {
  vi.stubEnv('STOREOS_API_URL', 'http://backend.test');
  identity.mockResolvedValue({ actorId: 'hq', tenantId: id, role: 'hq_admin', accessToken: 'session-token' });
});
afterEach(() => { vi.unstubAllGlobals(); vi.unstubAllEnvs(); vi.clearAllMocks(); });

describe('HQ authoring BFF allowlist', () => {
  it.each(['?operationKind=open', `?operationKind=close&storeId=${id}`, '?operationKind=open&storeId=aaaaaaaa-1111-1111-1111-111111111111'])('forwards only typed head read query %s with verified auth', async (query) => {
    const fetch = vi.fn().mockResolvedValue(new Response('{}')); vi.stubGlobal('fetch', fetch);
    const response = await GET(new Request(`http://next.local/api/operation-standards/head${query}`), context(['head']));
    expect(response.status).toBe(200);
    expect(response.headers.get('cache-control')).toBe('no-store');
    expect(fetch.mock.calls[0][0]).toBe(`http://backend.test/v1/operations/standards/head${query}`);
    expect(fetch.mock.calls[0][1].headers.authorization).toBe('Bearer session-token');
  });
  it.each(['', '?operationKind=open&actorId=forged', '?operationKind=open&operationKind=close', '?operationKind=open&storeId=foreign', '?operationKind='])('rejects malformed head query %s before transport', async (query) => {
    const fetch = vi.fn(); vi.stubGlobal('fetch', fetch);
    expect((await GET(new Request(`http://next.local/api/operation-standards/head${query}`), context(['head']))).status).toBe(404);
    expect(fetch).not.toHaveBeenCalled();
  });
  it.each([403, 404])('preserves backend source denial %s without fabricating content', async (status) => {
    const fetch = vi.fn().mockResolvedValue(new Response('{"detail":"denied"}', { status })); vi.stubGlobal('fetch', fetch);
    const response = await GET(new Request(`http://next.local/api/operation-standards/sources/${id}/1`), context(['sources', id, '1']));
    expect(response.status).toBe(status);
    expect(fetch.mock.calls[0][0]).toBe(`http://backend.test/v1/operations/standards/sources/${id}/1`);
  });
  it.each(['staff', 'store_manager', 'auditor'])('denies revision reads to %s before transport', async (role) => {
    identity.mockResolvedValue({ actorId: role, tenantId: id, role, accessToken: 'session-token' });
    const fetch = vi.fn(); vi.stubGlobal('fetch', fetch);
    expect((await GET(new Request('http://next.local/api/operation-standards/head?operationKind=open'), context(['head']))).status).toBe(403);
    expect(fetch).not.toHaveBeenCalled();
  });
  it.each([undefined, 'null', 'http://hostile.local', 'http://next.local/path'])('rejects invalid write origin %s', async (origin) => {
    const fetch = vi.fn(); vi.stubGlobal('fetch', fetch);
    const headers: Record<string, string> = { 'content-type': 'application/json' };
    if (origin !== undefined) headers.origin = origin;
    const response = await POST(new Request('http://next.local/api/operation-standards/drafts', {
      method: 'POST', headers, body: JSON.stringify(body),
    }), context(['drafts']));
    expect(response.status).toBe(403);
    expect(fetch).not.toHaveBeenCalled();
  });
  it('rejects non-JSON writes and an oversized body before upstream transport', async () => {
    const fetch = vi.fn(); vi.stubGlobal('fetch', fetch);
    const wrongType = new Request('http://next.local/api/operation-standards/drafts', {
      method: 'POST', headers: { origin: 'http://next.local', 'content-type': 'text/plain' }, body: JSON.stringify(body),
    });
    expect((await POST(wrongType, context(['drafts']))).status).toBe(415);
    const tooLarge = request({ ...body, body: { ...body.body, operationKind: 'a'.repeat(600_000) } });
    expect((await POST(tooLarge, context(['drafts']))).status).toBe(413);
    expect(fetch).not.toHaveBeenCalled();
  });
  it('uses preserved Host for a standalone bind URL without trusting forwarded host', async () => {
    const fetch = vi.fn().mockResolvedValue(new Response('{}')); vi.stubGlobal('fetch', fetch);
    const bound = (origin: string) => new Request('http://0.0.0.0:8080/api/operation-standards/drafts', {
      method: 'POST', headers: { origin, host: 'next.local', 'x-forwarded-host': 'hostile.local', 'content-type': 'application/json' },
      body: JSON.stringify(body),
    });
    expect((await POST(bound('http://next.local'), context(['drafts']))).status).toBe(200);
    expect((await POST(bound('http://hostile.local'), context(['drafts']))).status).toBe(403);
    expect(fetch).toHaveBeenCalledOnce();
  });
  it('forwards the typed command and preserves a stale review response', async () => {
    const fetch = vi.fn().mockResolvedValue(new Response('{"detail":"draft_or_review_changed"}', { status: 409 }));
    vi.stubGlobal('fetch', fetch);
    const response = await POST(request(body), context(['drafts']));
    expect(response.status).toBe(409);
    expect(response.headers.get('cache-control')).toBe('no-store');
    expect(fetch).toHaveBeenCalledOnce();
    expect(fetch.mock.calls[0][0]).toBe('http://backend.test/v1/operations/standards/drafts');
    expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual(body);
    expect(fetch.mock.calls[0][1].headers.authorization).toBe('Bearer session-token');
  });
  it('rejects caller authority fields, unknown paths and staff writes before transport', async () => {
    const fetch = vi.fn(); vi.stubGlobal('fetch', fetch);
    expect((await POST(request({ ...body, tenantId: id }), context(['drafts']))).status).toBe(422);
    expect((await GET(new Request('http://next.local/api/operation-standards'), context(['drafts', id, 'secrets']))).status).toBe(404);
    identity.mockResolvedValue({ actorId: 'staff', tenantId: id, role: 'staff', accessToken: 'staff-token' });
    expect((await POST(request(body), context(['drafts']))).status).toBe(403);
    expect(fetch).not.toHaveBeenCalled();
  });
  it('returns explicit unconfigured status without fixture fallback', async () => {
    vi.stubEnv('STOREOS_API_URL', ''); vi.stubEnv('E2E_MOCK', '1');
    const fetch = vi.fn(); vi.stubGlobal('fetch', fetch);
    const response = await POST(request(body), context(['drafts']));
    expect(response.status).toBe(503);
    expect(await response.json()).toEqual({ detail: 'headquarters_authoring_not_configured' });
    expect(fetch).not.toHaveBeenCalled();
  });
});
