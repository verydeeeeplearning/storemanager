import { afterEach, expect, it, vi } from 'vitest';
import { GET, POST } from '@/app/api/finance/tax-handoff/[...operation]/route';
import { TAX_DOCUMENT, TAX_STORE } from '@/test/tax-packet-fixture';

const mocks = vi.hoisted(() => ({ identity: vi.fn(), proxy: vi.fn() }));
vi.mock('@/lib/auth', () => ({ getVerifiedIdentity: mocks.identity }));
vi.mock('@/lib/upstream', () => ({ proxyUpstream: mocks.proxy }));
afterEach(() => { vi.resetAllMocks(); vi.unstubAllEnvs(); });

it('세무 원본을 일반 지식 큐 대신 세무 전용 원본 API로 전달한다', async () => {
  vi.stubEnv('STOREOS_API_URL', 'http://127.0.0.1:8300');
  mocks.identity.mockResolvedValue({ role: 'owner', accessToken: 'synthetic-verified' });
  mocks.proxy.mockResolvedValue(new Response('{}', { status: 201 }));
  const command = { storeId: TAX_STORE, filename: 'evidence.txt', contentType: 'text/plain',
    contentBase64: Buffer.from('synthetic tax original').toString('base64'), uploaderContext: '합성 세무 원본' };
  const request = new Request('http://localhost/api/finance/tax-handoff/upload', {
    method: 'POST', headers: { origin: 'http://localhost', 'content-type': 'application/json' },
    body: JSON.stringify(command),
  });
  const response = await POST(request, { params: Promise.resolve({ operation: ['upload'] }) });
  expect(response.status).toBe(201);
  expect(mocks.proxy).toHaveBeenCalledOnce();
  const [url, init] = mocks.proxy.mock.calls[0];
  expect(url).toBe('http://127.0.0.1:8300/v1/finance/tax-handoff/originals');
  expect(url).not.toContain('/v1/knowledge/');
  expect(JSON.parse(init.body)).toEqual(command);
});

it('재방문 조회와 서버 바이트 재시도를 원본과 현재 매장에 결속한다', async () => {
  vi.stubEnv('STOREOS_API_URL', 'http://127.0.0.1:8300');
  mocks.identity.mockResolvedValue({ accessToken: 'synthetic-verified' });
  mocks.proxy.mockImplementation(async () => new Response('{}'));
  const base = `http://localhost/api/finance/tax-handoff/originals/${TAX_DOCUMENT}`;
  const context = { params: Promise.resolve({ operation: ['originals', TAX_DOCUMENT] }) };
  expect((await GET(new Request(`${base}?store_id=${TAX_STORE}`), context)).status).toBe(200);
  expect(mocks.proxy.mock.calls[0][0]).toBe(`http://127.0.0.1:8300/v1/finance/tax-handoff/originals/${TAX_DOCUMENT}?store_id=${TAX_STORE}`);
  const retry = new Request(`${base}/retry`, { method: 'POST',
    headers: { origin: 'http://localhost', 'content-type': 'application/json' },
    body: JSON.stringify({ store_id: TAX_STORE }) });
  expect((await POST(retry, { params: Promise.resolve({ operation: ['originals', TAX_DOCUMENT, 'retry'] }) })).status).toBe(200);
  const [url, init] = mocks.proxy.mock.calls[1];
  expect(url).toBe(`http://127.0.0.1:8300/v1/finance/tax-handoff/originals/${TAX_DOCUMENT}/retry`);
  expect(JSON.parse(init.body)).toEqual({ store_id: TAX_STORE });
});

it.each([{ contentBase64: 'Zm9yZ2Vk' }, { original_sha256: 'c'.repeat(64) }, { storage_state: 'ready' }])(
  '재시도에서 클라이언트의 원본 교체나 보관 주장 필드를 거절한다: %j', async (extra) => {
    vi.stubEnv('STOREOS_API_URL', 'http://127.0.0.1:8300');
    mocks.identity.mockResolvedValue({ accessToken: 'synthetic-verified' });
    const request = new Request('http://localhost/api/finance/tax-handoff/originals/retry', {
      method: 'POST', headers: { origin: 'http://localhost', 'content-type': 'application/json' },
      body: JSON.stringify({ store_id: TAX_STORE, ...extra }),
    });
    const response = await POST(request, { params: Promise.resolve({ operation: ['originals', TAX_DOCUMENT, 'retry'] }) });
    expect(response.status).toBe(422); expect(mocks.proxy).not.toHaveBeenCalled();
  },
);

it.each(['', `?store_id=${TAX_STORE}&store_id=${TAX_STORE}`, `?store_id=${TAX_STORE}&raw=true`])(
  '원본 상태 조회에서 누락·중복·알 수 없는 질의를 거절한다: %s', async (query) => {
    vi.stubEnv('STOREOS_API_URL', 'http://127.0.0.1:8300');
    mocks.identity.mockResolvedValue({ accessToken: 'synthetic-verified' });
    const request = new Request(`http://localhost/api/finance/tax-handoff/originals/${TAX_DOCUMENT}${query}`);
    const response = await GET(request, { params: Promise.resolve({ operation: ['originals', TAX_DOCUMENT] }) });
    expect(response.status).toBe(422); expect(mocks.proxy).not.toHaveBeenCalled();
  },
);

it('다른 출처의 원본 보관 재시도를 거절한다', async () => {
  vi.stubEnv('STOREOS_API_URL', 'http://127.0.0.1:8300');
  mocks.identity.mockResolvedValue({ accessToken: 'synthetic-verified' });
  const request = new Request('http://localhost/api/finance/tax-handoff/originals/retry', {
    method: 'POST', headers: { origin: 'http://other.example', 'content-type': 'application/json' },
    body: JSON.stringify({ store_id: TAX_STORE }),
  });
  expect((await POST(request, { params: Promise.resolve({ operation: ['originals', TAX_DOCUMENT, 'retry'] }) })).status).toBe(403);
  expect(mocks.proxy).not.toHaveBeenCalled();
});

it('허용하지 않는 확장자와 null 파일 형식의 조합을 전달 전에 거절한다', async () => {
  vi.stubEnv('STOREOS_API_URL', 'http://127.0.0.1:8300');
  mocks.identity.mockResolvedValue({ accessToken: 'synthetic-verified' });
  mocks.proxy.mockResolvedValue(new Response('{}', { status: 201 }));
  const request = new Request('http://localhost/api/finance/tax-handoff/upload', {
    method: 'POST', headers: { origin: 'http://localhost', 'content-type': 'application/json' },
    body: JSON.stringify({ storeId: TAX_STORE, filename: 'receipt.exe', contentType: null,
      contentBase64: 'c3ludGhldGlj', uploaderContext: '합성 입력' }),
  });
  expect((await POST(request, { params: Promise.resolve({ operation: ['upload'] }) })).status).toBe(422);
  expect(mocks.proxy).not.toHaveBeenCalled();
});
