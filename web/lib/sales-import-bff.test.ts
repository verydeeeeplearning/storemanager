import { afterEach, describe, expect, it, vi } from 'vitest';

import { forwardSalesImport } from './sales-import-bff';

const mock = vi.hoisted(() => ({ identity: vi.fn(), proxy: vi.fn() }));
vi.mock('@/lib/auth', () => ({ getVerifiedIdentity: mock.identity }));
vi.mock('@/lib/upstream', () => ({ proxyUpstream: mock.proxy }));

const STORE = 'aaaaaaaa-1111-4111-8111-111111111111';
const DIGEST = 'a'.repeat(64);
const goodBody = { store_id: STORE, source_label: '합성-파일', content_base64: 'aGVsbG8=' };

afterEach(() => {
  vi.resetAllMocks();
  vi.unstubAllEnvs();
});

function ready() {
  vi.stubEnv('STOREOS_API_URL', 'http://127.0.0.1:8300/');
  mock.identity.mockResolvedValue({ role: 'owner', accessToken: 'verified' });
  mock.proxy.mockResolvedValue(new Response('{}', { headers: { 'content-type': 'application/json' } }));
}

function post(body: unknown, headers: Record<string, string> = {}) {
  return new Request('http://localhost/api/finance/sales-imports/preview', {
    method: 'POST',
    headers: { origin: 'http://localhost', 'content-type': 'application/json', ...headers },
    body: typeof body === 'string' ? body : JSON.stringify(body),
  });
}

const preview = { path: '/v1/finance/sales-imports/preview', method: 'POST', command: 'preview' } as const;
const confirm = { path: '/v1/finance/sales-imports', method: 'POST', command: 'confirm' } as const;

describe('매출 가져오기 BFF', () => {
  it('로그인하지 않았거나 업스트림이 없으면 전달하지 않는다', async () => {
    mock.identity.mockResolvedValue(null);
    expect((await forwardSalesImport(post(goodBody), preview)).status).toBe(401);
    vi.stubEnv('STOREOS_API_URL', '');
    mock.identity.mockResolvedValue({ role: 'owner', accessToken: 'verified' });
    expect((await forwardSalesImport(post(goodBody), preview)).status).toBe(503);
    expect(mock.proxy).not.toHaveBeenCalled();
  });

  it('허용 필드만 다시 만들어 인증 토큰과 함께 전달한다', async () => {
    ready();
    const response = await forwardSalesImport(post({ ...goodBody, source_label: ' 합성-파일 ' }), preview);
    expect(response.status).toBe(200);
    expect(response.headers.get('cache-control')).toBe('no-store');
    const [url, init] = mock.proxy.mock.calls[0];
    expect(url).toBe('http://127.0.0.1:8300/v1/finance/sales-imports/preview');
    expect(init.headers.authorization).toBe('Bearer verified');
    expect(JSON.parse(init.body)).toEqual(goodBody);
  });

  it('다른 출처, JSON이 아닌 본문, 모르는 필드, 확정에서 검증값 누락을 거절한다', async () => {
    ready();
    const foreign = await forwardSalesImport(post(goodBody, { origin: 'http://evil.example' }), preview);
    expect(foreign.status).toBe(403);
    const text = await forwardSalesImport(post(goodBody, { 'content-type': 'text/plain' }), preview);
    expect(text.status).toBe(415);
    expect((await forwardSalesImport(post({ ...goodBody, extra: 1 }), preview)).status).toBe(422);
    expect((await forwardSalesImport(post('{broken'), preview)).status).toBe(422);
    expect((await forwardSalesImport(post(goodBody), confirm)).status).toBe(422);
    expect((await forwardSalesImport(post({ ...goodBody, approval_digest: DIGEST }), confirm)).status).toBe(200);
    expect(mock.proxy).toHaveBeenCalledTimes(1);
  });

  it('과대 본문은 업스트림에 닿기 전에 거절한다', async () => {
    ready();
    const huge = post(goodBody, { 'content-length': String(10_000_000) });
    expect((await forwardSalesImport(huge, preview)).status).toBe(413);
    expect(mock.proxy).not.toHaveBeenCalled();
  });

  it('GET은 이름별로 다시 검증한 질의만 전달한다', async () => {
    ready();
    const ok = new Request(`http://localhost/api/finance/sales-imports?store_id=${STORE}&limit=20`);
    await forwardSalesImport(ok, {
      path: '/v1/finance/sales-imports',
      method: 'GET',
      query: ['store_id', 'limit'],
    });
    expect(mock.proxy.mock.calls[0][0]).toBe(
      `http://127.0.0.1:8300/v1/finance/sales-imports?store_id=${STORE}&limit=20`,
    );
    for (const bad of [
      `?store_id=x`,
      `?store_id=${STORE}&tenant_id=${STORE}`,
      `?store_id=${STORE}&store_id=${STORE}`,
      `?limit=0`,
    ]) {
      const response = await forwardSalesImport(new Request(`http://localhost/api/x${bad}`), {
        path: '/v1/finance/sales-imports',
        method: 'GET',
        query: ['store_id', 'limit'],
      });
      expect(response.status, bad).toBe(422);
    }
    expect(mock.proxy).toHaveBeenCalledTimes(1);
  });

  it('대사 기간은 날짜 형식만 통과한다', async () => {
    ready();
    const query = `?store_id=${STORE}&date_from=2026-09-01&date_to=2026-09-07`;
    await forwardSalesImport(new Request(`http://localhost/api/x${query}`), {
      path: '/v1/finance/sales-reconciliation',
      method: 'GET',
      query: ['store_id', 'date_from', 'date_to'],
    });
    expect(mock.proxy.mock.calls[0][0]).toContain('/v1/finance/sales-reconciliation?');
    const bad = await forwardSalesImport(
      new Request(`http://localhost/api/x?store_id=${STORE}&date_from=2026/09/01&date_to=2026-09-07`),
      {
        path: '/v1/finance/sales-reconciliation',
        method: 'GET',
        query: ['store_id', 'date_from', 'date_to'],
      },
    );
    expect(bad.status).toBe(422);
  });
});
