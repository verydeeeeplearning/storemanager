import { afterEach, expect, it, vi } from 'vitest';

import { GET } from './route';

const mock = vi.hoisted(() => ({ identity: vi.fn() }));
vi.mock('@/lib/auth', () => ({ getVerifiedIdentity: mock.identity }));

const CHECK = '4f2b0a11-8c3d-4e6f-9a0b-1c2d3e4f5a6b';
const context = (checkId: string) => ({ params: Promise.resolve({ checkId }) });
const request = () => new Request(`http://localhost/api/manual-checks/${CHECK}/photo`);
const PNG = Uint8Array.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 1, 2, 3]);

function setup() {
  vi.stubEnv('STOREOS_API_URL', 'http://127.0.0.1:8300');
  mock.identity.mockResolvedValue({ role: 'owner', accessToken: 'verified-token' });
}

afterEach(() => {
  vi.resetAllMocks();
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

it('passes the image bytes through unchanged with safe headers', async () => {
  setup();
  const fetchMock = vi.fn(
    async () => new Response(PNG, { status: 200, headers: { 'content-type': 'image/png' } }),
  );
  vi.stubGlobal('fetch', fetchMock);

  const response = await GET(request(), context(CHECK));

  expect(response.status).toBe(200);
  expect(new Uint8Array(await response.arrayBuffer())).toEqual(PNG);
  expect(response.headers.get('content-type')).toBe('image/png');
  expect(response.headers.get('cache-control')).toContain('no-store');
  expect(response.headers.get('x-content-type-options')).toBe('nosniff');
  const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
  expect(String(url)).toBe(`http://127.0.0.1:8300/v1/operations/manual-checks/${CHECK}/photo`);
  expect((init.headers as Record<string, string>).authorization).toBe('Bearer verified-token');
});

it('does not forward a path segment that is not a UUID', async () => {
  setup();
  const fetchMock = vi.fn();
  vi.stubGlobal('fetch', fetchMock);

  const response = await GET(request(), context('../../v1/governance/offboarding'));

  expect(response.status).toBe(404);
  expect(fetchMock).not.toHaveBeenCalled();
});

it('requires a verified session before calling the backend', async () => {
  vi.stubEnv('STOREOS_API_URL', 'http://127.0.0.1:8300');
  mock.identity.mockResolvedValue(null);
  const fetchMock = vi.fn();
  vi.stubGlobal('fetch', fetchMock);

  const response = await GET(request(), context(CHECK));

  expect(response.status).toBe(401);
  expect(fetchMock).not.toHaveBeenCalled();
});

it.each([
  [403, 403],
  [404, 404],
  [503, 503],
  [500, 502],
])('maps backend status %i to %i without leaking the backend body', async (upstream, expected) => {
  setup();
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => new Response('{"detail":"internal secret path /var/x"}', { status: upstream })),
  );

  const response = await GET(request(), context(CHECK));

  expect(response.status).toBe(expected);
  expect(await response.text()).not.toContain('/var/x');
});

it('refuses a successful response that is not an allowed image type', async () => {
  setup();
  vi.stubGlobal(
    'fetch',
    vi.fn(
      async () =>
        new Response('<svg xmlns="http://www.w3.org/2000/svg"/>', {
          status: 200,
          headers: { 'content-type': 'image/svg+xml' },
        }),
    ),
  );

  const response = await GET(request(), context(CHECK));

  expect(response.status).toBe(502);
  expect(await response.text()).not.toContain('<svg');
});
