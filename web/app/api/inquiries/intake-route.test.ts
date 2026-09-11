import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { getVerifiedIdentity } from '@/lib/auth';
import { e2eBranch } from '@/lib/e2e-branch';
import { inquiryOutcome } from '@/lib/support-inquiry';
import { GET, POST } from './route';

vi.mock('@/lib/auth', () => ({ getVerifiedIdentity: vi.fn() }));
vi.mock('@/lib/e2e-branch', () => ({ e2eBranch: vi.fn() }));
const identity = vi.mocked(getVerifiedIdentity);
const storeId = '00000000-0000-4000-8000-000000000001';
const command = { storeId, subject: '지원 요청', message: '상태를 확인해 주세요.', idempotencyKey: 'fixture-intake-1' };
const request = () => new Request('http://localhost/api/inquiries', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(command) });

beforeEach(() => {
  vi.stubEnv('NODE_ENV', 'test'); vi.stubEnv('E2E_MOCK', '1'); vi.stubEnv('STOREOS_API_URL', '');
  vi.mocked(e2eBranch).mockResolvedValue('support:fixture');
});
afterEach(() => { vi.unstubAllEnvs(); vi.unstubAllGlobals(); });

describe('support fixture receipts match the real intake contract', () => {
  it.each([
    ['staff', 'store_manager'], ['store_manager', 'hq_admin'], ['owner', 'hq_admin'], ['hq_admin', 'platform'],
  ] as const)('returns the actual recipient and verifiable receipt for %s', async (role, target) => {
    identity.mockResolvedValue({ role, actorId: 'sender', tenantId: storeId, accessToken: 'token' });
    const response = await POST(request());
    const payload = await response.json();
    expect(response.status).toBe(201);
    expect(payload.item).toMatchObject({ to_role: target, actor_id: 'sender', store_id: storeId, idempotency_key: command.idempotencyKey });
    expect(inquiryOutcome(response.status, payload).kind).toBe(target === 'platform' ? 'unassigned' : 'sent');
    const listed = await GET(new Request(`http://localhost/api/inquiries?storeId=${storeId}`));
    expect((await listed.json()).items[0]).toMatchObject({ to_role: target, actor_id: 'sender' });
  });
  it('keeps the production proxy and original idempotency key unchanged', async () => {
    vi.stubEnv('STOREOS_API_URL', 'http://api.test');
    identity.mockResolvedValue({ role: 'staff', actorId: 'sender', tenantId: storeId, accessToken: 'token' });
    const fetcher = vi.fn().mockResolvedValue(Response.json({ item: { id: storeId, case_number: 'SUP-ABCDEF123456', to_role: 'store_manager' } }, { status: 201 }));
    vi.stubGlobal('fetch', fetcher);
    const response = await POST(request());
    expect(response.status).toBe(201);
    expect(fetcher).toHaveBeenCalledOnce();
    expect(fetcher.mock.calls[0][0]).toBe('http://api.test/v1/inquiries');
    expect(JSON.parse(fetcher.mock.calls[0][1].body)).toEqual(command);
  });
  it('never enables the synthetic receipt in production', async () => {
    vi.stubEnv('NODE_ENV', 'production');
    identity.mockResolvedValue({ role: 'owner', actorId: 'sender', tenantId: storeId, accessToken: 'token' });
    expect((await POST(request())).status).toBe(503);
  });
});
