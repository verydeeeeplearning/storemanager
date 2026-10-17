import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { POST } from './route';

vi.mock('@/lib/auth', () => ({
  getVerifiedIdentity: vi.fn(async () => ({ accessToken: 'verified-token' })),
}));
vi.mock('@/lib/e2e-branch', () => ({ e2eBranch: vi.fn(async () => undefined) }));
vi.mock('@/lib/e2e-mock', () => ({ shouldServeFixture: vi.fn(() => false) }));

/**
 * 매장 등록 BFF 는 본문을 **그대로** 업스트림에 넘긴다 (P71-F052).
 *
 * 🔒 업종(`bizType`)을 이 라우트가 걸러 내거나 바꾸면, 화면이 보낸 값이 서버에 닿지 않는다.
 *    경로는 허용목록이 고정하고 본문은 건드리지 않는다는 두 사실을 함께 고정한다.
 */
describe('매장 등록 BFF — 본문 통과', () => {
  beforeEach(() => {
    vi.stubEnv('STOREOS_API_URL', 'https://api.example.com');
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.unstubAllEnvs();
  });

  it('bizType 을 포함한 본문을 변형 없이 백엔드로 보낸다', async () => {
    const upstream = vi.fn(
      async (_input: RequestInfo | URL, _init?: RequestInit) =>
        new Response(JSON.stringify({ store: { id: 's1' }, similar: [] }), {
          status: 200,
          headers: { 'content-type': 'application/json' },
        }),
    );
    vi.stubGlobal('fetch', upstream);
    const body = JSON.stringify({ name: '성수점', address: '서울 성동구 성수동 1', bizType: 'cafe' });

    const response = await POST(
      new Request('http://localhost/api/onboarding/stores', { method: 'POST', body }),
      { params: Promise.resolve({ operation: undefined }) },
    );

    expect(response.status).toBe(200);
    expect(String(upstream.mock.calls[0][0])).toBe('https://api.example.com/v1/onboarding/stores');
    expect(upstream.mock.calls[0][1]?.body).toBe(body);
  });
});
