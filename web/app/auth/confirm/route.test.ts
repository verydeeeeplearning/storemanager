import { NextRequest } from 'next/server';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { INVITE_COOKIE } from '@/lib/invite-flow';
import { GET } from './route';

const sdk = vi.hoisted(() => ({ configured: vi.fn(), verify: vi.fn(), identity: vi.fn(), create: vi.fn() }));
vi.mock('@/lib/supabase/server', () => ({ isServerSupabaseConfigured: sdk.configured, createClient: sdk.create }));
vi.mock('@/lib/auth', () => ({ getVerifiedIdentity: sdk.identity }));

const origin = 'https://u07.synthetic.invalid';
const id = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const target = `/work/vacancies/${id}`;
const invite = 'u07_synthetic_invite_token_123456789';
const fetcher = vi.fn();
function request(entries: [string, string][] = [], inviteCookie?: string) {
  const url = new URL('/auth/confirm', origin);
  for (const [key, value] of entries) url.searchParams.append(key, value);
  return new NextRequest(url, inviteCookie ? { headers: { cookie: `${INVITE_COOKIE}=${inviteCookie}` } } : undefined);
}
const authenticated = (entries: [string, string][] = [], inviteCookie?: string) =>
  request([['token_hash', 'synthetic-token-hash'], ['type', 'email'], ...entries], inviteCookie);
const location = (response: Response) => new URL(response.headers.get('location')!);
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
  sdk.verify.mockResolvedValue({ error: null });
  sdk.identity.mockResolvedValue({ actorId: id, tenantId: id, role: 'staff', accessToken: 'synthetic-verified-token' });
  sdk.create.mockResolvedValue({ auth: { verifyOtp: sdk.verify } });
  vi.stubGlobal('fetch', fetcher);
});
afterEach(() => vi.unstubAllGlobals());

describe('U07 actual OTP confirmation return boundary', () => {
  it('returns a verified employee to the canonical request after the real handler verifies the OTP', async () => {
    const response = await GET(authenticated([['next', `/work/vacancies/${id.toUpperCase()}`]]));
    expect(location(response).href).toBe(`${origin}${target}`);
    expect(sdk.verify).toHaveBeenCalledExactlyOnceWith({ token_hash: 'synthetic-token-hash', type: 'email' });
    expect(sdk.identity).toHaveBeenCalledOnce();
    expect(fetcher).not.toHaveBeenCalled();
  });

  it.each([null, { actorId: id, tenantId: id, role: 'staff' }])('requires current verified identity and its forwarding token %j', async (identity) => {
    sdk.identity.mockResolvedValue(identity);
    expectLogin(await GET(authenticated([['next', target]])), 'unauthorized', target);
    expect(fetcher).not.toHaveBeenCalled();
  });

  it.each(['owner', 'store_manager', 'hq_admin'])('returns verified %s only to the role-guarded request page, with no provisioning', async (role) => {
    sdk.identity.mockResolvedValue({ actorId: id, tenantId: id, role, accessToken: 'synthetic-verified-token' });
    expect(location(await GET(authenticated([['next', target]]))).href).toBe(`${origin}${target}`);
    expect(fetcher).not.toHaveBeenCalled();
  });

  it.each([
    ['empty', [['next', '']]],
    ['other product route', [['next', '/today']]],
    ['absolute', [['next', `https://foreign.synthetic.invalid${target}`]]],
    ['duplicate same', [['next', target], ['next', target]]],
    ['duplicate mixed', [['next', target], ['next', '/today']]],
    ['inner encoded separator', [['next', target.replace('/work/', '/work%2F')]]],
    ['query', [['next', `${target}?store_id=foreign`]]],
    ['trailing segment', [['next', `${target}/other`]]],
  ] as const)('keeps invalid-present %s out of today/onboarding and preserves an empty retry marker', async (_label, entries) => {
    expectLogin(await GET(authenticated(entries.map(([key, value]): [string, string] => [key, value]))), 'invalid_link', '');
    expect(fetcher).not.toHaveBeenCalled();
  });

  it.each([
    ['missing token', false],
    ['missing configuration', false],
    ['expired OTP', true],
  ] as const)('preserves a valid target through %s', async (label, hasOtp) => {
    if (label === 'missing configuration') sdk.configured.mockReturnValue(false);
    if (hasOtp) sdk.verify.mockResolvedValue({ error: { message: 'synthetic expiry' } });
    const req = label === 'missing token' ? request([['type', 'email'], ['next', target]]) : authenticated([['next', target]]);
    expectLogin(await GET(req), hasOtp ? 'expired' : 'invalid_link', target);
    expect(fetcher).not.toHaveBeenCalled();
  });

  it('does not lose invalid presence when OTP verification fails', async () => {
    sdk.verify.mockResolvedValue({ error: { message: 'synthetic expiry' } });
    expectLogin(await GET(authenticated([['next', '']])), 'expired', '');
    expect(fetcher).not.toHaveBeenCalled();
  });

  it.each([target, ''])('honors a valid invite before next=%s only on the next-present successful branch', async (next) => {
    expect(location(await GET(authenticated([['next', next]], invite))).href).toBe(`${origin}/invite/${invite}`);
    expect(fetcher).not.toHaveBeenCalled();
  });

  it('does not let an invalid invite replace an existing employee request', async () => {
    expect(location(await GET(authenticated([['next', target]], 'bad'))).href).toBe(`${origin}${target}`);
    expect(fetcher).not.toHaveBeenCalled();
  });

  it.each([undefined, invite])('preserves no-next OTP today landing even with invite cookie=%s', async (cookie) => {
    sdk.identity.mockResolvedValue(null);
    expect(location(await GET(authenticated([], cookie))).href).toBe(`${origin}/today`);
    expect(sdk.verify).toHaveBeenCalledExactlyOnceWith({ token_hash: 'synthetic-token-hash', type: 'email' });
    expect(sdk.identity).not.toHaveBeenCalled();
    expect(fetcher).not.toHaveBeenCalled();
  });

  it('preserves absent-next invalid-link and expired-OTP reasons', async () => {
    expectLogin(await GET(request()), 'invalid_link', undefined);
    sdk.verify.mockResolvedValue({ error: { message: 'synthetic expiry' } });
    expectLogin(await GET(authenticated()), 'expired', undefined);
    expect(fetcher).not.toHaveBeenCalled();
  });
});
