import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { getVerifiedIdentity } from '@/lib/auth';
import { GET, POST } from './route';

vi.mock('@/lib/auth', () => ({ getVerifiedIdentity: vi.fn() }));
vi.mock('server-only', () => ({}));
const identity = vi.mocked(getVerifiedIdentity);
const vacancyId = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const actorId = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const context = (operation: string[]) => ({ params: Promise.resolve({ operation }) });
const read = (parts: string[], query = '') => GET(
  new Request(`http://next.local/api/vacancies/${parts.join('/')}${query}`), context(parts),
);
const write = (parts: string[], body: unknown) => POST(new Request(
  `http://next.local/api/vacancies/${parts.join('/')}`, {
    method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body),
  },
), context(parts));
const upstream = (status = 201) => vi.fn().mockResolvedValue(new Response(
  JSON.stringify({ artifact_id: vacancyId, status: 'recorded' }), {
    status, headers: { 'content-type': 'application/json' },
  },
));
const commands = [
  { operation: 'responses', body: { response: 'unavailable', idempotency_key: 'reply-1' } },
  { operation: 'withdrawals', body: { reason: '가능 시간을 정정합니다.', idempotency_key: 'withdraw-1' } },
  { operation: 'objections', body: { reason: '대상 시간이 다릅니다.', evidence_refs: ['schedule:current:1'], idempotency_key: 'objection-1' } },
] as const;

beforeEach(() => {
  vi.stubEnv('STOREOS_API_URL', 'http://backend.test');
  identity.mockResolvedValue({ actorId, tenantId: vacancyId, role: 'staff', accessToken: 'staff-token' });
});
afterEach(() => { vi.unstubAllGlobals(); vi.unstubAllEnvs(); vi.clearAllMocks(); });

describe('vacancy self response BFF (PLAN68 U08)', () => {
  it('reads the current staff request using only verified identity', async () => {
    const fetch = upstream(200); vi.stubGlobal('fetch', fetch);
    const response = await read([vacancyId, 'me']);
    expect(response.status).toBe(200);
    expect(response.headers.get('cache-control')).toBe('no-store');
    expect(String(fetch.mock.calls[0][0])).toBe(`http://backend.test/v1/vacancies/${vacancyId}/me`);
    expect(fetch.mock.calls[0][1].headers).toEqual({ authorization: 'Bearer staff-token' });
  });

  it.each(commands)('forwards $operation to the existing /me handler with the exact idempotent body', async ({ operation, body }) => {
    const fetch = upstream(); vi.stubGlobal('fetch', fetch);
    const response = await write([vacancyId, operation, 'me'], body);
    expect(response.status).toBe(201);
    expect(response.headers.get('cache-control')).toBe('no-store');
    expect(fetch).toHaveBeenCalledOnce();
    expect(String(fetch.mock.calls[0][0])).toBe(`http://backend.test/v1/vacancies/${vacancyId}/${operation}/me`);
    expect(fetch.mock.calls[0][1].method).toBe('POST');
    expect(fetch.mock.calls[0][1].headers.authorization).toBe('Bearer staff-token');
    expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual(body);
  });

  it.each([undefined, null, '', '확인하고 있습니다.'])('allows an optional response note (%s); unavailable does not require a reason', async (note) => {
    const fetch = upstream(); vi.stubGlobal('fetch', fetch);
    const body = { response: 'unavailable', idempotency_key: 'reply-1', ...(note === undefined ? {} : { note }) };
    expect((await write([vacancyId, 'responses', 'me'], body)).status).toBe(201);
    expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual(body);
  });

  it.each(['available', 'question'])('preserves the backend response value %s without interpreting it as schedule confirmation', async (response) => {
    const fetch = upstream(); vi.stubGlobal('fetch', fetch);
    const body = { response, idempotency_key: 'reply-1' };
    expect((await write([vacancyId, 'responses', 'me'], body)).status).toBe(201);
    expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual(body);
  });

  it.each(commands)('refuses caller authority fields for $operation before transport', async ({ operation, body }) => {
    const fetch = vi.fn(); vi.stubGlobal('fetch', fetch);
    for (const field of ['actor_id', 'staff_id', 'tenant_id', 'role']) {
      expect((await write([vacancyId, operation, 'me'], { ...body, [field]: actorId })).status).toBe(400);
    }
    expect(fetch).not.toHaveBeenCalled();
  });

  it.each(commands)('requires the existing body idempotency key for $operation', async ({ operation, body }) => {
    const fetch = vi.fn(); vi.stubGlobal('fetch', fetch);
    const { idempotency_key: _key, ...missingKey } = body;
    expect((await write([vacancyId, operation, 'me'], missingKey)).status).toBe(400);
    expect(fetch).not.toHaveBeenCalled();
  });

  it.each([
    ['responses', { response: 'confirmed', idempotency_key: 'reply-1' }],
    ['responses', { response: 'unavailable', note: 1, idempotency_key: 'reply-1' }],
    ['responses', { response: 'unavailable', note: 'x'.repeat(501), idempotency_key: 'reply-1' }],
    ['responses', { response: 'unavailable', idempotency_key: '' }],
    ['withdrawals', { reason: '', idempotency_key: 'withdraw-1' }],
    ['withdrawals', { reason: 'x'.repeat(501), idempotency_key: 'withdraw-1' }],
    ['objections', { reason: '', idempotency_key: 'objection-1' }],
    ['objections', { reason: 'x'.repeat(1001), idempotency_key: 'objection-1' }],
    ['objections', { reason: '시간 정정', evidence_refs: Array(21).fill('schedule:1'), idempotency_key: 'objection-1' }],
  ])('refuses an invalid %s body before transport', async (operation, body) => {
    const fetch = vi.fn(); vi.stubGlobal('fetch', fetch);
    expect((await write([vacancyId, operation as string, 'me'], body)).status).toBe(400);
    expect(fetch).not.toHaveBeenCalled();
  });

  it.each([401, 403, 409, 410, 422])('preserves backend status %s and does not report a saved response', async (status) => {
    const fetch = upstream(status); vi.stubGlobal('fetch', fetch);
    const response = await write([vacancyId, 'responses', 'me'], commands[0].body);
    expect(response.status).toBe(status);
    expect(response.headers.get('cache-control')).toBe('no-store');
    expect((await response.json()).code).toBe(`manager_upstream_${status}`);
    expect(fetch).toHaveBeenCalledOnce();
  });

  it('rejects paths or queries that try to select a different staff member', async () => {
    const fetch = vi.fn(); vi.stubGlobal('fetch', fetch);
    expect((await read([vacancyId, 'me'], `?staff_id=${actorId}`)).status).toBe(400);
    for (const parts of [
      [vacancyId, actorId], [vacancyId, 'responses', actorId],
      ['not-a-uuid', 'responses', 'me'], [vacancyId, 'responses', 'me', 'extra'],
    ]) {
      expect((await write(parts, commands[0].body)).status).toBe(404);
    }
    expect(fetch).not.toHaveBeenCalled();
  });

  it('requires a verified session and returns a configuration failure without fixture fallback', async () => {
    const fetch = vi.fn(); vi.stubGlobal('fetch', fetch);
    identity.mockResolvedValue(null);
    expect((await read([vacancyId, 'me'])).status).toBe(401);
    expect((await write([vacancyId, 'responses', 'me'], commands[0].body)).status).toBe(401);
    identity.mockResolvedValue({ actorId, tenantId: vacancyId, role: 'staff', accessToken: 'staff-token' });
    vi.stubEnv('STOREOS_API_URL', ''); vi.stubEnv('E2E_MOCK', '1');
    expect((await write([vacancyId, 'responses', 'me'], commands[0].body)).status).toBe(503);
    expect(fetch).not.toHaveBeenCalled();
  });
});

describe('PLAN68 owner fairness review uses the existing capability API', () => {
  const body = { objection_id: actorId, outcome: 'adjustment_required', reason: '배정 시간을 다시 검토합니다.', idempotency_key: 'owner-review-1' };
  beforeEach(() => { identity.mockResolvedValue({ actorId, tenantId: vacancyId, role: 'owner', accessToken: 'owner-token' }); });

  it('reads only the shared current-request projection and rejects caller scope overrides', async () => {
    const fetch = upstream(200); vi.stubGlobal('fetch', fetch);
    const response = await read([vacancyId, 'fairness-reviews']);
    expect(response.status).toBe(200);
    expect(response.headers.get('cache-control')).toBe('no-store');
    expect(String(fetch.mock.calls[0][0])).toBe(`http://backend.test/v1/vacancies/${vacancyId}/fairness-reviews`);
    expect(fetch.mock.calls[0][1].headers.authorization).toBe('Bearer owner-token');
    fetch.mockClear();
    expect((await read([vacancyId, 'fairness-reviews'], '?staff_id=foreign')).status).toBe(400);
    expect(fetch).not.toHaveBeenCalled();
  });

  it('forwards the exact typed human decision and verified session without creating a new review endpoint', async () => {
    const fetch = upstream(); vi.stubGlobal('fetch', fetch);
    const response = await write([vacancyId, 'fairness-reviews'], body);
    expect(response.status).toBe(201);
    expect(response.headers.get('cache-control')).toBe('no-store');
    expect(fetch).toHaveBeenCalledOnce();
    expect(String(fetch.mock.calls[0][0])).toBe(`http://backend.test/v1/vacancies/${vacancyId}/fairness-reviews`);
    expect(fetch.mock.calls[0][1].headers.authorization).toBe('Bearer owner-token');
    expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual(body);
  });

  it.each([
    { outcome: 'confirmed' }, { outcome: ['adjustment_required'] }, { objection_id: 'not-an-id' },
    { reason: '' }, { reason: 'a'.repeat(1001) }, { actor_id: actorId }, { staff_id: actorId }, { idempotency_key: '' },
  ])('rejects malformed or caller-authority input %j before upstream transport', async (delta) => {
    const fetch = vi.fn(); vi.stubGlobal('fetch', fetch);
    expect((await write([vacancyId, 'fairness-reviews'], { ...body, ...delta })).status).toBe(400);
    expect(fetch).not.toHaveBeenCalled();
  });

  it.each([403, 409])('preserves upstream %s without converting it into a successful review', async (status) => {
    const fetch = upstream(status); vi.stubGlobal('fetch', fetch);
    expect((await write([vacancyId, 'fairness-reviews'], body)).status).toBe(status);
  });

  it('does not accept query overrides on an exact owner review', async () => {
    const fetch = vi.fn(); vi.stubGlobal('fetch', fetch);
    const request = new Request(`http://next.local/api/vacancies/${vacancyId}/fairness-reviews?staff_id=foreign`, {
      method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body),
    });
    expect((await POST(request, context([vacancyId, 'fairness-reviews']))).status).toBe(400);
    expect(fetch).not.toHaveBeenCalled();
  });
});


describe('partial response and minimal owner coordination BFF', () => {
  const window = { start_at: '2026-10-05T18:00:00+09:00', end_at: '2026-10-05T21:00:00+09:00' };
  it('forwards only the exact partial times and existing response key', async () => {
    const fetch = upstream(); vi.stubGlobal('fetch', fetch);
    const body = { response: 'partially_available', available_windows: [window], idempotency_key: 'partial-1' };
    expect((await write([vacancyId, 'responses', 'me'], body)).status).toBe(201);
    expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual(body);
  });
  it.each(['available', 'unavailable', 'question'])('refuses partial times attached to %s', async (response) => {
    const fetch = upstream(); vi.stubGlobal('fetch', fetch);
    expect((await write([vacancyId, 'responses', 'me'], { response, available_windows: [window], idempotency_key: 'partial-1' })).status).toBe(400);
    expect(fetch).not.toHaveBeenCalled();
  });
  it('reads scoped coordination for the verified owner without widening staff access', async () => {
    identity.mockResolvedValue({ actorId, tenantId: vacancyId, role: 'owner', accessToken: 'owner-token' });
    const fetch = upstream(200); vi.stubGlobal('fetch', fetch);
    expect((await read([vacancyId, 'coordination'])).status).toBe(200);
    expect(String(fetch.mock.calls[0][0])).toBe(`http://backend.test/v1/vacancies/${vacancyId}/coordination`);
    expect((await read([vacancyId, 'coordination'], '?staff_id=foreign')).status).toBe(400);
    expect(fetch).toHaveBeenCalledOnce();
  });
  it('denies a staff coordination read before forwarding', async () => {
    const fetch = upstream(200); vi.stubGlobal('fetch', fetch);
    expect((await read([vacancyId, 'coordination'])).status).toBe(403); expect(fetch).not.toHaveBeenCalled();
  });
});

describe('approved APP contact preparation BFF', () => {
  const body = { case_id: vacancyId, recipient_ids: [actorId], message: '근무 가능 시간을 응답해 주세요.',
    window_start: '2026-10-06T08:00:00.000001+09:00', window_end: '2026-10-06T12:00:00+09:00',
    followup_count: 1, followup_at: '2026-10-06T08:00:00.000002+09:00', idempotency_key: 'contact:owned-preparation' };
  const asOwner = () => identity.mockResolvedValue({ actorId, tenantId: vacancyId, role: 'owner', accessToken: 'owner-token' });
  it('forwards only the exact reviewed body and verified human token without rounding its times', async () => {
    asOwner(); const fetch = upstream(); vi.stubGlobal('fetch', fetch);
    expect((await write([vacancyId, 'contact-preparations'], body)).status).toBe(201);
    expect(String(fetch.mock.calls[0][0])).toBe(`http://backend.test/v1/vacancies/${vacancyId}/contact-preparations`);
    expect(fetch.mock.calls[0][1].headers.authorization).toBe('Bearer owner-token');
    expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual(body);
  });
  it('refuses a staff sender before transport', async () => {
    const fetch = vi.fn(); vi.stubGlobal('fetch', fetch);
    expect((await write([vacancyId, 'contact-preparations'], body)).status).toBe(403);
    expect(fetch).not.toHaveBeenCalled();
  });
  it.each([{ sender: { kind: 'human', principal_id: actorId } }, { actor_id: actorId }, { tenant_id: vacancyId },
    { recipient_ids: [actorId, actorId] }, { recipient_ids: [] }, { recipient_ids: Array(11).fill(actorId) },
    { followup_at: null }, { followup_count: 0 }, { window_start: '2026-10-06T08:00:00' }])('refuses changed authority or invalid bounds %j', async (changed) => {
    asOwner(); const fetch = vi.fn(); vi.stubGlobal('fetch', fetch);
    expect((await write([vacancyId, 'contact-preparations'], { ...body, ...changed })).status).toBe(400);
    expect(fetch).not.toHaveBeenCalled();
  });
});
