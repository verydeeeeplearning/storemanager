import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { managerProxyContext } from '@/lib/manager-route';

import { POST as activate } from './[featureId]/activate/route';
import { GET as versions } from './[featureId]/versions/route';

vi.mock('@/lib/manager-route', () => ({ managerProxyContext: vi.fn() }));

const context = vi.mocked(managerProxyContext);

describe('delegation policy version BFF routes', () => {
  beforeEach(() => {
    context.mockResolvedValue({
      ok: true, accessToken: 'verified-token', apiUrl: 'https://api.example.com', timeoutMs: 5000,
    });
  });

  afterEach(() => vi.unstubAllGlobals());

  it('forwards allowlisted feature history scope and activation CAS only', async () => {
    const upstream = vi.fn(
      async (_input: RequestInfo | URL, _init?: RequestInit) =>
        new Response(JSON.stringify({ versions: [] }), {
          status: 200, headers: { 'content-type': 'application/json' },
        }),
    );
    vi.stubGlobal('fetch', upstream);
    const storeId = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
    const history = await versions(new Request(
      `http://localhost/api/manager/policies/F03/versions?storeId=${storeId}&tenantId=attacker`,
    ), { params: Promise.resolve({ featureId: 'F03' }) });
    const body = {
      store_id: storeId, target_version: 2, expected_version: 2,
      idempotency_key: 'activate-policy-2',
    };
    const activated = await activate(new Request(
      'http://localhost/api/manager/policies/F03/activate',
      { method: 'POST', body: JSON.stringify(body) },
    ), { params: Promise.resolve({ featureId: 'F03' }) });

    expect(history.status).toBe(200);
    expect(activated.status).toBe(200);
    expect(String(upstream.mock.calls[0][0])).toBe(
      `https://api.example.com/v1/manager/policies/F03/versions?storeId=${storeId}`,
    );
    expect(String(upstream.mock.calls[1][0])).toBe(
      'https://api.example.com/v1/manager/policies/F03/activate',
    );
    expect(upstream.mock.calls[1][1]?.body).toBe(JSON.stringify(body));
  });

  it('rejects invalid feature and browser authority before upstream', async () => {
    const upstream = vi.fn();
    vi.stubGlobal('fetch', upstream);
    const response = await activate(new Request(
      'http://localhost/api/manager/policies/F03/activate',
      {
        method: 'POST',
        body: JSON.stringify({
          target_version: 2, expected_version: 2,
          idempotency_key: 'activate-policy-2', role: 'owner',
        }),
      },
    ), { params: Promise.resolve({ featureId: 'F03' }) });
    const badFeature = await versions(
      new Request('http://localhost/api/manager/policies/F99/versions'),
      { params: Promise.resolve({ featureId: 'F99' }) },
    );

    expect(response.status).toBe(400);
    expect(badFeature.status).toBe(400);
    expect(upstream).not.toHaveBeenCalled();
  });
});
