import { NextRequest } from 'next/server';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { INVITE_COOKIE } from '@/lib/invite-flow';
import { GET, POST } from './route';

const sdk = vi.hoisted(() => ({
  configured: vi.fn(), exchange: vi.fn(), refresh: vi.fn(), identity: vi.fn(), create: vi.fn(),
}));
vi.mock('@/lib/supabase/server', () => ({
  isServerSupabaseConfigured: sdk.configured,
  createClient: sdk.create,
}));
vi.mock('@/lib/auth', () => ({ getVerifiedIdentity: sdk.identity }));

const origin = 'https://u07.synthetic.invalid';
const id = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const target = `/work/vacancies/${id}`;
const invite = 'u07_synthetic_invite_token_123456789';
const fetcher = vi.fn();
function request(entries: [string, string][] = [], inviteCookie?: string) {
  const url = new URL('/auth/callback', origin);
  for (const [key, value] of entries) url.searchParams.append(key, value);
  return new NextRequest(url, inviteCookie ? { headers: { cookie: `${INVITE_COOKIE}=${inviteCookie}` } } : undefined);
}
function location(response: Response) {
  return new URL(response.headers.get('location')!);
}
function expectLogin(response: Response, reason: string, next: undefined | string) {
  const url = location(response);
  expect(url.origin).toBe(origin);
  expect(url.pathname).toBe('/login');
  expect(url.searchParams.get('reason')).toBe(reason);
  expect(url.searchParams.getAll('next')).toEqual(next === undefined ? [] : [next]);
}

beforeEach(() => {
  vi.resetAllMocks();
  sdk.configured.mockReturnValue(true);
  sdk.exchange.mockResolvedValue({ data: { session: { access_token: 'synthetic-exchanged-token' } }, error: null });
  sdk.refresh.mockResolvedValue({ error: null });
  sdk.identity.mockResolvedValue({ actorId: id, tenantId: id, role: 'staff', accessToken: 'synthetic-verified-token' });
  sdk.create.mockResolvedValue({ auth: { exchangeCodeForSession: sdk.exchange, refreshSession: sdk.refresh } });
  fetcher.mockResolvedValue(new Response(JSON.stringify({ tenantId: id, requiresTokenRefresh: false }), { status: 200 }));
  vi.stubGlobal('fetch', fetcher);
  vi.stubEnv('STOREOS_API_URL', 'https://u07-upstream.synthetic.invalid');
});
afterEach(() => { vi.unstubAllGlobals(); vi.unstubAllEnvs(); });

describe('U07 actual OAuth callback return boundary', () => {
  it('returns a verified existing staff member to the canonical request without provisioning or refreshing', async () => {
    const response = await GET(request([['code', 'synthetic-code'], ['next', `/work/vacancies/${id.toUpperCase()}`]]));
    expect(location(response).href).toBe(`${origin}${target}`);
    expect(sdk.exchange).toHaveBeenCalledExactlyOnceWith('synthetic-code');
    expect(sdk.identity).toHaveBeenCalledOnce();
    expect(fetcher).not.toHaveBeenCalled();
    expect(sdk.refresh).not.toHaveBeenCalled();
  });

  it.each(['owner', 'store_manager', 'hq_admin'])('leaves the request page to deny verified %s and does not create a workspace', async (role) => {
    sdk.identity.mockResolvedValue({ actorId: id, tenantId: id, role, accessToken: 'synthetic-verified-token' });
    const response = await GET(request([['code', 'synthetic-code'], ['next', target]]));
    expect(location(response).href).toBe(`${origin}${target}`);
    expect(fetcher).not.toHaveBeenCalled();
    expect(sdk.refresh).not.toHaveBeenCalled();
  });

  it.each([null, { actorId: id, tenantId: id, role: 'staff' }])('does not substitute exchange metadata for the current product identity/token %j', async (identity) => {
    sdk.identity.mockResolvedValue(identity);
    const response = await GET(request([['code', 'synthetic-code'], ['next', target]]));
    expectLogin(response, 'unauthorized', target);
    expect(fetcher).not.toHaveBeenCalled();
    expect(sdk.refresh).not.toHaveBeenCalled();
  });

  it.each([
    ['empty', [['next', '']]],
    ['arbitrary internal', [['next', '/today']]],
    ['absolute', [['next', `https://foreign.synthetic.invalid${target}`]]],
    ['duplicate same', [['next', target], ['next', target]]],
    ['duplicate mixed', [['next', target], ['next', '/today']]],
    ['inner encoding', [['next', target.replace(id, '%61' + id.slice(1))]]],
    ['query', [['next', `${target}?actor_id=foreign`]]],
    ['fragment', [['next', `${target}#foreign`]]],
  ] as const)('keeps invalid-present %s closed after successful exchange without provisioning', async (_label, entries) => {
    const response = await GET(request([['code', 'synthetic-code'], ...entries.map(([key, value]): [string, string] => [key, value])]));
    expectLogin(response, 'invalid_link', '');
    expect(fetcher).not.toHaveBeenCalled();
    expect(sdk.refresh).not.toHaveBeenCalled();
    expect(location(response).href).not.toContain('foreign');
  });

  it.each([
    ['provider denied', 'oauth_denied', [['error', 'access_denied']], 'denied'],
    ['missing code', 'invalid_link', [], 'missing'],
    ['missing configuration', 'invalid_link', [['code', 'synthetic-code']], 'configuration'],
    ['expired exchange', 'expired', [['code', 'synthetic-code']], 'expired'],
  ] as const)('preserves the valid target at the existing %s exit', async (_label, reason, entries, setup) => {
    if (setup === 'configuration') sdk.configured.mockReturnValue(false);
    if (setup === 'expired') sdk.exchange.mockResolvedValue({ data: { session: null }, error: { message: 'synthetic expiry' } });
    const response = await GET(request([...entries.map(([key, value]): [string, string] => [key, value]), ['next', target]]));
    expectLogin(response, reason, target);
    expect(fetcher).not.toHaveBeenCalled();
  });

  it('keeps a safe empty next marker when an early provider error receives duplicate targets', async () => {
    const response = await GET(request([['error', 'access_denied'], ['next', target], ['next', '/today']]));
    expectLogin(response, 'oauth_denied', '');
    expect(sdk.exchange).not.toHaveBeenCalled();
    expect(fetcher).not.toHaveBeenCalled();
  });

  it.each([target, ''])('keeps a valid invite ahead of next=%s after authentication', async (next) => {
    const response = await GET(request([['code', 'synthetic-code'], ['next', next]], invite));
    expect(location(response).href).toBe(`${origin}/invite/${invite}`);
    expect(fetcher).not.toHaveBeenCalled();
    expect(sdk.refresh).not.toHaveBeenCalled();
  });

  it('does not treat an invalid invite cookie as authority to bypass the staff return boundary', async () => {
    const response = await GET(request([['code', 'synthetic-code'], ['next', target]], 'not-valid'));
    expect(location(response).href).toBe(`${origin}${target}`);
    expect(fetcher).not.toHaveBeenCalled();
  });

  it('preserves no-next OAuth provisioning, exchanged-token forwarding, refresh and first-run landing', async () => {
    sdk.identity.mockResolvedValue(null);
    fetcher.mockResolvedValue(new Response(JSON.stringify({ tenantId: id, requiresTokenRefresh: true }), { status: 200 }));
    const response = await GET(request([['code', 'synthetic-code']]));
    expect(location(response).href).toBe(`${origin}/onboarding/intro`);
    expect(fetcher).toHaveBeenCalledOnce();
    const [url, options] = fetcher.mock.calls[0];
    expect(url).toBe('https://u07-upstream.synthetic.invalid/v1/onboarding/workspaces/provisional');
    expect(options).toMatchObject({ method: 'POST', headers: { authorization: 'Bearer synthetic-exchanged-token' }, cache: 'no-store' });
    expect(sdk.refresh).toHaveBeenCalledOnce();
  });

  it.each([
    ['unavailable', 503, {}, 'provisioning_unavailable'],
    ['malformed', 200, {}, 'provisioning_malformed'],
    ['unauthorized', 403, {}, 'unauthorized'],
  ] as const)('preserves no-next provisioning %s denial', async (_label, status, body, reason) => {
    fetcher.mockResolvedValue(new Response(JSON.stringify(body), { status }));
    expectLogin(await GET(request([['code', 'synthetic-code']])), reason, undefined);
    expect(fetcher).toHaveBeenCalledOnce();
    expect(sdk.refresh).not.toHaveBeenCalled();
  });

  it('preserves the no-next token-refresh failure instead of sending an unusable token onward', async () => {
    fetcher.mockResolvedValue(new Response(JSON.stringify({ tenantId: id, requiresTokenRefresh: true }), { status: 200 }));
    sdk.refresh.mockResolvedValue({ error: { message: 'synthetic refresh failure' } });
    expectLogin(await GET(request([['code', 'synthetic-code']])), 'token_refresh_failed', undefined);
    expect(fetcher).toHaveBeenCalledOnce();
  });

  it('preserves the existing valid invite when next is absent', async () => {
    expect(location(await GET(request([['code', 'synthetic-code']], invite))).href).toBe(`${origin}/invite/${invite}`);
    expect(fetcher).not.toHaveBeenCalled();
  });

  it.each([null, { actorId: id, tenantId: id, role: 'staff', accessToken: 'synthetic-verified-token' }])('preserves POST 303 and its old landing, independently of a next query %j', async (identity) => {
    sdk.identity.mockResolvedValue(identity);
    const response = await POST(new NextRequest(`${origin}/auth/callback?next=${encodeURIComponent(target)}`, { method: 'POST' }));
    expect(response.status).toBe(303);
    expect(location(response).href).toBe(`${origin}${identity ? '/onboarding/intro' : '/login'}`);
    expect(sdk.exchange).not.toHaveBeenCalled();
    expect(fetcher).not.toHaveBeenCalled();
  });
});
