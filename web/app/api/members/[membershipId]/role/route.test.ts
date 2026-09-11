import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { managerProxyContext } from '@/lib/manager-route';
import { POST } from './route';

vi.mock('@/lib/manager-route', () => ({
  managerProxyContext: vi.fn(async () => ({
    ok: true as const, accessToken: 'verified-token', apiUrl: 'https://api.example.test', timeoutMs: 5000,
  })),
}));

beforeEach(() => vi.mocked(managerProxyContext).mockClear());
afterEach(() => vi.unstubAllGlobals());
const ID = '22222222-2222-4222-8222-222222222222';
const draft = { expectedRole: 'staff', role: 'store_manager', reason: '관리 담당 변경' };
const context = { params: Promise.resolve({ membershipId: ID }) };

function request(body: unknown = draft, headers: Record<string, string> = {}) {
  return new Request(`https://0.0.0.0:8080/api/members/${ID}/role`, {
    method: 'POST', headers: {
      host: 'app.example.test', origin: 'https://app.example.test',
      'content-type': 'application/json', ...headers,
    }, body: JSON.stringify(body),
  });
}

describe('POST member role BFF', () => {
  it.each(['https://attacker.test', 'http://app.example.test', 'https://app.example.test:8443', 'null', ''])
  ('Origin %s와 위조 forwarded host는 인증 전에 거절한다', async (origin) => {
    const upstream = vi.fn(); vi.stubGlobal('fetch', upstream);
    const response = await POST(request(draft, { origin, 'x-forwarded-host': 'attacker.test' }), context);
    expect(response.status).toBe(403);
    expect(managerProxyContext).not.toHaveBeenCalled();
    expect(upstream).not.toHaveBeenCalled();
  });

  it('Origin이 없으면 인증 전에 거절한다', async () => {
    const incoming = request(); incoming.headers.delete('origin');
    expect((await POST(incoming, context)).status).toBe(403);
    expect(managerProxyContext).not.toHaveBeenCalled();
  });

  it.each(['text/plain', 'application/x-www-form-urlencoded', 'application/jsonp', ''])
  ('Content-Type %s는 인증 전에 거절한다', async (contentType) => {
    const response = await POST(request(draft, { 'content-type': contentType }), context);
    expect(response.status).toBe(415);
    expect(managerProxyContext).not.toHaveBeenCalled();
  });

  it.each([
    {}, { ...draft, reason: ' ' }, { ...draft, reason: 9 }, { ...draft, reason: 'x'.repeat(501) },
    { ...draft, role: 'admin' }, { ...draft, expectedRole: 'admin' },
    { ...draft, expected_role: 'staff' }, { ...draft, storeId: 'other' },
    { ...draft, tenantId: 'other' }, { ...draft, userId: 'other' }, [], null,
  ])('잘못된 입력은 인증 전에 거절한다: %j', async (body) => {
    expect((await POST(request(body), context)).status).toBe(422);
    expect(managerProxyContext).not.toHaveBeenCalled();
  });

  it('잘못된 UUID와 깨진 JSON은 인증 전에 거절한다', async () => {
    expect((await POST(request(), { params: Promise.resolve({ membershipId: '../other' }) })).status).toBe(422);
    const incoming = new Request(request(), { body: '{broken' });
    expect((await POST(incoming, context)).status).toBe(422);
    expect(managerProxyContext).not.toHaveBeenCalled();
  });

  it('내부 주소 대신 실제 Host를 확인하고 검증한 인증으로 현재 역할·새 역할·이유만 전달한다', async () => {
    const result = { status: 'ok', item: { id: ID, role: 'store_manager', status: 'active' },
      changed: true, affected_memberships: 1 };
    const upstream = vi.fn(async () => Response.json(result)); vi.stubGlobal('fetch', upstream);
    const response = await POST(request({ ...draft, reason: ' 관리 담당 변경 ' }, {
      'content-type': 'application/json; charset=utf-8', 'x-forwarded-host': 'attacker.test',
    }), context);
    expect(response.status).toBe(200);
    expect(await response.json()).toEqual(result);
    const [url, init] = upstream.mock.calls[0] as unknown as [string, RequestInit];
    expect(String(url)).toBe(`https://api.example.test/v1/control/members/${ID}/role`);
    expect(init.method).toBe('POST');
    expect(new Headers(init.headers).get('authorization')).toBe('Bearer verified-token');
    expect(JSON.parse(init.body as string)).toEqual(draft);
    expect(managerProxyContext).toHaveBeenCalledTimes(1);
  });

  it.each(['membership_role_conflict', 'membership_not_active',
    'membership_scope_change_requires_explicit_grant', 'membership_role_already_granted', 'last_tenant_owner'])
  ('알려진 충돌 %s만 안전한 코드로 보존한다', async (detail) => {
    vi.stubGlobal('fetch', async () => Response.json({ detail, private: 'private@example.test' }, { status: 409 }));
    const response = await POST(request(), context);
    expect(response.status).toBe(409);
    const body = await response.json();
    expect(body.code).toBe(detail);
    expect(body.retryable).toBe(false);
    expect(JSON.stringify(body)).not.toContain('private@example.test');
  });

  it.each([409, 403, 401, 500])('알 수 없는 오류 %s의 내부 내용은 노출하지 않는다', async (status) => {
    vi.stubGlobal('fetch', async () => Response.json({ detail: 'private@example.test' }, { status }));
    const response = await POST(request(), context);
    expect(response.status).toBe(status === 500 ? 502 : status);
    expect(await response.text()).not.toContain('private@example.test');
  });

  it('크기를 선언하지 않은 오류 스트림도 상한을 넘으면 읽기를 중단한다', async () => {
    let pulls = 0;
    const cancelled = vi.fn();
    vi.stubGlobal('fetch', async () => new Response(new ReadableStream({
      pull(controller) {
        pulls += 1;
        controller.enqueue(new TextEncoder().encode('x'.repeat(4097)));
      }, cancel: cancelled,
    }), { status: 409, headers: { 'content-type': 'application/json' } }));
    const response = await POST(request(), context);
    expect(response.status).toBe(409);
    expect((await response.json()).code).toBe('manager_upstream_409');
    expect(cancelled).toHaveBeenCalledTimes(1);
    expect(pulls).toBeLessThanOrEqual(2);
  });
});
