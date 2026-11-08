import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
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
// 로그인 화면은 콜백과 같은 초대 쿠키를 읽는다(webapp-upgrade F16). 시험마다 쿠키 값을 바꾼다.
const jar = vi.hoisted(() => new Map<string, string>());
vi.mock('next/headers', () => ({ cookies: async () => ({ get: (name: string) => (jar.has(name) ? { name, value: jar.get(name) } : undefined) }) }));

// 🔒 구역 이름은 사람 기준이다 — 누가 어느 길로 들어오는지 이름만 보고 고른다(webapp-upgrade F15).
const QUICK = '점주의 간편 로그인';
// 🔒 이메일 링크는 이미 가입한 계정만 받는다(`shouldCreateUser:false`) — 구역과 입력칸을 그 사람으로 부른다(R10).
const EMAIL = '이미 가입한 분의 이메일 로그인';
// 🔒 '없어야 한다'는 단언도 이 이름을 쓴다 — 이름이 바뀌었는데 옛 이름으로 없다고 재면 저절로 통과한다.
const EMAIL_FIELD = '가입한 이메일';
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
  const email = screen.queryByRole('textbox', { name: EMAIL_FIELD });
  // 첫 전송이 성공하면 같은 버튼이 '링크 다시 받기'가 된다. 같은 버튼으로 다시 보낸다.
  const submit = screen.queryByRole('button', { name: /^(로그인 링크 받기|링크 다시 받기)$/ });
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
afterEach(() => {
  vi.unstubAllEnvs();
  jar.clear();
});

describe('로그인 첫 화면 문구와 보낸 뒤 상태 (2026-10-29 webapp-upgrade E01)', () => {
  it('카드 제목은 과업 이름이고 처음 온 사람을 배제하는 인사·질문이 없다', async () => {
    render(await page({}));
    expect(screen.getByRole('heading', { level: 2, name: '로그인' })).toBeTruthy();
    expect(screen.queryByText(/다시 만나 반가워요/)).toBeNull();
    expect(screen.queryByText(/이미 초대받으셨나요/)).toBeNull();
    // 링크 정책 문구는 사업 사실이라 그대로 남는다.
    expect(screen.getByText('링크는 한 번만 사용할 수 있으며 만료되면 새로 요청할 수 있습니다.')).toBeTruthy();
  });

  it('🔒 처음 가입하는 길(간편 로그인)과 이미 가입한 분의 이메일 로그인을 이름 붙은 두 구역으로 나눈다', async () => {
    render(await page({}));
    const quick = screen.getByRole('region', { name: QUICK });
    const email = screen.getByRole('region', { name: EMAIL });
    expect(within(quick).getByRole('button', { name: /카카오/ })).toBeTruthy();
    expect(quick.textContent).toContain('처음 오신 점주라면');
    // 🔒 이미 가입한 점주도 자기 길로 읽는다(webapp-upgrade F9).
    expect(quick.textContent).toContain('이미 간편 로그인으로 가입하셨다면 바로');
    // 🔒 초대받은 직원이 이 길로 들어오면 자기 워크스페이스가 생겨 초대 수락이 막힌다(`lib/invite-flow.ts`).
    expect(quick.textContent).toContain('초대 링크로 들어와 주세요');
    // 🔒 직원 안내는 설명 문단이 아니라 버튼 바로 위의 경고 줄이다(critique E01 문제 1).
    const staff = within(quick).getByText(/아직 합류를 마치지 않은 직원이라면/);
    expect(staff.classList.contains('login-staff-note')).toBe(true);
    // 🔒 이유는 버튼 아래 보조 글이다 — 버튼 앞 글을 줄여 점주의 주 경로를 올린다(webapp-upgrade R6).
    const why = within(quick).getByText(/초대한 가게와 별도로 새 가게 계정이 만들어져/);
    expect(why.classList.contains('login-staff-why')).toBe(true);
    expect(within(quick).getByRole('button', { name: /카카오/ }).compareDocumentPosition(why) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(staff.compareDocumentPosition(within(quick).getByRole('button', { name: /카카오/ })) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(within(email).getByRole('textbox', { name: EMAIL_FIELD })).toBeTruthy();
    expect(quick.compareDocumentPosition(email) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it('🔒 간편 로그인이 켜져 있으면 간편 로그인이 주요 버튼이고 이메일 링크는 보조 버튼이다 [F15]', async () => {
    render(await page({}));
    const quick = screen.getByRole('region', { name: QUICK });
    const email = screen.getByRole('region', { name: EMAIL });
    expect(within(quick).getByRole('button', { name: /카카오/ }).classList.contains('oauth-button--primary')).toBe(true);
    const submit = within(email).getByRole('button', { name: '로그인 링크 받기' });
    expect(submit.classList.contains('secondary')).toBe(true);
    expect(submit.classList.contains('primary')).toBe(false);
  });

  it('🔒 공급자가 여럿이어도 주요 버튼은 카카오 하나다 [R5]', async () => {
    vi.stubEnv('NEXT_PUBLIC_OAUTH_PROVIDERS', 'google,kakao');
    render(await page({}));
    const quick = screen.getByRole('region', { name: QUICK });
    expect(within(quick).getByRole('button', { name: /카카오/ }).classList.contains('oauth-button--primary')).toBe(true);
    expect(within(quick).getByRole('button', { name: /Google/ }).classList.contains('oauth-button--primary')).toBe(false);
  });

  it('카카오가 꺼져 있으면 첫 공급자가 주요 버튼이다 [R5]', async () => {
    vi.stubEnv('NEXT_PUBLIC_OAUTH_PROVIDERS', 'google,apple');
    render(await page({}));
    const quick = screen.getByRole('region', { name: QUICK });
    expect(within(quick).getByRole('button', { name: /Google/ }).classList.contains('oauth-button--primary')).toBe(true);
    expect(within(quick).getByRole('button', { name: /Apple/ }).classList.contains('oauth-button--primary')).toBe(false);
  });

  it.each(['expired', 'invalid_link'])('🔒 %s 사유로 오면 이메일 구역이 간편 로그인 구역보다 앞에 있다 [F15]', async (reason) => {
    render(await page({ reason }));
    const quick = screen.getByRole('region', { name: QUICK });
    const email = screen.getByRole('region', { name: EMAIL });
    expect(email.compareDocumentPosition(quick) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    // 🔒 강조도 순서를 따른다 — 링크를 다시 받을 사람에게 이메일 버튼이 주요 버튼이다(webapp-upgrade R11).
    const submit = within(email).getByRole('button', { name: '로그인 링크 받기' });
    expect(submit.classList.contains('primary')).toBe(true);
    expect(within(quick).getByRole('button', { name: /카카오/ }).classList.contains('oauth-button--primary')).toBe(false);
  });

  it('🔒 초대 링크가 무효인 사유에서는 직원 안내가 그 링크를 다시 쓰라고 하지 않는다 [F15]', async () => {
    render(await page({ reason: 'invalid_invite' }));
    const quick = screen.getByRole('region', { name: QUICK });
    expect(quick.textContent).not.toContain('초대 링크로 들어와');
    expect(quick.textContent).toContain('새 초대를 요청');
  });

  it('🔒 초대 링크로 들어왔으면 간편 로그인이 합류로 이어진다고 말하고 직원 경고를 하지 않는다 [F16]', async () => {
    jar.set('storeos_invite', 'Tk_synthetic-invite-token-0123456789abcd');
    render(await page({}));
    const quick = screen.getByRole('region', { name: '간편 로그인으로 합류하기' });
    expect(quick.textContent).toContain('새 가게 계정을 만들지 않고');
    expect(quick.textContent).toContain("'합류 정보를 확인해 주세요' 화면으로 이어집니다");
    expect(quick.textContent).not.toContain('초대 링크로 들어와');
    expect(quick.textContent).not.toContain('새 가게 계정이 만들어져');
    expect(quick.querySelector('.login-staff-note, .login-staff-why')).toBeNull();
    // 🔒 강조는 그대로다 — 합류할 사람에게도 간편 로그인이 주요 버튼이다.
    expect(within(quick).getByRole('button', { name: /카카오/ }).classList.contains('oauth-button--primary')).toBe(true);
    const email = screen.getByRole('region', { name: EMAIL });
    // 🔒 같은 구역의 입력칸 이름도 구역 이름과 같은 사람을 가리킨다 [R3].
    expect(within(email).getByRole('textbox', { name: EMAIL_FIELD })).toBeTruthy();
    // 🔒 이메일 링크로 로그인하면 합류 판정 전에 오늘 화면으로 간다 — 초대 링크를 다시 열게 한다 [R9].
    expect(email.textContent).toContain('로그인한 뒤 받은 초대 링크를 다시 열어 주세요');
    expect(screen.queryByRole('region', { name: QUICK })).toBeNull();
    // 🔒 시간 조건이 있는 정책 문장은 사용자가 확인하도록 표시한다 [R5].
    expect(quick.querySelector('[data-confirm="초대 합류 로그인 제한 시간"]')?.textContent).toContain('15분 안에');
  });

  it('🔒 합류 중 간편 로그인을 취소하고 돌아오면 간편 로그인으로 다시 시도하라고 한다 [R4]', async () => {
    jar.set('storeos_invite', 'Tk_synthetic-invite-token-0123456789abcd');
    render(await page({ reason: 'oauth_denied' }));
    const notice = screen.getAllByRole('status').find((node) => node.classList.contains('login-reason'));
    expect(notice?.textContent).toContain('간편 로그인으로 다시 시도');
    expect(notice?.textContent).not.toContain('이메일');
  });

  it.each(['expired', 'invalid_link'])('🔒 합류 중 %s 사유로 오면 간편 로그인 구역이 먼저이고 두 길을 함께 안내한다 [R12]', async (reason) => {
    jar.set('storeos_invite', 'Tk_synthetic-invite-token-0123456789abcd');
    render(await page({ reason }));
    const quick = screen.getByRole('region', { name: '간편 로그인으로 합류하기' });
    const email = screen.getByRole('region', { name: EMAIL });
    // 🔒 콜백도 같은 사유를 보낸다 — 간편 로그인으로 합류하던 사람에게 받을 수 없는 이메일 링크를 먼저 권하지 않는다.
    expect(quick.compareDocumentPosition(email) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(within(quick).getByRole('button', { name: /카카오/ }).classList.contains('oauth-button--primary')).toBe(true);
    expect(within(email).getByRole('button', { name: '로그인 링크 받기' }).classList.contains('primary')).toBe(false);
    const notice = screen.getAllByRole('status').find((node) => node.classList.contains('login-reason'));
    expect(notice?.textContent).toContain('로그인을 마치지 못했습니다');
    expect(notice?.textContent).toContain('간편 로그인');
    expect(notice?.textContent).toContain('새 링크');
  });

  it('합류 중이어도 간편 로그인이 꺼져 있으면 링크 만료 안내는 그대로다 [R12]', async () => {
    vi.stubEnv('NEXT_PUBLIC_OAUTH_PROVIDERS', '');
    jar.set('storeos_invite', 'Tk_synthetic-invite-token-0123456789abcd');
    render(await page({ reason: 'expired' }));
    // 간편 로그인을 쓸 수 없으면 만료된 것은 이메일 링크다 — 지금의 안내가 맞다.
    expect(screen.getByText(loginReasonNotice('expired')!.what)).toBeTruthy();
    expect(document.body.textContent).not.toContain('간편 로그인을 다시 눌러');
  });

  it('🔒 합류가 아닐 때 간편 로그인 취소 안내는 이메일 링크를 이미 가입한 분에게만 권한다 [R10]', async () => {
    render(await page({ reason: 'oauth_denied' }));
    const notice = screen.getAllByRole('status').find((node) => node.classList.contains('login-reason'));
    expect(notice?.textContent).toContain('이미 가입한 분은');
    expect(notice?.textContent).not.toContain('초대받았다면');
  });

  it('초대 쿠키가 토큰 모양이 아니면 지금의 직원 경고를 그대로 보인다 [F16]', async () => {
    jar.set('storeos_invite', 'not a token');
    render(await page({}));
    const quick = screen.getByRole('region', { name: QUICK });
    expect(quick.textContent).toContain('초대 링크로 들어와 주세요');
    expect(within(quick).getByText(/초대 링크를 거치지 않고/).classList.contains('login-staff-why')).toBe(true);
    expect(screen.getByRole('region', { name: EMAIL })).toBeTruthy();
  });

  it('🔒 초대 링크가 무효라는 사유에서는 쿠키가 남아 있어도 합류 안내를 하지 않는다 [F16]', async () => {
    jar.set('storeos_invite', 'Tk_synthetic-invite-token-0123456789abcd');
    render(await page({ reason: 'invalid_invite' }));
    const quick = screen.getByRole('region', { name: QUICK });
    expect(quick.textContent).toContain('새 초대를 요청');
    expect(screen.queryByRole('region', { name: '간편 로그인으로 합류하기' })).toBeNull();
  });

  it('🔒 간편 로그인이 연결되지 않았으면 처음 가입할 길이 지금 없다고 사실대로 말한다', async () => {
    vi.stubEnv('NEXT_PUBLIC_OAUTH_PROVIDERS', '');
    render(await page({}));
    expect(screen.queryByRole('region', { name: QUICK })).toBeNull();
    expect(screen.getByRole('region', { name: EMAIL })).toBeTruthy();
    expect(screen.getByText(/처음 가입은 간편 로그인으로만 할 수 있습니다/)).toBeTruthy();
    // 이메일 링크가 유일한 길이면 그대로 주요 버튼이다(F15).
    expect(screen.getByRole('button', { name: '로그인 링크 받기' }).classList.contains('primary')).toBe(true);
  });

  it('보낸 뒤 받는 주소를 상태 영역에 남기고 같은 버튼으로 다시 받게 한다', async () => {
    render(<FormWithReturn />);
    fireEvent.change(screen.getByRole('textbox', { name: EMAIL_FIELD }), { target: { value: 'owner@sent.synthetic.invalid' } });
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: '로그인 링크 받기' })); });
    const status = await screen.findByRole('status');
    expect(status.textContent).toContain('owner@sent.synthetic.invalid');
    expect(status.textContent).toContain('스팸함');
    expect(screen.getByRole('button', { name: '링크 다시 받기' })).toBeTruthy();
  });

  it('실패하면 받는 주소를 보냈다고 말하지 않고 버튼 이름도 그대로다', async () => {
    sdk.otp.mockResolvedValueOnce({ error: { message: 'synthetic transient' } });
    render(<FormWithReturn />);
    fireEvent.change(screen.getByRole('textbox', { name: EMAIL_FIELD }), { target: { value: 'owner@sent.synthetic.invalid' } });
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: '로그인 링크 받기' })); });
    // 알림 영역은 처음부터 비어 있는 채로 있다 — 실패 문장이 채워질 때까지 기다린 뒤 본다.
    const alert = screen.getByRole('alert');
    await waitFor(() => expect(alert.textContent).toContain('로그인 링크를 보내지 못했습니다'));
    expect(alert.textContent).not.toContain('owner@sent.synthetic.invalid');
    expect(screen.getByRole('status').textContent).toBe('');
    expect(screen.getByRole('button', { name: '로그인 링크 받기' })).toBeTruthy();
  });

  it('🔒 로그인 화면의 실패 안내는 이미 가입한 주소 확인과 간편 로그인을 함께 말한다(webapp-upgrade F9, R10)', async () => {
    sdk.otp.mockResolvedValueOnce({ error: { message: 'synthetic failure', status: 400 } });
    render(await page({}));
    fireEvent.change(screen.getByRole('textbox', { name: EMAIL_FIELD }), { target: { value: 'owner@sent.synthetic.invalid' } });
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: '로그인 링크 받기' })); });
    const alert = screen.getAllByRole('alert').find((element) => element.closest('form'))!;
    await waitFor(() => expect(alert.textContent).toContain('이미 가입한 이메일 주소가 맞는지 확인'));
    expect(alert.textContent).toContain('간편 로그인');
  });

  it('🔒 요청 횟수 제한(429)이면 기다리라고 말한다(webapp-upgrade F9)', async () => {
    sdk.otp.mockResolvedValueOnce({ error: { message: 'synthetic rate limit', status: 429 } });
    render(<FormWithReturn />);
    fireEvent.change(screen.getByRole('textbox', { name: EMAIL_FIELD }), { target: { value: 'owner@sent.synthetic.invalid' } });
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: '로그인 링크 받기' })); });
    const alert = screen.getByRole('alert');
    await waitFor(() => expect(alert.textContent).toContain('잠시 기다린 뒤 다시 받아 주세요'));
  });
});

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
    expect(screen.queryByRole('textbox', { name: EMAIL_FIELD })).toBeNull();
    expect(screen.queryByRole('button', { name: '로그인 링크 받기' })).toBeNull();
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
    expect(screen.queryByRole('textbox', { name: EMAIL_FIELD })).toBeNull();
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
