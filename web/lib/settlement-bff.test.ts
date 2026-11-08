import { afterEach, expect, it, vi } from 'vitest';
import { forwardSettlement } from './settlement-bff';

const mocks = vi.hoisted(() => ({ identity: vi.fn(), proxy: vi.fn() }));
vi.mock('./auth', () => ({ getVerifiedIdentity: mocks.identity }));
vi.mock('./upstream', () => ({ proxyUpstream: mocks.proxy }));
afterEach(() => { vi.resetAllMocks(); vi.unstubAllEnvs(); });
const store = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';

it('forwards a scoped correction and refuses forged authority and cross-origin requests', async () => {
  setup();
  const body = { store_id: store, entry_id: store, reason: '원본 증빙 대조', replacement: null };
  const request = (value: unknown, origin = 'http://localhost') => new Request('http://localhost/api', {
    method: 'POST', headers: { origin, 'content-type': 'application/json' }, body: JSON.stringify(value),
  });
  const input = { method: 'POST', path: '/v1/finance/settlement-corrections' } as const;
  expect((await forwardSettlement(request(body), input)).status).toBe(200);
  expect(JSON.parse(mocks.proxy.mock.calls[0][1].body)).toEqual(body);
  expect((await forwardSettlement(request({ ...body, created_by: 'forged' }), input)).status).toBe(422);
  expect((await forwardSettlement(request(body, 'https://other.test'), input)).status).toBe(403);
  expect(mocks.proxy).toHaveBeenCalledTimes(1);
});
function setup() {
  vi.stubEnv('STOREOS_API_URL', 'http://127.0.0.1:8300');
  mocks.identity.mockResolvedValue({ accessToken: 'verified' });
  mocks.proxy.mockResolvedValue(new Response('{}'));
}
it('rejects impossible dates, duplicate parameters and caller scope fields before forwarding', async () => {
  setup();
  for (const query of [`store_id=${store}&date_from=2026-99-99&date_to=2026-10-01`,
    `store_id=${store}&store_id=${store}&date_from=2026-10-01&date_to=2026-10-02`,
    `store_id=${store}&tenant_id=${store}&date_from=2026-10-01&date_to=2026-10-02`]) {
    expect((await forwardSettlement(new Request(`http://localhost/api?${query}`),
      { method: 'GET', path: '/v1/finance/settlement-reconciliation', query: ['store_id', 'date_from', 'date_to'] })).status).toBe(422);
  }
  expect(mocks.proxy).not.toHaveBeenCalled();
});
it('preserves the verified token and backend refusal', async () => {
  setup(); mocks.proxy.mockResolvedValue(new Response('{}', { status: 403 }));
  const response = await forwardSettlement(new Request(`http://localhost/api?store_id=${store}`),
    { method: 'GET', path: '/v1/finance/settlement-settings', query: ['store_id'] });
  expect(response.status).toBe(403);
  expect(mocks.proxy.mock.calls[0][1].headers.authorization).toBe('Bearer verified');
  expect(response.headers.get('cache-control')).toBe('no-store');
});
it('rejects cross-origin cutoff writes', async () => {
  setup();
  const response = await forwardSettlement(new Request('http://localhost/api', { method: 'PATCH',
    headers: { origin: 'https://other.test', 'content-type': 'application/json' }, body: '{}' }),
    { method: 'PATCH', path: '/v1/finance/settlement-settings' });
  expect(response.status).toBe(403); expect(mocks.proxy).not.toHaveBeenCalled();
});
