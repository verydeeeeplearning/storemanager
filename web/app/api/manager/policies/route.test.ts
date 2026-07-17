import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { managerProxyContext } from '@/lib/manager-route';

import { GET, POST } from './route';

vi.mock('@/lib/manager-route', () => ({ managerProxyContext: vi.fn() }));

const context = vi.mocked(managerProxyContext);
const originalApiUrl = process.env.STOREOS_API_URL;

describe('/api/manager/policies', () => {
  beforeEach(() => {
    process.env.STOREOS_API_URL = 'https://api.example.com';
    context.mockResolvedValue({
      ok: true, accessToken: 'verified-token', apiUrl: 'https://api.example.com', timeoutMs: 5000,
    });
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    if (originalApiUrl === undefined) delete process.env.STOREOS_API_URL;
    else process.env.STOREOS_API_URL = originalApiUrl;
  });

  it('forwards only allowlisted GET scope and the verified bearer', async () => {
    const upstream = vi.fn(
      async (_input: RequestInfo | URL, _init?: RequestInit) =>
        new Response(JSON.stringify({ effective: [] }), {
          status: 200, headers: { 'content-type': 'application/json' },
        }),
    );
    vi.stubGlobal('fetch', upstream);

    const response = await GET(new Request(
      'http://localhost/api/manager/policies?featureId=F10&tenantId=attacker',
    ));

    expect(response.status).toBe(200);
    const [url, init] = upstream.mock.calls[0];
    expect(String(url)).toBe('https://api.example.com/v1/manager/policies?featureId=F10');
    expect(init?.headers).toEqual({ authorization: 'Bearer verified-token' });
  });

  it('rejects browser authority before forwarding a POST', async () => {
    const upstream = vi.fn();
    vi.stubGlobal('fetch', upstream);
    const response = await POST(new Request('http://localhost/api/manager/policies', {
      method: 'POST', headers: { 'content-type': 'application/json' },
      body: JSON.stringify({
        scope_kind: 'FEATURE', feature_id: 'F01', expected_version: 0,
        goal: 'Draft only', thresholds: {}, digest_schedule: [], escalation_chain: ['owner'],
        allowed_a0_actions: [], a1_bundle_limits: {}, forbidden_actions: [],
        idempotency_key: 'policy-post-1', tenant_id: 'attacker',
      }),
    }));

    expect(response.status).toBe(400);
    expect(upstream).not.toHaveBeenCalled();
  });
});
