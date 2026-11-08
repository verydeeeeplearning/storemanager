import { createHash } from 'node:crypto';
import { afterEach, expect, it, vi } from 'vitest';
import { GET, POST } from './route';

const mock = vi.hoisted(() => ({ identity: vi.fn(), proxy: vi.fn() }));
vi.mock('@/lib/auth', () => ({ getVerifiedIdentity: mock.identity }));
vi.mock('@/lib/upstream', () => ({ proxyUpstream: mock.proxy }));
afterEach(() => { vi.resetAllMocks(); vi.unstubAllEnvs(); });
const id = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const context = (operation: string[]) => ({ params: Promise.resolve({ operation }) });
function setup() {
  vi.stubEnv('STOREOS_API_URL', 'http://127.0.0.1:8300');
  mock.identity.mockResolvedValue({ role: 'owner', accessToken: 'verified' });
}
it('forwards an empty replacement command through the verified owner boundary', async () => {
  setup(); mock.proxy.mockResolvedValue(new Response('{}'));
  await POST(new Request(`http://localhost/api/data-return/requests/${id}/replacement`, {
    method: 'POST', headers: { origin: 'http://localhost', 'content-type': 'application/json' }, body: '{}',
  }), context(['requests', id, 'replacement']));
  expect(mock.proxy.mock.calls[0][0]).toBe(`http://127.0.0.1:8300/v1/governance/offboarding/${id}/replacement`);
});
it('cannot replace a request using injected scope fields', async () => {
  setup();
  const response = await POST(new Request(`http://localhost/api/data-return/requests/${id}/replacement`, {
    method: 'POST', headers: { origin: 'http://localhost', 'content-type': 'application/json' },
    body: JSON.stringify({ storeId: id, returnKinds: ['sales'] }),
  }), context(['requests', id, 'replacement']));
  expect(response.status).toBe(422);
  expect(mock.proxy).not.toHaveBeenCalled();
});
it('uses the actual effective endpoint for the explicit activation command', async () => {
  setup(); mock.proxy.mockResolvedValue(new Response('{}'));
  await POST(new Request(`http://localhost/api/data-return/requests/${id}/activate`, {
    method: 'POST', headers: { origin: 'http://localhost', 'content-type': 'application/json' }, body: '{}',
  }), context(['requests', id, 'activate']));
  expect(mock.proxy.mock.calls[0][0]).toBe(`http://127.0.0.1:8300/v1/governance/offboarding/${id}/effective`);
});
it('preserves exact UTF-8 file bytes and exposes their digest on download', async () => {
  setup(); const text = '{"자료":"검증한 파일"}\n'; mock.proxy.mockResolvedValue(new Response(text));
  const response = await GET(new Request(`http://localhost/api/data-return/requests/${id}/artifacts/${id}`), context(['requests', id, 'artifacts', id]));
  expect(await response.text()).toBe(text);
  expect(response.headers.get('x-content-sha256')).toBe(createHash('sha256').update(text).digest('hex'));
  expect(response.headers.get('content-disposition')).toContain(`store-return-${id}.json`);
});
