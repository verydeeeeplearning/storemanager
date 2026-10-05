/**
 * 프록시의 공개 경로 결정을 고정한다.
 *
 * ## 🔴 이 파일이 없어서 치명적 결함이 초록을 통과했다 (감사 2026-09-03)
 *
 * `/invite/<token>` 이 공개 목록에 없어서, 초대받은 사람이 링크를 열면 `/login` 으로
 * 튕겼다. 그러면 초대 쿠키 없이 로그인하게 되고 `auth/callback` 이 자기 소유 TRIAL
 * 테넌트를 만든다. 곧이어 수락이 `409 already_in_another_tenant` 로 막히는데
 * `users.tenant_id` 는 NOT NULL 단일 값이라 옮길 수도 없다.
 *
 * ⚠️ 즉 **그 되돌릴 수 없는 실패를 막으려고 쓴 코드가, 목록 한 줄 때문에 항상 그 실패를
 * 일으켰다.** 그런데 웹 테스트 2,153건이 전부 초록이었다.
 *
 * ## 왜 초록이었는가
 *
 * `e2e/live/tests/05-invitation-completion.spec.ts` 가 초대 링크를 열기 **전에**
 * `POST /api/test/session` 으로 E2E 세션 쿠키를 발급한다. 그러면 `proxy.ts` 의 E2E
 * 우회가 프록시를 통째로 건너뛴다. 실제 사용자가 놓이는 유일한 상태인 **'세션 없음'** 은
 * 어떤 테스트도 지나가지 않았다([[fixture-guarantees-what-the-test-asserts]]).
 *
 * 🔒 그래서 여기서는 세션을 만들지 않는다. 이 파일이 보는 것은 **인증 이전의 판단**
 * 하나뿐이다. 그 판단은 순수 함수라 브라우저도 Supabase 도 필요 없다.
 */
import { describe, expect, it } from 'vitest';

import { isPublicPath } from './proxy';

describe('프록시 공개 경로', () => {
  it('초대 페이지는 로그아웃 상태로 열려야 한다', () => {
    // 🔴 이것이 감사가 찾은 결함이다. 이 단언 하나가 없어서 되돌릴 수 없는 계정 손상이
    //    모든 초대에서 일어났다.
    expect(isPublicPath('/invite/abc123')).toBe(true);
    expect(isPublicPath('/invite/')).toBe(true);
  });

  it('초대 시작 POST 는 열려 있고 그 하위 경로는 열리지 않는다', () => {
    // 그 버튼이 제출하는 경로다. 막히면 401 JSON 이 돌아오고 초대가 시작되지 않는다.
    expect(isPublicPath('/api/invitations/start')).toBe(true);

    // 🔒 접두사가 아니라 정확한 경로로 열었는지 본다. 접두사로 열면 아래가 함께 열린다.
    expect(isPublicPath('/api/invitations/start/anything')).toBe(false);
  });

  it('로그인과 인증 콜백은 열려 있다', () => {
    expect(isPublicPath('/login')).toBe(true);
    expect(isPublicPath('/auth/callback')).toBe(true);
  });

  it('제품 화면과 제품 API 는 닫혀 있다', () => {
    // 🔒 음성 대조. 이것이 없으면 `isPublicPath` 가 상수 true 로 바뀌어도 위 단언들이
    //    전부 통과한다 — 그리고 그때 인증이 통째로 사라진다.
    expect(isPublicPath('/')).toBe(false);
    expect(isPublicPath('/dashboard')).toBe(false);
    expect(isPublicPath('/api/manager/summary')).toBe(false);
    expect(isPublicPath('/api/invitations/accept')).toBe(false);
  });

  it('공개 경로를 흉내 낸 경로는 열리지 않는다', () => {
    // ⚠️ `startsWith` 는 앞부분만 본다. 공격자가 만들 수 있는 이름이 우연히 통과하지
    //    않는지 확인한다.
    expect(isPublicPath('/logout-everyone')).toBe(false);
    expect(isPublicPath('/api/testify')).toBe(false);
    expect(isPublicPath('/invited-guests')).toBe(false);
  });
});

// U07: use the existing updateSession entry point, with no fixture-session bypass.
import { NextRequest } from 'next/server';
import { afterEach, beforeEach, vi } from 'vitest';
import { updateSession } from './proxy';

const staffReturnSdk = vi.hoisted(() => ({ create: vi.fn(), claims: vi.fn() }));
vi.mock('@supabase/ssr', () => ({ createServerClient: staffReturnSdk.create }));
vi.mock('@/lib/e2e-mock', () => ({ isE2EMockEnabled: () => false }));
const returnId = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const returnPath = `/work/vacancies/${returnId}`;
type CookieBridge = { cookies: { setAll: (items: { name: string; value: string; options?: { path?: string; httpOnly?: boolean } }[]) => void } };
let bridge: CookieBridge;
beforeEach(() => {
  staffReturnSdk.create.mockReset();
  staffReturnSdk.claims.mockReset();
  staffReturnSdk.claims.mockResolvedValue({ data: { claims: null }, error: null });
  staffReturnSdk.create.mockImplementation((_url, _key, options: CookieBridge) => {
    bridge = options;
    return { auth: { getClaims: staffReturnSdk.claims } };
  });
  vi.stubEnv('NEXT_PUBLIC_SUPABASE_URL', 'https://u07-auth.synthetic.invalid');
  vi.stubEnv('NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY', 'synthetic-publishable-key');
});
afterEach(() => vi.unstubAllEnvs());

describe('U07 actual proxy staff-request return', () => {
  it('keeps the logged-out request private and carries only its canonical path into login', async () => {
    const request = new NextRequest(`https://u07.synthetic.invalid/work/vacancies/${returnId.toUpperCase()}?actor_id=foreign&store_id=foreign&next=https://foreign.synthetic.invalid`);
    const response = await updateSession(request);
    const url = new URL(response.headers.get('location')!);
    expect(response.status).toBe(307);
    expect(url.origin).toBe('https://u07.synthetic.invalid');
    expect(url.pathname).toBe('/login');
    expect(url.searchParams.getAll('next')).toEqual([returnPath]);
    expect([...url.searchParams.keys()]).toEqual(['next']);
    expect(url.href).not.toContain('foreign');
    expect(staffReturnSdk.claims).toHaveBeenCalledOnce();
    expect(response.headers.get('x-middleware-next')).toBeNull();
  });

  it('retains the request when auth configuration is absent, without constructing an SDK client', async () => {
    vi.stubEnv('NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY', '');
    const response = await updateSession(new NextRequest(`https://u07.synthetic.invalid${returnPath}`));
    const url = new URL(response.headers.get('location')!);
    expect(url.pathname).toBe('/login');
    expect(url.searchParams.get('reason')).toBe('auth_not_configured');
    expect(url.searchParams.getAll('next')).toEqual([returnPath]);
    expect(staffReturnSdk.create).not.toHaveBeenCalled();
  });

  it('preserves the staff target when claim verification errors even if untrusted claim data is present', async () => {
    staffReturnSdk.claims.mockResolvedValue({ data: { claims: { sub: returnId } }, error: { message: 'synthetic auth failure' } });
    const response = await updateSession(new NextRequest(`https://u07.synthetic.invalid${returnPath}`));
    const url = new URL(response.headers.get('location')!);
    expect(response.status).toBe(307);
    expect(url.pathname).toBe('/login');
    expect(url.searchParams.getAll('next')).toEqual([returnPath]);
    expect(response.headers.get('x-middleware-next')).toBeNull();
  });

  it.each(['/today', '/work/vacancies/not-a-uuid', `${returnPath}/other`, `${returnPath}/`, `/work/vacancies/%61${returnId.slice(1)}`])('does not turn noncanonical private pathname %s into a return target', async (path) => {
    const response = await updateSession(new NextRequest(`https://u07.synthetic.invalid${path}?next=${encodeURIComponent(returnPath)}`));
    const url = new URL(response.headers.get('location')!);
    expect(url.pathname).toBe('/login');
    expect(url.searchParams.has('next')).toBe(false);
  });

  it.each([true, false])('preserves unauthenticated API 401 JSON with no Location (configured=%s)', async (configured) => {
    if (!configured) vi.stubEnv('NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY', '');
    const response = await updateSession(new NextRequest(`https://u07.synthetic.invalid/api/vacancies/${returnId}/me?next=${encodeURIComponent(returnPath)}`));
    expect(response.status).toBe(401);
    expect(response.headers.get('location')).toBeNull();
    expect(await response.json()).toEqual({ detail: configured ? '로그인이 필요합니다.' : '인증이 구성되지 않았습니다.' });
  });

  it('preserves the actual session-refresh response and its cookies for an authenticated staff request', async () => {
    staffReturnSdk.claims.mockImplementation(async () => {
      bridge.cookies.setAll([{ name: 'synthetic-refresh', value: 'refreshed', options: { path: '/', httpOnly: true } }]);
      return { data: { claims: { sub: returnId } }, error: null };
    });
    const request = new NextRequest(`https://u07.synthetic.invalid${returnPath}`);
    const response = await updateSession(request);
    expect(response.headers.get('location')).toBeNull();
    expect(response.headers.get('x-middleware-next')).toBe('1');
    expect(response.cookies.get('synthetic-refresh')?.value).toBe('refreshed');
    expect(response.cookies.get('synthetic-refresh')?.httpOnly).toBe(true);
    expect(request.cookies.get('synthetic-refresh')?.value).toBe('refreshed');
  });

  it('keeps the existing public callback/invite bypass without creating a new public staff route', async () => {
    const response = await updateSession(new NextRequest('https://u07.synthetic.invalid/invite/u07_synthetic_invite_token_123456789'));
    expect(response.headers.get('location')).toBeNull();
    expect(staffReturnSdk.create).not.toHaveBeenCalled();
    expect(isPublicPath(returnPath)).toBe(false);
  });
});
