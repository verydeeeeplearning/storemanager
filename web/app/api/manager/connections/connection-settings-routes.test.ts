import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('@/lib/manager-route', () => ({ managerProxyContext: vi.fn() }));
import { managerProxyContext } from '@/lib/manager-route';
import { POST as add } from './route';
import { PATCH as edit } from './[connector]/[connectionId]/route';
import { POST as revoke } from './[connector]/[connectionId]/revoke/route';

/**
 * 연결 설정 BFF (P71-F049 L2).
 *
 * 🔒 검증은 상류를 부르기 전에 끝난다. 잘못된 본문, 알 수 없는 키(자격 증명), 조작된 경로 조각은
 *    fetch 를 한 번도 부르지 못한다. 상류의 거절 이유는 고정 어휘만 화면에 닿는다.
 */

const STORE = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const ID = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const context = { params: Promise.resolve({ connector: 'pos', connectionId: ID }) };
const ADD = {
  store_id: STORE,
  connector: 'pos',
  provider: 'tossplace',
  external_ref: 'M-1',
  consent_acknowledged: true,
};

beforeEach(() =>
  vi.mocked(managerProxyContext).mockResolvedValue({
    ok: true,
    accessToken: 'verified-token',
    apiUrl: 'https://api.example.com',
    timeoutMs: 5000,
  }),
);
afterEach(() => {
  vi.unstubAllGlobals();
  vi.mocked(managerProxyContext).mockReset();
});

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
const request = (method: string, body: unknown, url = 'http://web.test/api/manager/connections') =>
  new Request(url, {
    method,
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify(body),
  });

describe('연결 추가 BFF', () => {
  it('검증된 본문을 세션 토큰과 함께 상류 경로로 보낸다', async () => {
    const fetch = vi.fn(async (_url: RequestInfo | URL, _init?: RequestInit) => json(201, { outcome: 'created', status: 'pending' }));
    vi.stubGlobal('fetch', fetch);

    const response = await add(request('POST', ADD));

    expect(response.status).toBe(201);
    expect(String(fetch.mock.calls[0][0])).toBe('https://api.example.com/v1/manager/connections');
    const init = fetch.mock.calls[0][1] as RequestInit;
    expect(init.method).toBe('POST');
    expect(new Headers(init.headers).get('Authorization')).toBe('Bearer verified-token');
    expect(JSON.parse(String(init.body))).toEqual(ADD);
  });

  it.each([
    { ...ADD, credential: 'sk-live-1' },
    { ...ADD, access_token: 't' },
    { ...ADD, credential_ref: 'cred://x' },
    { ...ADD, tenant_id: STORE },
    { ...ADD, consent_acknowledged: false },
    { ...ADD, provider: 'google' },
    { ...ADD, store_id: 'x' },
  ])('거절한 본문 %j 은 상류를 부르지 않는다', async (body) => {
    const fetch = vi.fn();
    vi.stubGlobal('fetch', fetch);

    const response = await add(request('POST', body));

    expect(response.status).toBe(400);
    expect(fetch).not.toHaveBeenCalled();
  });

  it('쿼리 문자열이 붙은 요청과 JSON 이 아닌 본문은 거절한다', async () => {
    const fetch = vi.fn();
    vi.stubGlobal('fetch', fetch);

    expect((await add(request('POST', ADD, 'http://web.test/api/manager/connections?tenant_id=x'))).status).toBe(400);
    const broken = new Request('http://web.test/api/manager/connections', {
      method: 'POST',
      body: '{not json',
    });
    expect((await add(broken)).status).toBe(400);
    expect(fetch).not.toHaveBeenCalled();
  });

  it('중복 거절은 고정 이유 코드만 화면에 전하고 상류의 다른 글은 버린다', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => json(409, { detail: 'connection_already_exists', note: 'PRIVATE' })),
    );

    const response = await add(request('POST', ADD));
    const body = await response.json();

    expect(response.status).toBe(409);
    expect(body.detail).toBe('connection_already_exists');
    expect(JSON.stringify(body)).not.toContain('PRIVATE');
  });

  it('허용 목록에 없는 상류 이유는 detail 로 새지 않는다', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => json(409, { detail: 'internal_sql_state_23505' })));

    const body = await (await add(request('POST', ADD))).json();

    expect(body.detail).toBeUndefined();
  });
});

describe('연결 수정 BFF', () => {
  it('외부 번호만 PATCH 로 보낸다', async () => {
    const fetch = vi.fn(async (_url: RequestInfo | URL, _init?: RequestInit) => json(200, { outcome: 'updated' }));
    vi.stubGlobal('fetch', fetch);

    await edit(request('PATCH', { external_ref: 'M-2' }), context);

    expect(String(fetch.mock.calls[0][0])).toBe(
      `https://api.example.com/v1/manager/connections/pos/${ID}`,
    );
    const init = fetch.mock.calls[0][1] as RequestInit;
    expect(init.method).toBe('PATCH');
    expect(JSON.parse(String(init.body))).toEqual({ external_ref: 'M-2' });
  });

  it.each([
    [{ external_ref: 'M-2', status: 'active' }, context],
    [{}, context],
    [{ external_ref: 'M-2' }, { params: Promise.resolve({ connector: 'pos', connectionId: '../cases' }) }],
    [{ external_ref: 'M-2' }, { params: Promise.resolve({ connector: 'sms', connectionId: ID }) }],
  ])('잘못된 요청 %j 은 상류를 부르지 않는다', async (body, ctx) => {
    const fetch = vi.fn();
    vi.stubGlobal('fetch', fetch);

    expect((await edit(request('PATCH', body), ctx)).status).toBe(400);
    expect(fetch).not.toHaveBeenCalled();
  });
});

describe('연결 해제 BFF', () => {
  it('확인 값이 있으면 해제 경로로 보낸다', async () => {
    const fetch = vi.fn(async (_url: RequestInfo | URL, _init?: RequestInit) => json(200, { outcome: 'revoked' }));
    vi.stubGlobal('fetch', fetch);

    await revoke(request('POST', { confirmed: true }), context);

    expect(String(fetch.mock.calls[0][0])).toBe(
      `https://api.example.com/v1/manager/connections/pos/${ID}/revoke`,
    );
    expect(JSON.parse(String((fetch.mock.calls[0][1] as RequestInit).body))).toEqual({
      confirmed: true,
    });
  });

  it.each([{}, { confirmed: false }, { confirmed: true, reason: 'x' }])(
    '확인이 없거나 다른 칸이 붙은 본문 %j 은 거절한다',
    async (body) => {
      const fetch = vi.fn();
      vi.stubGlobal('fetch', fetch);

      expect((await revoke(request('POST', body), context)).status).toBe(400);
      expect(fetch).not.toHaveBeenCalled();
    },
  );

  it('로그인 컨텍스트가 없으면 상류를 부르지 않는다', async () => {
    vi.mocked(managerProxyContext).mockResolvedValue({
      ok: false,
      response: new Response('{}', { status: 401 }) as never,
    });
    const fetch = vi.fn();
    vi.stubGlobal('fetch', fetch);

    expect((await revoke(request('POST', { confirmed: true }), context)).status).toBe(401);
    expect(fetch).not.toHaveBeenCalled();
  });
});
