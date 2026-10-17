import { afterEach, describe, expect, it, vi } from 'vitest';
import { GET, POST } from './route';

const mocks = vi.hoisted(() => ({ identity: vi.fn(), proxy: vi.fn() }));
vi.mock('@/lib/auth', () => ({ getVerifiedIdentity: mocks.identity }));
vi.mock('@/lib/upstream', () => ({ proxyUpstream: mocks.proxy }));
afterEach(() => { vi.resetAllMocks(); vi.unstubAllEnvs(); });
const id = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const context = (operation: string[]) => ({ params: Promise.resolve({ operation }) });
function setup() {
  vi.stubEnv('STOREOS_API_URL', 'http://127.0.0.1:8300');
  mocks.identity.mockResolvedValue({ role: 'owner', accessToken: 'verified-token' });
  mocks.proxy.mockResolvedValue(new Response('[]'));
}
describe('document review BFF', () => {
  it('forwards the read-only withdrawn source list', async () => {
    setup();
    const response = await GET(new Request('http://localhost/api/standard-revisions/withdrawn-sources'), context(['withdrawn-sources']));
    expect(response.status).toBe(200);
    expect(mocks.proxy.mock.calls[0][0]).toBe('http://127.0.0.1:8300/v1/operations/standard-revisions/withdrawn-sources');
    expect(response.headers.get('cache-control')).toBe('no-store');
  });
  it('forwards only the verified token and an allowed route with no-store', async () => {
    setup();
    const response = await GET(new Request('http://localhost/api/standard-revisions/reviews'), context(['reviews']));
    expect(mocks.proxy.mock.calls[0][0]).toBe('http://127.0.0.1:8300/v1/operations/standard-revisions/reviews');
    expect(mocks.proxy.mock.calls[0][1].headers.authorization).toBe('Bearer verified-token');
    expect(response.headers.get('cache-control')).toBe('no-store');
  });
  it('rejects cross-origin writes and forged tenant fields before proxying', async () => {
    setup();
    const body = { templateId: id, templateVersion: 1, itemId: 'check', trackId: id, pageIndex: 0, manifestDigest: 'a'.repeat(64) };
    for (const [origin, payload, status] of [
      ['http://other.test', body, 403], ['http://localhost', { ...body, tenantId: id }, 422],
    ] as const) {
      const request = new Request('http://localhost/api/standard-revisions/sources', {
        method: 'POST', headers: { origin, 'content-type': 'application/json' }, body: JSON.stringify(payload),
      });
      expect((await POST(request, context(['sources']))).status).toBe(status);
    }
    expect(mocks.proxy).not.toHaveBeenCalled();
  });
  it('does not grant staff access to document review contents', async () => {
    setup(); mocks.identity.mockResolvedValue({ role: 'staff', accessToken: 'staff' });
    expect((await GET(new Request('http://localhost/api/standard-revisions/reviews'), context(['reviews']))).status).toBe(403);
    expect(mocks.proxy).not.toHaveBeenCalled();
  });
});
