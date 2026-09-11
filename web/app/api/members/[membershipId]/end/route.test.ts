import { afterEach, describe, expect, it, vi } from 'vitest';

import { POST } from './route';
import { managerProxyContext } from '@/lib/manager-route';

vi.mock('@/lib/manager-route', () => ({
  managerProxyContext: vi.fn(async () => ({
    ok: true as const, accessToken: 'verified-token', apiUrl: 'https://api.example.test', timeoutMs: 5000,
  })),
}));

afterEach(() => vi.unstubAllGlobals());
const ID = '22222222-2222-4222-8222-222222222222';

function request(body: unknown) {
  return new Request(`http://localhost/api/members/${ID}/end`, {
    method: 'POST', headers: { 'content-type': 'application/json', origin: 'http://localhost' }, body: JSON.stringify(body),
  });
}

describe('POST member end BFF', () => {
  it.each(['https://attacker.test', 'http://other.localhost', 'http://localhost:3100', 'null', ''])('외부 Origin %s는 인증과 쓰기 전에 거절한다', async (origin) => {
    const upstream = vi.fn(async () => Response.json({ status: 'ok' }));
    vi.stubGlobal('fetch', upstream);
    vi.mocked(managerProxyContext).mockClear();
    const incoming = request({ reason: '퇴사' });
    incoming.headers.set('origin', origin);
    const response = await POST(incoming, { params: Promise.resolve({ membershipId: ID }) });
    expect(response.status).toBe(403);
    expect(managerProxyContext).not.toHaveBeenCalled();
    expect(upstream).not.toHaveBeenCalled();
  });

  it('Origin이 없는 요청을 허용하지 않는다', async () => {
    const upstream = vi.fn(async () => Response.json({ status: 'ok' }));
    vi.stubGlobal('fetch', upstream);
    const incoming = request({ reason: '퇴사' });
    incoming.headers.delete('origin');
    const response = await POST(incoming, { params: Promise.resolve({ membershipId: ID }) });
    expect(response.status).toBe(403);
    expect(upstream).not.toHaveBeenCalled();
  });

  it.each(['text/plain', 'application/x-www-form-urlencoded', 'application/jsonp', ''])('JSON이 아닌 Content-Type %s는 쓰기 전에 거절한다', async (contentType) => {
    const upstream = vi.fn(async () => Response.json({ status: 'ok' }));
    vi.stubGlobal('fetch', upstream);
    const incoming = request({ reason: '퇴사' });
    incoming.headers.set('content-type', contentType);
    const response = await POST(incoming, { params: Promise.resolve({ membershipId: ID }) });
    expect(response.status).toBe(415);
    expect(upstream).not.toHaveBeenCalled();
  });

  it('standalone 내부 URL 대신 실제 Host와 HTTPS origin을 비교한다', async () => {
    const upstream = vi.fn(async () => Response.json({ status: 'ok' }));
    vi.stubGlobal('fetch', upstream);
    const incoming = new Request(`https://0.0.0.0:8080/api/members/${ID}/end`, {
      method: 'POST', headers: {
        host: 'app.example.test', origin: 'https://app.example.test',
        'content-type': 'application/json; charset=utf-8', 'x-forwarded-host': 'attacker.test',
      }, body: JSON.stringify({ reason: '퇴사' }),
    });
    const response = await POST(incoming, { params: Promise.resolve({ membershipId: ID }) });
    expect(response.status).toBe(200);
    expect(upstream).toHaveBeenCalledTimes(1);
  });

  it.each(['https://sibling.example.test', 'http://app.example.test', 'https://app.example.test:8443'])('다른 origin %s와 위조 forwarded host로 통과할 수 없다', async (origin) => {
    const upstream = vi.fn(async () => Response.json({ status: 'ok' }));
    vi.stubGlobal('fetch', upstream);
    const incoming = new Request(`https://0.0.0.0:8080/api/members/${ID}/end`, {
      method: 'POST', headers: {
        host: 'app.example.test', origin, 'content-type': 'application/json',
        'x-forwarded-host': new URL(origin).host, 'sec-fetch-site': 'same-site',
      }, body: JSON.stringify({ reason: '퇴사' }),
    });
    const response = await POST(incoming, { params: Promise.resolve({ membershipId: ID }) });
    expect(response.status).toBe(403);
    expect(upstream).not.toHaveBeenCalled();
  });

  it.each([
    {}, { reason: ' ' }, { reason: 7 }, { reason: 'x'.repeat(501) },
    { reason: '퇴사', tenantId: 'untrusted' }, { reason: '퇴사', role: 'owner' },
  ])('잘못된 입력을 서버로 보내지 않는다: %j', async (body) => {
    const upstream = vi.fn(); vi.stubGlobal('fetch', upstream);
    const response = await POST(request(body), { params: Promise.resolve({ membershipId: ID }) });
    expect(response.status).toBe(422);
    expect(upstream).not.toHaveBeenCalled();
  });

  it('멤버십 ID와 종료 이유만 검증된 인증으로 전달한다', async () => {
    const result = { status: 'ok', item: { id: ID, status: 'inactive' }, changed: true, affected_memberships: 1 };
    const upstream = vi.fn(async () => Response.json(result));
    vi.stubGlobal('fetch', upstream);
    const response = await POST(request({ reason: ' 퇴사 ' }), { params: Promise.resolve({ membershipId: ID }) });
    expect(response.status).toBe(200);
    expect(await response.json()).toEqual(result);
    const [url, init] = upstream.mock.calls[0] as unknown as [string, RequestInit];
    expect(String(url)).toBe(`https://api.example.test/v1/control/members/${ID}/end`);
    expect(init.method).toBe('POST');
    expect(new Headers(init.headers).get('authorization')).toBe('Bearer verified-token');
    expect(JSON.parse(init.body as string)).toEqual({ reason: '퇴사' });
    expect(managerProxyContext).toHaveBeenCalled();
  });

  it('UUID 밖의 경로를 거절한다', async () => {
    const upstream = vi.fn(); vi.stubGlobal('fetch', upstream);
    const response = await POST(request({ reason: '퇴사' }), { params: Promise.resolve({ membershipId: '../other' }) });
    expect(response.status).toBe(422);
    expect(upstream).not.toHaveBeenCalled();
  });

  it('마지막 관리자 거절 상태는 보존하고 내부 오류 본문은 노출하지 않는다', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => Response.json(
      { detail: 'last_tenant_owner', private: 'private@example.test' }, { status: 409 },
    )));
    const response = await POST(request({ reason: '퇴사' }), { params: Promise.resolve({ membershipId: ID }) });
    expect(response.status).toBe(409);
    expect(await response.text()).not.toContain('private@example.test');
  });
});
