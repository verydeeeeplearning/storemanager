import { afterEach, describe, expect, it, vi } from 'vitest';

import { GET, PUT } from './route';

vi.mock('@/lib/manager-route', () => ({
  managerProxyContext: vi.fn(async () => ({
    ok: true as const, accessToken: 'verified-token', apiUrl: 'https://api.example.com', timeoutMs: 5000,
  })),
}));

describe('GET /api/schedules', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('constructs the exact bounded upstream query and drops client authority', async () => {
    const upstream = vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) => new Response(JSON.stringify({ data: { cycles: [] } }), {
      status: 200, headers: { 'content-type': 'application/json' },
    }));
    vi.stubGlobal('fetch', upstream);
    const response = await GET(new Request(
      'http://localhost/api/schedules?storeId=AAAAAAAA-AAAA-4AAA-8AAA-AAAAAAAAAAAA&dateFrom=2026-07-13&dateTo=2026-07-19&tenantId=attacker&role=owner',
    ), { params: Promise.resolve({}) });

    expect(response.status).toBe(200);
    const [url, init] = upstream.mock.calls[0];
    expect(String(url)).toBe('https://api.example.com/v1/schedules?store_id=aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa&date_from=2026-07-13&date_to=2026-07-19');
    expect(init?.headers).toEqual({ authorization: 'Bearer verified-token' });
  });

  it('rejects an over-broad range before upstream', async () => {
    const upstream = vi.fn(); vi.stubGlobal('fetch', upstream);
    const response = await GET(new Request(
      'http://localhost/api/schedules?storeId=aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa&dateFrom=2026-01-01&dateTo=2026-07-19',
    ), { params: Promise.resolve({}) });
    expect(response.status).toBe(400);
    expect(upstream).not.toHaveBeenCalled();
  });
});

describe('PUT /api/schedules/cycles/:cycleId/availability/me (PLAN_54 C6 Phase 3)', () => {
  const CYCLE = 'cccccccc-cccc-4ccc-8ccc-cccccccccccc';
  const BODY = {
    expected_version: 0,
    available_windows: [{ start_at: '2026-07-14T09:00:00+09:00', end_at: '2026-07-14T17:00:00+09:00' }],
    idempotency_key: 'availability-0001',
  };

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  function put(cycleId: string, body: unknown, parts: string[] = ['cycles', cycleId, 'availability', 'me']) {
    return PUT(
      new Request(`http://localhost/api/schedules/${parts.join('/')}`, {
        method: 'PUT',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify(body),
      }),
      { params: Promise.resolve({ operation: parts }) },
    );
  }

  it('상류를 PUT 으로, 정확한 경로로 부른다', async () => {
    const upstream = vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) => new Response(
      JSON.stringify({ version: 1 }), { status: 200, headers: { 'content-type': 'application/json' } },
    ));
    vi.stubGlobal('fetch', upstream);

    const response = await put(CYCLE, BODY);
    expect(response.status).toBe(200);
    const [url, init] = upstream.mock.calls[0];
    // 🔒 메서드가 틀리면 상류는 **405** 를 주는데 화면에는 "보내지 못했습니다" 로만 보인다.
    expect(init?.method).toBe('PUT');
    expect(String(url)).toBe(`https://api.example.com/v1/schedules/cycles/${CYCLE}/availability/me`);
  });

  it('🔒 본문 검증은 POST 와 같은 문을 지난다 — 모르는 필드는 상류에 닿지 않는다', async () => {
    const upstream = vi.fn(); vi.stubGlobal('fetch', upstream);
    // 상류가 `extra="forbid"` 라 이것은 어차피 422 다. 여기서 끊어야 원인이 남는다.
    const response = await put(CYCLE, { ...BODY, staff_id: 'someone-else' });
    expect(response.status).toBe(400);
    expect(upstream).not.toHaveBeenCalled();
  });

  it('🔒 창 하나가 이상하면 통째로 막는다 — 절반만 저장되면 근무표가 틀린다', async () => {
    const upstream = vi.fn(); vi.stubGlobal('fetch', upstream);
    const response = await put(CYCLE, {
      ...BODY,
      unavailable_windows: [{ start_at: '2026-07-14T09:00:00+09:00' }],
    });
    expect(response.status).toBe(400);
    expect(upstream).not.toHaveBeenCalled();
  });

  it('지원하지 않는 경로 모양은 상류에 닿지 않는다', async () => {
    const upstream = vi.fn(); vi.stubGlobal('fetch', upstream);
    for (const parts of [
      ['cycles', CYCLE, 'availability'],
      ['cycles', CYCLE, 'availability', 'someone-else'],
      ['drafts', CYCLE, 'availability', 'me'],
      ['cycles', 'not-a-uuid', 'availability', 'me'],
    ]) {
      const response = await put(CYCLE, BODY, parts);
      expect(response.status, parts.join('/')).toBe(404);
    }
    expect(upstream).not.toHaveBeenCalled();
  });
});
