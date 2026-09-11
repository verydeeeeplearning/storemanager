import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { E2E_CONSENT_TERMS } from './consent-contract';

vi.mock('server-only', () => ({}));
vi.mock('next/headers', () => ({ cookies: async () => ({ get: () => undefined }) }));
vi.mock('@/lib/auth', () => ({ getVerifiedIdentity: async () => ({ actorId: 'me', accessToken: 'test-token' }) }));
vi.mock('@/lib/e2e-branch', () => ({ e2eBranch: async () => null }));
vi.mock('@/lib/e2e-mock', () => ({ shouldServeFixture: () => false }));
import { requiresConsent } from './consent-server';

beforeEach(() => vi.stubEnv('STOREOS_API_URL', 'https://backend.test'));
afterEach(() => { vi.unstubAllGlobals(); vi.unstubAllEnvs(); });

describe('real server consent gate', () => {
  it.each([401, 403, 500, 503])('keeps the gate closed on HTTP %i', async (status) => {
    vi.stubGlobal('fetch', async () => new Response('{}', { status }));
    expect(await requiresConsent()).toBe(true);
  });
  it('keeps the gate closed on timeout and malformed response', async () => {
    vi.stubGlobal('fetch', async () => { throw new Error('timeout'); });
    expect(await requiresConsent()).toBe(true);
    vi.stubGlobal('fetch', async () => new Response('{"items":42}'));
    expect(await requiresConsent()).toBe(true);
  });
  it('opens only with matching approved terms and event-backed current grants', async () => {
    const terms = E2E_CONSENT_TERMS.filter((term) => term.channel === 'web');
    let revoked = false;
    vi.stubGlobal('fetch', async (url: string) => new Response(JSON.stringify({ items: url.endsWith('/terms') ? terms : terms.map((term) => ({
      ...term, event_id: '99999999-9999-4999-8999-999999999999', status: revoked ? 'revoked' : 'granted',
    })) })));
    expect(await requiresConsent()).toBe(false);
    revoked = true;
    expect(await requiresConsent()).toBe(true);
  });
});
