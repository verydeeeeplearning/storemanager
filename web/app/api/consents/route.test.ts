import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { E2E_CONSENT_TERMS, termCommand } from '@/lib/consent-contract';

vi.mock('@/lib/auth', () => ({ getVerifiedIdentity: async () => ({ actorId: 'verified-subject', accessToken: 'test-token' }) }));
vi.mock('@/lib/consent-server', () => ({ E2E_CONSENT_COOKIE: 'test-consent' }));
vi.mock('@/lib/e2e-branch', () => ({ e2eBranch: async () => null }));
vi.mock('@/lib/e2e-mock', () => ({ shouldServeFixture: () => false }));
import { DELETE, GET, POST } from './route';

beforeEach(() => vi.stubEnv('STOREOS_API_URL', 'https://backend.test'));
afterEach(() => { vi.unstubAllGlobals(); vi.unstubAllEnvs(); });
const id = '99999999-9999-4999-8999-999999999999';

describe('product BFF consent transport', () => {
  it('forwards the form digest/CAS/key and derives the subject from verified identity', async () => {
    const fetcher = vi.fn(async () => new Response('{"item":{}}', { status: 201 }));
    vi.stubGlobal('fetch', fetcher);
    const body = termCommand(E2E_CONSENT_TERMS[0], [], 'granted', 'same-command');
    const response = await POST(new Request('https://product.test/api/consents', { method: 'POST', body: JSON.stringify({ ...body, subjectId: 'injected-subject' }) }));
    expect(response.status).toBe(201);
    const [url, init] = fetcher.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe('https://backend.test/v1/control/consents');
    expect(JSON.parse(String(init.body))).toEqual({ ...body, subjectId: 'verified-subject' });
  });
  it('forwards revoke command identity and rejects incomplete consent writes', async () => {
    const fetcher = vi.fn(async () => new Response('{"item":{}}'));
    vi.stubGlobal('fetch', fetcher);
    expect((await POST(new Request('https://product.test/api/consents', { method: 'POST', body: JSON.stringify({ purpose: 'service_terms', channel: 'web', version: 'unapproved', status: 'granted' }) }))).status).toBe(422);
    expect(fetcher).not.toHaveBeenCalled();
    await DELETE(new Request('https://product.test/api/consents', { method: 'DELETE', body: JSON.stringify({ consentId: id, expectedEventId: id, idempotencyKey: 'revoke-command' }) }));
    const [url, init] = fetcher.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe(`https://backend.test/v1/control/consents/${id}/revoke`);
    expect(JSON.parse(String(init.body))).toEqual({ expectedEventId: id, idempotencyKey: 'revoke-command' });
  });
  it('reads the exact catalog/history and forces the self view to the verified subject', async () => {
    const fetcher = vi.fn(async () => new Response('{"items":[]}'));
    vi.stubGlobal('fetch', fetcher);
    await GET(new Request('https://product.test/api/consents?view=terms'));
    await GET(new Request('https://product.test/api/consents?view=history'));
    await GET(new Request('https://product.test/api/consents?view=mine&subjectId=someone-else'));
    const urls = fetcher.mock.calls.map((call) => (call as unknown as [string])[0]);
    expect(urls).toEqual([
      'https://backend.test/v1/control/consents/terms',
      'https://backend.test/v1/control/consents/history',
      'https://backend.test/v1/control/consents?subjectId=verified-subject',
    ]);
  });
});
