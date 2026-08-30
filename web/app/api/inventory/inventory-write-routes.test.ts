import { afterEach, describe, expect, it, vi } from 'vitest';

import { PUT } from './policies/[sku]/route';
import { POST } from './snapshots/route';

/**
 * 재고 쓰기 배선 (PLAN_54 C8 Phase 3).
 *
 * 🔴 이 두 문이 없어서 재고 화면은 *"발주 정책이 없습니다"* · *"스냅샷이 아직
 *    없습니다"* 를 띄우면서 **그것을 넣을 방법을 주지 않았다.** 결함이 아니라 정상
 *    안내처럼 보이는 것이 이 상태의 특징이다.
 */

vi.mock('@/lib/manager-route', () => ({
  managerProxyContext: vi.fn(async () => ({
    ok: true as const,
    accessToken: 'verified-token',
    apiUrl: 'https://api.example.com',
    timeoutMs: 5000,
  })),
}));

const STORE = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';

const POLICY = {
  storeId: STORE,
  expectedVersion: 0,
  unit: 'kg',
  targetCoverDays: 3,
  safetyStockUnits: 5,
  leadTimeDays: 2,
  packSize: 10,
  minOrderQty: 20,
  supplierId: 'sup-1',
  idempotencyKey: 'inventory-policy-0001',
};

const SNAPSHOT = {
  storeId: STORE,
  observedAt: '2026-08-23T11:00:00+09:00',
  sourceMode: 'USER_INPUT',
  sourceWatermark: '2026-08-23 수기 입력',
  idempotencyKey: 'inventory-snapshot-0001',
  lines: [
    { sku: '원두-1kg', quantity: 4, unit: 'kg', dailyUsageUnits: 6, unitCostKrw: 1000, confidence: 1 },
  ],
};

function ok() {
  return vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) =>
    new Response(JSON.stringify({ status: 'created' }), {
      status: 201,
      headers: { 'content-type': 'application/json' },
    }),
  );
}

function put(sku: string, body: unknown) {
  return PUT(
    new Request(`http://localhost/api/inventory/policies/${encodeURIComponent(sku)}`, {
      method: 'PUT',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify(body),
    }),
    { params: Promise.resolve({ sku }) },
  );
}

function post(body: unknown) {
  return POST(
    new Request('http://localhost/api/inventory/snapshots', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify(body),
    }),
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('PUT /api/inventory/policies/:sku', () => {
  it('🔴 상류를 PUT 으로, 정확한 경로로 부른다', async () => {
    const upstream = ok();
    vi.stubGlobal('fetch', upstream);

    const response = await put('원두-1kg', POLICY);

    expect(response.status).toBe(201);
    const [url, init] = upstream.mock.calls[0];
    expect(init?.method).toBe('PUT');
    // 🔒 한글 sku 가 경로에 안전하게 실린다 — 못 실으면 그 품목은 영원히 정책이 없다.
    //    ⚠️ 매장은 **본문**으로 간다(쓰기 경로는 질의 문자열을 붙이지 않는다).
    expect(String(url)).toBe(
      `https://api.example.com/v1/inventory/policies/${encodeURIComponent('원두-1kg')}`,
    );
    expect(JSON.parse(String(init?.body)).storeId).toBe(STORE);
  });

  it('🔴 첫 등록(expectedVersion 0)을 막지 않는다 — 막으면 아무도 첫 정책을 못 만든다', async () => {
    const upstream = ok();
    vi.stubGlobal('fetch', upstream);
    expect((await put('sku-1', POLICY)).status).toBe(201);
    expect(JSON.parse(String(upstream.mock.calls[0][1]?.body)).expectedVersion).toBe(0);
  });

  it('🔒 권한을 참칭하는 필드는 상류에 닿지 않는다', async () => {
    const upstream = vi.fn();
    vi.stubGlobal('fetch', upstream);
    const response = await put('sku-1', { ...POLICY, tenantId: 'attacker', role: 'owner' });
    expect(response.status).toBe(400);
    expect(upstream).not.toHaveBeenCalled();
  });

  it('🔒 묶음 수량 0 은 받지 않는다 — 0 으로 나누는 계산이 된다', async () => {
    const upstream = vi.fn();
    vi.stubGlobal('fetch', upstream);
    expect((await put('sku-1', { ...POLICY, packSize: 0 })).status).toBe(400);
    expect(upstream).not.toHaveBeenCalled();
  });

  it('🔒 경로를 깨뜨리는 sku 는 상류 전에 막는다', async () => {
    const upstream = vi.fn();
    vi.stubGlobal('fetch', upstream);
    const response = await put('a/b', POLICY);
    expect(response.status).toBe(400);
    expect(upstream).not.toHaveBeenCalled();
  });
});

describe('POST /api/inventory/snapshots', () => {
  it('🔴 상류를 정확한 경로로 부른다', async () => {
    const upstream = ok();
    vi.stubGlobal('fetch', upstream);

    const response = await post(SNAPSHOT);

    expect(response.status).toBe(201);
    const [url, init] = upstream.mock.calls[0];
    expect(init?.method).toBe('POST');
    expect(String(url)).toBe('https://api.example.com/v1/inventory/snapshots');
    // 🔒 본문이 조용히 사라지지 않는다.
    expect(JSON.parse(String(init?.body)).lines).toHaveLength(1);
  });

  it('🔒 자동 수집으로 위장한 수기 입력을 받지 않는다', async () => {
    const upstream = vi.fn();
    vi.stubGlobal('fetch', upstream);
    expect((await post({ ...SNAPSHOT, sourceMode: 'POS' })).status).toBe(400);
    expect(upstream).not.toHaveBeenCalled();
  });

  it('🔒 하루 0.5개씩 나가는 품목도 받는다 — 정수로 좁히면 그 품목이 판단에서 빠진다', async () => {
    const upstream = ok();
    vi.stubGlobal('fetch', upstream);
    const half = { ...SNAPSHOT, lines: [{ ...SNAPSHOT.lines[0], dailyUsageUnits: 0.5 }] };
    expect((await post(half)).status).toBe(201);
  });

  it('🔒 빈 줄 목록은 막는다 — 상류가 422 로 답하고 화면에는 원인이 안 보인다', async () => {
    const upstream = vi.fn();
    vi.stubGlobal('fetch', upstream);
    expect((await post({ ...SNAPSHOT, lines: [] })).status).toBe(400);
    expect(upstream).not.toHaveBeenCalled();
  });

  it('🔒 시간대 없는 시각은 막는다', async () => {
    const upstream = vi.fn();
    vi.stubGlobal('fetch', upstream);
    expect((await post({ ...SNAPSHOT, observedAt: '2026-08-23T11:00:00' })).status).toBe(400);
    expect(upstream).not.toHaveBeenCalled();
  });
});
