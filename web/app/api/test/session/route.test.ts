import { afterEach, describe, expect, it, vi } from 'vitest';
import { verifyE2ESession } from '@/lib/e2e-session';
import { POST } from './route';

const actor = '00000000-0000-4000-8000-0000000000d2';
const token = 'e2e-mock-staff-b-token';
const secret = 'hq04-local-test-secret';

function request(overrides: Record<string, string> = {}) {
  return new Request('http://localhost/api/test/session', {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ email: actor, role: 'staff', accessToken: token, secret, ...overrides }),
  });
}

function configure() {
  vi.stubEnv('NODE_ENV', 'test');
  vi.stubEnv('E2E_MOCK', '1');
  vi.stubEnv('E2E_TEST_SECRET', secret);
}

afterEach(() => vi.unstubAllEnvs());

describe('fixed local store B staff session token', () => {
  it('issues the signed cookie for the explicit B staff identity and token', async () => {
    configure();
    const response = await POST(request());
    expect(response.status).toBe(200);
    const value = response.cookies.get('storeos_e2e_session')?.value;
    expect(value).toBeDefined();
    expect(verifyE2ESession(value!, secret)).toEqual({
      actorId: actor, role: 'staff', accessToken: token,
      tenantId: '11111111-1111-1111-1111-111111111111',
    });
    expect(verifyE2ESession(value!, 'wrong-secret')).toBeNull();
  });

  it('does not issue it in production even with the correct local secret', async () => {
    configure();
    vi.stubEnv('NODE_ENV', 'production');
    const response = await POST(request());
    expect(response.status).toBe(404);
    expect(response.cookies.get('storeos_e2e_session')).toBeUndefined();
  });

  it('does not issue it when mock mode is off', async () => {
    configure();
    vi.stubEnv('E2E_MOCK', '0');
    expect((await POST(request())).status).toBe(404);
  });

  it('requires the exact secret and token allowlist', async () => {
    configure();
    expect((await POST(request({ secret: 'wrong' }))).status).toBe(401);
    const response = await POST(request({ accessToken: `${token}x` }));
    expect(response.status).toBe(422);
    expect(await response.json()).toEqual({ detail: 'unknown_access_token' });
  });
});
