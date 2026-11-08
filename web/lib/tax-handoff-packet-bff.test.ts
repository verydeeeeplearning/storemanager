import { afterEach, describe, expect, it, vi } from 'vitest';
import * as adapter from './tax-handoff-bff';
import { POST as operationPost } from '@/app/api/finance/tax-handoff/[...operation]/route';

const mock = vi.hoisted(() => ({ identity: vi.fn(), proxy: vi.fn(), fetch: vi.fn() }));
vi.mock('@/lib/auth', () => ({ getVerifiedIdentity: mock.identity }));
vi.mock('@/lib/upstream', () => ({ proxyUpstream: mock.proxy }));
const STORE = 'aaaaaaaa-1111-4111-8111-111111111111';
const REF = 'bbbbbbbb-2222-4222-8222-222222222222';
const PATH = '/v1/finance/tax-handoff/recipients';
type Writer = (request: Request, input: { path: string; operation: string }) => Promise<Response>;
function writer(): Writer {
  const value = (adapter as unknown as { forwardTaxHandoffMutation?: Writer }).forwardTaxHandoffMutation;
  expect(value).toBeTypeOf('function');
  return value!;
}
function ready() {
  vi.stubEnv('STOREOS_API_URL', 'http://127.0.0.1:8300/');
  mock.identity.mockResolvedValue({ role: 'owner', accessToken: 'verified' });
  mock.proxy.mockResolvedValue(new Response('{}', { headers: { 'content-type': 'application/json' } }));
  vi.stubGlobal('fetch', mock.fetch);
}
function request(body: unknown, extra: Record<string, string> = {}) {
  return new Request('http://localhost/api/finance/tax-handoff/recipients', {
    method: 'POST', headers: { origin: 'http://localhost', 'content-type': 'application/json', ...extra },
    body: JSON.stringify(body),
  });
}
afterEach(() => { vi.resetAllMocks(); vi.unstubAllEnvs(); vi.unstubAllGlobals(); });

describe('불변 세무 자료의 BFF', () => {
  it('증빙 철회·복원의 실제 라우트가 판·사유만 전달한다', async () => {
    ready();
    const body = { store_id: STORE, change_ref: REF, expected_version: 0, active: false, reason: '  잘못 연결한 증빙  ' };
    const context = { params: Promise.resolve({ operation: ['evidence-links', REF, 'changes'] }) };
    const response = await operationPost(request(body), context);
    expect(response.status).toBe(200);
    expect(mock.proxy.mock.calls[0][0]).toBe(`http://127.0.0.1:8300/v1/finance/tax-handoff/evidence-links/${REF}/changes`);
    expect(JSON.parse(mock.proxy.mock.calls[0][1].body)).toEqual({ ...body, reason: '잘못 연결한 증빙' });
    expect(response.headers.get('cache-control')).toBe('no-store');
  });
  it.each([{ changed_by: 'forged' }, { changed_at: '2026-10-18T02:00:00Z' },
    { expected_version: true }, { expected_version: -1 }, { active: 'false' }, { reason: ' ' }])(
    '증빙 변경의 작성자·시각 위조와 잘못된 값을 거절한다: %j', async (values) => {
      ready();
      const body = { store_id: STORE, change_ref: REF, expected_version: 0, active: false, reason: '잘못 연결한 증빙', ...values };
      const response = await operationPost(request(body), { params: Promise.resolve({ operation: ['evidence-links', REF, 'changes'] }) });
      expect(response.status).toBe(422);
      expect(mock.proxy).not.toHaveBeenCalled();
    });
  it('로그인과 설정을 확인하고 허용한 입력만 인증 토큰과 함께 전달한다', async () => {
    ready();
    const body = { store_id: STORE, recipient_ref: REF, display_name: '세무 담당자' };
    const response = await writer()(request(body), { path: PATH, operation: 'recipient' });
    expect(response.status).toBe(200);
    expect(response.headers.get('cache-control')).toBe('no-store');
    const [url, init] = mock.proxy.mock.calls[0];
    expect(url).toBe('http://127.0.0.1:8300/v1/finance/tax-handoff/recipients');
    expect(init.method).toBe('POST');
    expect(init.headers.authorization).toBe('Bearer verified');
    expect(JSON.parse(init.body)).toEqual(body);
    mock.identity.mockResolvedValue(null);
    expect((await writer()(request(body), { path: PATH, operation: 'recipient' })).status).toBe(401);
    expect(mock.proxy).toHaveBeenCalledTimes(1);
  });

  it('작성자·테넌트·기한·검토 완료 위조와 모르는 필드는 업스트림 전에 거절한다', async () => {
    ready();
    const body = { store_id: STORE, recipient_ref: REF, display_name: '세무 담당자' };
    for (const key of ['actor_id', 'tenant_id', 'expires_at', 'professional_review_done', 'extra']) {
      const response = await writer()(request({ ...body, [key]: 'forged' }), { path: PATH, operation: 'recipient' });
      expect(response.status, key).toBe(422);
    }
    expect(mock.proxy).not.toHaveBeenCalled();
  });

  it('다른 origin·잘못된 본문 형식·큰 본문·질의를 거절한다', async () => {
    ready();
    const body = { store_id: STORE, recipient_ref: REF, display_name: '세무 담당자' };
    expect((await writer()(request(body, { origin: 'http://other.test' }), { path: PATH, operation: 'recipient' })).status).toBe(403);
    expect((await writer()(request(body, { 'content-type': 'text/plain' }), { path: PATH, operation: 'recipient' })).status).toBe(415);
    expect((await writer()(request(body, { 'content-length': '100000' }), { path: PATH, operation: 'recipient' })).status).toBe(413);
    const withQuery = new Request('http://localhost/x?tenant_id=forged', request(body));
    expect((await writer()(withQuery, { path: PATH, operation: 'recipient' })).status).toBe(422);
    expect(mock.proxy).not.toHaveBeenCalled();
  });

  it('필요 증빙 정책과 점주 전달 보고의 값 범위를 검증한다', async () => {
    ready();
    const policy = { store_id: STORE, policy_ref: REF, period_start: '2026-09-01', period_end: '2026-09-30', required_kinds: ['sales'], approval_valid_for_seconds: 86400 };
    const input = { path: '/v1/finance/tax-handoff/evidence-policies', operation: 'policy' };
    for (const change of [{ approval_valid_for_seconds: true }, { required_kinds: ['sales', 'sales'] }, { required_kinds: ['x'.repeat(65)] }]) {
      expect((await writer()(request({ ...policy, ...change }), input)).status).toBe(422);
    }
    expect((await writer()(request(policy), input)).status).toBe(200);
    const report = { store_id: STORE, report_ref: REF, approval_ref: REF, expected_fingerprint: 'a'.repeat(64), handed_over_at: '2026-10-18T03:00:00Z' };
    const handover = { path: `/v1/finance/tax-handoff/packets/${REF}/owner-handover-reports`, operation: 'report' };
    expect((await writer()(request({ ...report, handed_over_at: '2026-10-18T03:00' }), handover)).status).toBe(422);
    expect((await writer()(request(report), handover)).status).toBe(200);
  });

  it('수신자 철회는 매장 질의만 전달하며 임의 본문을 보내지 않는다', async () => {
    ready();
    const response = await writer()(request({ store_id: STORE }), {
      path: `/v1/finance/tax-handoff/recipients/${REF}/revoke`, operation: 'revoke',
    });
    expect(response.status).toBe(200);
    const [url, init] = mock.proxy.mock.calls[0];
    expect(url).toBe(`http://127.0.0.1:8300/v1/finance/tax-handoff/recipients/${REF}/revoke?store_id=${STORE}`);
    expect(init.body).toBeUndefined();
  });

  it('API가 허용한 한글 증빙 종류 128개를 바이트로 잘라 거절하지 않는다', async () => {
    ready();
    const body = { store_id: STORE, policy_ref: REF, period_start: '2026-09-01', period_end: '2026-09-30',
      required_kinds: Array.from({ length: 128 }, (_, i) => String(i).padStart(3, '0') + '항'.repeat(61)),
      approval_valid_for_seconds: 86400 };
    expect(Buffer.byteLength(JSON.stringify(body), 'utf8')).toBeGreaterThan(16 * 1024);
    const response = await writer()(request(body), { path: '/v1/finance/tax-handoff/evidence-policies', operation: 'policy' });
    expect(response.status).toBe(200);
    expect(JSON.parse(mock.proxy.mock.calls[0][1].body).required_kinds).toEqual(body.required_kinds);
  });

  it('저장한 ZIP의 바이트·파일 해시·승인 결속 헤더를 보존한다', async () => {
    ready();
    const bytes = new Uint8Array([0x50, 0x4b, 0x03, 0x04]);
    mock.fetch.mockResolvedValue(new Response(bytes, { headers: { 'content-type': 'application/zip', 'x-content-sha256': 'a'.repeat(64), 'x-packet-fingerprint': 'b'.repeat(64) } }));
    const input = { path: `/v1/finance/tax-handoff/packets/${REF}/file`, query: 'store', binary: true } as const;
    const response = await adapter.forwardTaxHandoff(new Request(`http://localhost/x?store_id=${STORE}`), input);
    expect(response.status).toBe(200);
    expect(new Uint8Array(await response.arrayBuffer())).toEqual(bytes);
    expect(response.headers.get('x-packet-fingerprint')).toBe('b'.repeat(64));
    expect(response.headers.get('x-content-sha256')).toBe('a'.repeat(64));
  });
});
