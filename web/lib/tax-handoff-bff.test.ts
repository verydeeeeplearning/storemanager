import { afterEach, describe, expect, it, vi } from 'vitest';

import { forwardTaxHandoff } from './tax-handoff-bff';

const mock = vi.hoisted(() => ({ identity: vi.fn(), proxy: vi.fn(), fetch: vi.fn() }));
vi.mock('@/lib/auth', () => ({ getVerifiedIdentity: mock.identity }));
vi.mock('@/lib/upstream', () => ({ proxyUpstream: mock.proxy }));

const STORE = 'aaaaaaaa-1111-4111-8111-111111111111';
const QUERY = `store_id=${STORE}&period_start=2026-09-01&period_end=2026-09-30`;

afterEach(() => {
  vi.resetAllMocks();
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

function ready() {
  vi.stubEnv('STOREOS_API_URL', 'http://127.0.0.1:8300/');
  mock.identity.mockResolvedValue({ role: 'owner', accessToken: 'verified' });
  mock.proxy.mockResolvedValue(new Response('{}', { headers: { 'content-type': 'application/json' } }));
  vi.stubGlobal('fetch', mock.fetch);
}

const preview = { path: '/v1/finance/tax-handoff' } as const;
const file = { path: '/v1/finance/tax-handoff/file', binary: true } as const;

describe('세무 전달 파일 BFF', () => {
  it('로그인하지 않았거나 업스트림이 없으면 전달하지 않는다', async () => {
    mock.identity.mockResolvedValue(null);
    expect((await forwardTaxHandoff(new Request(`http://localhost/x?${QUERY}`), preview)).status).toBe(401);
    vi.stubEnv('STOREOS_API_URL', '');
    mock.identity.mockResolvedValue({ role: 'owner', accessToken: 'verified' });
    expect((await forwardTaxHandoff(new Request(`http://localhost/x?${QUERY}`), preview)).status).toBe(503);
    expect(mock.proxy).not.toHaveBeenCalled();
  });

  it('질의를 이름별로 다시 검증하고 인증 토큰과 함께 전달한다', async () => {
    ready();
    const response = await forwardTaxHandoff(new Request(`http://localhost/x?${QUERY}`), preview);
    expect(response.status).toBe(200);
    expect(response.headers.get('cache-control')).toBe('no-store');
    const [url, init] = mock.proxy.mock.calls[0];
    expect(url).toBe(`http://127.0.0.1:8300/v1/finance/tax-handoff?${QUERY}`);
    expect(init.headers.authorization).toBe('Bearer verified');
    expect(init.method).toBe('GET');
  });

  it('모르는 질의, 중복 질의, 형식이 틀린 값은 업스트림에 닿기 전에 거절한다', async () => {
    ready();
    const bad = [
      `${QUERY}&extra=1`,
      `${QUERY}&store_id=${STORE}`,
      `store_id=not-a-uuid&period_start=2026-09-01&period_end=2026-09-30`,
      `store_id=${STORE}&period_start=2026-9-1&period_end=2026-09-30`,
      `store_id=${STORE}&period_start=2026-09-01`,
    ];
    for (const query of bad) {
      const response = await forwardTaxHandoff(new Request(`http://localhost/x?${query}`), preview);
      expect(response.status, query).toBe(422);
    }
    expect(mock.proxy).not.toHaveBeenCalled();
  });

  it('파일은 바이트 그대로 돌려주고 BOM과 해시 머리글을 지킨다', async () => {
    ready();
    const bytes = new Uint8Array([0xef, 0xbb, 0xbf, 0x41, 0x0d, 0x0a]);
    mock.fetch.mockResolvedValue(
      new Response(bytes, {
        status: 200,
        headers: {
          'content-type': 'text/csv; charset=utf-8',
          'content-disposition': 'attachment; filename="tax-handoff-2026-09-01_2026-09-30.csv"',
          'x-content-sha256': 'a'.repeat(64),
        },
      }),
    );
    const response = await forwardTaxHandoff(new Request(`http://localhost/x?${QUERY}`), file);
    expect(response.status).toBe(200);
    expect(new Uint8Array(await response.arrayBuffer())).toEqual(bytes);
    expect(response.headers.get('content-type')).toContain('text/csv');
    expect(response.headers.get('content-disposition')).toContain('attachment');
    expect(response.headers.get('x-content-sha256')).toBe('a'.repeat(64));
    expect(response.headers.get('cache-control')).toBe('no-store');
    expect(mock.proxy).not.toHaveBeenCalled();
  });

  it('파일 요청의 업스트림 오류는 본문을 새로 쓰지 않고 상태만 돌려준다', async () => {
    ready();
    mock.fetch.mockResolvedValue(new Response('{"detail":"forbidden"}', { status: 403 }));
    const response = await forwardTaxHandoff(new Request(`http://localhost/x?${QUERY}`), file);
    expect(response.status).toBe(403);
    expect(response.headers.get('content-type')).toContain('application/json');
    mock.fetch.mockRejectedValue(new Error('down'));
    expect((await forwardTaxHandoff(new Request(`http://localhost/x?${QUERY}`), file)).status).toBe(502);
  });
});
