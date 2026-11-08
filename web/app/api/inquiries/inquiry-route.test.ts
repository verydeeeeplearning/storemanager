import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { getVerifiedIdentity } from '@/lib/auth';

import { POST as mutate } from './[caseId]/[action]/route';
import { GET as detail } from './[caseId]/route';

vi.mock('@/lib/auth', () => ({ getVerifiedIdentity: vi.fn() }));

const identity = vi.mocked(getVerifiedIdentity);
const caseNumber = 'SUP-ABCDEF123456';
const storeId = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';

function request(url: string, init?: RequestInit): Request {
  return new Request(`http://localhost${url}`, init);
}

describe('support inquiry BFF lifecycle routes', () => {
  beforeEach(() => {
    identity.mockResolvedValue({ accessToken: 'verified-token' } as Awaited<ReturnType<typeof getVerifiedIdentity>>);
    vi.stubEnv('STOREOS_API_URL', 'https://api.example.test');
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.unstubAllEnvs();
  });

  it('forwards a case-number detail request with store scope', async () => {
    const upstream = vi.fn(async () => Response.json({ status: 'ok', item: { id: caseNumber } }));
    vi.stubGlobal('fetch', upstream);
    const response = await detail(
      request(`/api/inquiries/${caseNumber}?storeId=${storeId}`),
      { params: Promise.resolve({ caseId: caseNumber }) },
    );
    expect(response.status).toBe(200);
    const [url] = (upstream.mock.calls as unknown as [string, RequestInit][][])[0];
    expect(String(url)).toBe(
      `https://api.example.test/v1/inquiries/${caseNumber}?storeId=${storeId}`,
    );
  });

  it('rejects malformed case or scope before upstream', async () => {
    const upstream = vi.fn();
    vi.stubGlobal('fetch', upstream);
    const response = await detail(
      request('/api/inquiries/../other?storeId=bad'),
      { params: Promise.resolve({ caseId: '../other' }) },
    );
    expect(response.status).toBe(422);
    expect(upstream).not.toHaveBeenCalled();
  });

  it('allowlists a reply mutation and strips no authority from the server', async () => {
    const upstream = vi.fn(async () => Response.json({ status: 'updated' }));
    vi.stubGlobal('fetch', upstream);
    const body = {
      expectedVersion: 2,
      message: '확인했습니다.',
      idempotencyKey: 'reply-1',
      role: 'owner',
    };
    const response = await mutate(
      request(`/api/inquiries/${caseNumber}/reply?storeId=${storeId}`, {
        method: 'POST',
        body: JSON.stringify(body),
      }),
      { params: Promise.resolve({ caseId: caseNumber, action: 'reply' }) },
    );
    expect(response.status).toBe(422);
    expect(upstream).not.toHaveBeenCalled();
  });

  it('forwards a valid confirm command with verified identity', async () => {
    const upstream = vi.fn(async () => Response.json({ status: 'updated' }));
    vi.stubGlobal('fetch', upstream);
    const response = await mutate(
      request(`/api/inquiries/${caseNumber}/confirm?storeId=${storeId}`, {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ expectedVersion: 3, idempotencyKey: 'confirm-1' }),
      }),
      { params: Promise.resolve({ caseId: caseNumber, action: 'confirm' }) },
    );
    expect(response.status).toBe(200);
    const [url, init] = upstream.mock.calls[0] as unknown as [string, RequestInit];
    expect(String(url)).toBe(
      `https://api.example.test/v1/inquiries/${caseNumber}/confirm?storeId=${storeId}`,
    );
    expect(new Headers(init.headers).get('authorization')).toBe('Bearer verified-token');
    expect(JSON.parse(init.body as string)).toEqual({ expectedVersion: 3, idempotencyKey: 'confirm-1' });
  });

  it('forwards a reopen command only with a reason', async () => {
    const upstream = vi.fn(async () => Response.json({ status: 'updated' }));
    vi.stubGlobal('fetch', upstream);
    const send = (body: unknown) =>
      mutate(
        request(`/api/inquiries/${caseNumber}/reopen?storeId=${storeId}`, {
          method: 'POST',
          headers: { 'content-type': 'application/json' },
          body: JSON.stringify(body),
        }),
        { params: Promise.resolve({ caseId: caseNumber, action: 'reopen' }) },
      );

    expect((await send({ expectedVersion: 5, idempotencyKey: 'reopen-1' })).status).toBe(422);
    expect(upstream).not.toHaveBeenCalled();

    const ok = await send({ expectedVersion: 5, idempotencyKey: 'reopen-1', message: '아직 안 됩니다' });
    expect(ok.status).toBe(200);
    const [url, init] = upstream.mock.calls[0] as unknown as [string, RequestInit];
    expect(String(url)).toBe(
      `https://api.example.test/v1/inquiries/${caseNumber}/reopen?storeId=${storeId}`,
    );
    expect(JSON.parse(init.body as string)).toEqual({
      expectedVersion: 5, message: '아직 안 됩니다', idempotencyKey: 'reopen-1',
    });
  });
});
