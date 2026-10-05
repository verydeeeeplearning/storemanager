import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { NextRequest } from 'next/server';
import type { ComponentType } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { GET as callbackGet } from '@/app/auth/callback/route';
import { GET as confirmGet } from '@/app/auth/confirm/route';
import LoginPage from '@/app/login/page';
import { LoginForm } from '@/components/LoginForm';
import { OAuthButtons } from '@/components/OAuthButtons';
import { loginReasonNotice } from '@/lib/login-reason';

// The components and async page are real. Only browser/server SDK and identity seams are mocked.
// Test-only casts allow the pre-GREEN no-props components to execute, rather than fail type/import checks.
const FormWithReturn = LoginForm as ComponentType<{ returnTo?: unknown }>;
const OAuthWithReturn = OAuthButtons as ComponentType<{ returnTo?: unknown }>;
const sdk = vi.hoisted(() => ({
  otp: vi.fn(), oauth: vi.fn(), browserCreate: vi.fn(), browserConfigured: vi.fn(),
  serverCreate: vi.fn(), serverConfigured: vi.fn(), verify: vi.fn(), exchange: vi.fn(), refresh: vi.fn(), identity: vi.fn(),
}));
vi.mock('@/lib/supabase/client', () => ({ createClient: sdk.browserCreate, isSupabaseConfigured: sdk.browserConfigured }));
vi.mock('@/lib/supabase/server', () => ({ createClient: sdk.serverCreate, isServerSupabaseConfigured: sdk.serverConfigured }));
vi.mock('@/lib/auth', () => ({ getVerifiedIdentity: sdk.identity }));

const id = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const target = `/work/vacancies/${id}`;
type LoginQuery = { reason?: string; next?: string | string[] };
const page = (query: LoginQuery) => LoginPage({ searchParams: Promise.resolve(query) });
function queryFromLocation(response: Response): LoginQuery {
  const url = new URL(response.headers.get('location')!);
  const values = url.searchParams.getAll('next');
  return { reason: url.searchParams.get('reason') ?? undefined,
    ...(values.length ? { next: values.length === 1 ? values[0] : values } : {}) };
}
async function submitOtpIfPresent() {
  const email = screen.queryByRole('textbox', { name: '업무 이메일' });
  const submit = screen.queryByRole('button', { name: '매직링크 받기' });
  if (!email || !submit) return;
  fireEvent.change(email, { target: { value: 'staff@u07.synthetic.invalid' } });
  await act(async () => { fireEvent.click(submit); });
}
async function startOAuthIfPresent() {
  const button = screen.queryByRole('button', { name: '카카오로 시작하기' });
  if (button) await act(async () => { fireEvent.click(button); });
}
async function attemptVisibleAuthTwice() {
  for (let attempt = 0; attempt < 2; attempt += 1) {
    await submitOtpIfPresent();
    await startOAuthIfPresent();
  }
}
function expectNoAuthStart() {
  expect(sdk.browserCreate).not.toHaveBeenCalled();
  expect(sdk.otp).not.toHaveBeenCalled();
  expect(sdk.oauth).not.toHaveBeenCalled();
}
function expectSdkReturn(next: string | undefined) {
  const otp = sdk.otp.mock.calls[0][0];
  const oauth = sdk.oauth.mock.calls[0][0];
  expect(otp.email).toBe('staff@u07.synthetic.invalid');
  expect(otp.options.shouldCreateUser).toBe(false);
  expect(oauth.provider).toBe('kakao');
  for (const [raw, path] of [[otp.options.emailRedirectTo, '/auth/confirm'], [oauth.options.redirectTo, '/auth/callback']]) {
    const url = new URL(raw);
    expect(url.origin).toBe(window.location.origin);
    expect(url.pathname).toBe(path);
    expect(url.searchParams.getAll('next')).toEqual(next === undefined ? [] : [next]);
    expect(url.hash).toBe('');
    expect([...url.searchParams.keys()]).toEqual(next === undefined ? [] : ['next']);
  }
}

beforeEach(() => {
  vi.resetAllMocks();
  vi.stubEnv('NEXT_PUBLIC_OAUTH_PROVIDERS', 'kakao,naver');
  sdk.browserConfigured.mockReturnValue(true);
  sdk.serverConfigured.mockReturnValue(true);
  sdk.otp.mockResolvedValue({ error: null });
  sdk.oauth.mockResolvedValue({ error: null });
  sdk.browserCreate.mockReturnValue({ auth: { signInWithOtp: sdk.otp, signInWithOAuth: sdk.oauth } });
  sdk.verify.mockResolvedValue({ error: { message: 'synthetic expiry' } });
  sdk.exchange.mockResolvedValue({ data: { session: null }, error: { message: 'synthetic expiry' } });
  sdk.refresh.mockResolvedValue({ error: null });
  sdk.serverCreate.mockResolvedValue({ auth: { verifyOtp: sdk.verify, exchangeCodeForSession: sdk.exchange, refreshSession: sdk.refresh } });
  sdk.identity.mockResolvedValue({ actorId: id, tenantId: id, role: 'staff', accessToken: 'synthetic-verified-token' });
});
afterEach(() => vi.unstubAllEnvs());

describe('U07 actual async login page and real auth children', () => {
  it('preserves absent-next legacy SDK destinations and existing-user-only OTP', async () => {
    render(await page({}));
    await attemptVisibleAuthTwice();
    expect(sdk.otp).toHaveBeenCalledTimes(2);
    expect(sdk.oauth).toHaveBeenCalledTimes(2);
    expectSdkReturn(undefined);
    expect(screen.queryByRole('button', { name: '네이버로 시작하기' })).toBeNull();
  });

  it('does not close ordinary no-next login merely because its existing reason is invalid_link', async () => {
    render(await page({ reason: 'invalid_link' }));
    expect(screen.getByText(loginReasonNotice('invalid_link')!.what)).toBeTruthy();
    await submitOtpIfPresent();
    await startOAuthIfPresent();
    expect(sdk.otp).toHaveBeenCalledOnce();
    expect(sdk.oauth).toHaveBeenCalledOnce();
    expectSdkReturn(undefined);
  });

  it('carries the canonical request from actual async searchParams through both real children into SDK options', async () => {
    render(await page({ next: `/work/vacancies/${id.toUpperCase()}` }));
    await submitOtpIfPresent();
    await startOAuthIfPresent();
    expect(sdk.otp).toHaveBeenCalledOnce();
    expect(sdk.oauth).toHaveBeenCalledOnce();
    expectSdkReturn(target);
  });

  it.each([
    ['empty', ''],
    ['single arbitrary path', '/today'],
    ['absolute', `https://foreign.synthetic.invalid${target}`],
    ['one-element array', [target]],
    ['duplicate same', [target, target]],
    ['duplicate mixed', [target, '/today']],
    ['encoded target', encodeURIComponent(target)],
    ['inner encoded UUID', target.replace(id, '%61' + id.slice(1))],
    ['query', `${target}?store_id=foreign`],
    ['fragment', `${target}#foreign`],
    ['whitespace', ` ${target}`],
  ] as [string, string | string[]][])('does not start either SDK from invalid-present %s, including retries', async (_label, next) => {
    render(await page({ next }));
    // Exercise any controls that the pre-GREEN page still exposes before asserting the closed boundary.
    await attemptVisibleAuthTwice();
    expectNoAuthStart();
    expect(screen.getByText(loginReasonNotice('invalid_link')!.what)).toBeTruthy();
    expect(screen.queryByRole('textbox', { name: '업무 이메일' })).toBeNull();
    expect(screen.queryByRole('button', { name: '매직링크 받기' })).toBeNull();
    expect(screen.queryByRole('button', { name: '카카오로 시작하기' })).toBeNull();
    expect(document.body.textContent).not.toContain('foreign');
  });

  it.each(['callback', 'confirm'] as const)('keeps invalid next= closed after the real %s handler returns an error Location', async (kind) => {
    const origin = window.location.origin;
    const request = kind === 'callback'
      ? new NextRequest(`${origin}/auth/callback?error=access_denied&next=&next=${encodeURIComponent(target)}`)
      : new NextRequest(`${origin}/auth/confirm?token_hash=synthetic-token-hash&type=email&next=`);
    const response = await (kind === 'callback' ? callbackGet(request) : confirmGet(request));
    render(await page(queryFromLocation(response)));
    await attemptVisibleAuthTwice();
    expectNoAuthStart();
    expect(new URL(response.headers.get('location')!).searchParams.getAll('next')).toEqual(['']);
    expect(screen.queryByRole('textbox', { name: '업무 이메일' })).toBeNull();
  });

  it.each(['callback', 'confirm'] as const)('retains a valid request through the real %s error Location and a new OTP/OAuth attempt', async (kind) => {
    const origin = window.location.origin;
    const url = new URL(kind === 'callback' ? '/auth/callback' : '/auth/confirm', origin);
    if (kind === 'callback') url.searchParams.append('error', 'access_denied');
    else { url.searchParams.append('token_hash', 'synthetic-token-hash'); url.searchParams.append('type', 'email'); }
    url.searchParams.append('next', target);
    const response = await (kind === 'callback' ? callbackGet(new NextRequest(url)) : confirmGet(new NextRequest(url)));
    render(await page(queryFromLocation(response)));
    await submitOtpIfPresent();
    await startOAuthIfPresent();
    expect(sdk.otp).toHaveBeenCalledOnce();
    expect(sdk.oauth).toHaveBeenCalledOnce();
    expectSdkReturn(target);
    expect(new URL(response.headers.get('location')!).searchParams.getAll('next')).toEqual([target]);
  });
});

describe('U07 direct real child returnTo guards', () => {
  it.each([
    ['empty', ''], ['null', null], ['number', 7], ['array', [target]],
    ['other route', '/today'], ['external', `https://foreign.synthetic.invalid${target}`],
    ['inner encoding', target.replace(id, '%61' + id.slice(1))], ['query', `${target}?actor_id=foreign`],
  ])('does not call the SDK for malformed direct returnTo=%s, even after two attempts', async (_label, returnTo) => {
    render(<><FormWithReturn returnTo={returnTo} /><OAuthWithReturn returnTo={returnTo} /></>);
    await attemptVisibleAuthTwice();
    expectNoAuthStart();
  });

  it('canonicalizes a valid direct child target into same-origin options without accepting a provider alias', async () => {
    render(<><FormWithReturn returnTo={`/work/vacancies/${id.toUpperCase()}`} /><OAuthWithReturn returnTo={target} /></>);
    await submitOtpIfPresent();
    await startOAuthIfPresent();
    expect(sdk.otp).toHaveBeenCalledOnce();
    expect(sdk.oauth).toHaveBeenCalledOnce();
    expectSdkReturn(target);
  });

  it('keeps the valid target on a transient SDK failure and a retry, with unchanged same-origin destinations', async () => {
    sdk.otp.mockResolvedValueOnce({ error: { message: 'synthetic transient' } });
    sdk.oauth.mockResolvedValueOnce({ error: { message: 'synthetic transient' } });
    render(<><FormWithReturn returnTo={target} /><OAuthWithReturn returnTo={target} /></>);
    await attemptVisibleAuthTwice();
    await waitFor(() => { expect(sdk.otp).toHaveBeenCalledTimes(2); expect(sdk.oauth).toHaveBeenCalledTimes(2); });
    expectSdkReturn(target);
    expect(sdk.otp.mock.calls[1][0].options).toEqual(sdk.otp.mock.calls[0][0].options);
    expect(sdk.oauth.mock.calls[1][0].options).toEqual(sdk.oauth.mock.calls[0][0].options);
  });

  it('preserves permanent missing-configuration denial for otherwise valid targets', async () => {
    sdk.browserConfigured.mockReturnValue(false);
    render(<><FormWithReturn returnTo={target} /><OAuthWithReturn returnTo={target} /></>);
    await attemptVisibleAuthTwice();
    expectNoAuthStart();
    expect(screen.getAllByRole('alert')).toHaveLength(2);
    expect(screen.queryByText('메일함에서 일회용 로그인 링크를 확인해 주세요.')).toBeNull();
  });
});
