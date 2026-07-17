import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { managerProxyContext } from '@/lib/manager-route';

import { POST } from './route';

vi.mock('@/lib/manager-route', () => ({ managerProxyContext: vi.fn() }));

const context = vi.mocked(managerProxyContext);
const caseId = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';

describe('POST /api/manager/cases/:caseId/:command', () => {
  beforeEach(() => {
    context.mockResolvedValue({
      ok: true, accessToken: 'verified-token', apiUrl: 'https://api.example.com', timeoutMs: 5000,
    });
  });

  afterEach(() => vi.unstubAllGlobals());

  it('forwards a strict assign command with only verified authority', async () => {
    const upstream = vi.fn(
      async (_input: RequestInfo | URL, _init?: RequestInit) =>
        new Response(JSON.stringify({ lifecycle: 'planned' }), {
          status: 200, headers: { 'content-type': 'application/json' },
        }),
    );
    vi.stubGlobal('fetch', upstream);
    const body = {
      expected_case_version: 2, idempotency_key: 'assign-case-1', actor_intent: 'assign',
      client_observed_at: '2026-07-14T02:00:00Z', assignee_ref: 'manager-1',
    };
    const response = await POST(new Request(`http://localhost/api/manager/cases/${caseId}/assign`, {
      method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body),
    }), { params: Promise.resolve({ caseId, command: 'assign' }) });

    expect(response.status).toBe(200);
    const [url, init] = upstream.mock.calls[0];
    expect(String(url)).toBe(`https://api.example.com/v1/manager/cases/${caseId}/assign`);
    expect(init?.headers).toEqual({
      authorization: 'Bearer verified-token', 'content-type': 'application/json',
    });
    expect(init?.body).toBe(JSON.stringify(body));
  });

  it('rejects unknown commands and browser authority before upstream', async () => {
    const upstream = vi.fn();
    vi.stubGlobal('fetch', upstream);
    const base = {
      expected_case_version: 1, idempotency_key: 'ack-case-1', actor_intent: 'acknowledge',
      client_observed_at: '2026-07-14T02:00:00Z', role: 'owner',
    };
    const forged = await POST(new Request(`http://localhost/api/manager/cases/${caseId}/acknowledge`, {
      method: 'POST', body: JSON.stringify(base),
    }), { params: Promise.resolve({ caseId, command: 'acknowledge' }) });
    const unknown = await POST(new Request(`http://localhost/api/manager/cases/${caseId}/complete`, {
      method: 'POST', body: JSON.stringify(base),
    }), { params: Promise.resolve({ caseId, command: 'complete' }) });

    expect(forged.status).toBe(400);
    expect(unknown.status).toBe(400);
    expect(upstream).not.toHaveBeenCalled();
  });

  it('allowlists strict plan revision and effectless monitoring resume commands', async () => {
    const upstream = vi.fn(
      async (_input: RequestInfo | URL, _init?: RequestInit) => new Response('{}', {
        status: 200, headers: { 'content-type': 'application/json' },
      }),
    );
    vi.stubGlobal('fetch', upstream);
    const common = {
      expected_case_version: 2,
      idempotency_key: 'bounded-case-command',
      actor_intent: 'keep authority bounded',
      client_observed_at: '2026-07-14T02:00:00Z',
    };
    const commands = [
      ['revise-plan', {
        ...common,
        superseded_plan_ref: 'plan:case:v1',
        replacement_plan_ref: 'plan:case:v2',
        evidence_refs: ['evidence:revision:1'],
      }],
      ['resume-monitoring', {
        ...common,
        monitoring_ref: 'monitoring:case:follow-up',
        next_check_at: '2026-07-14T03:00:00Z',
        evidence_refs: ['evidence:takeover:1'],
      }],
    ] as const;

    for (const [command, body] of commands) {
      const response = await POST(new Request(
        `http://localhost/api/manager/cases/${caseId}/${command}`,
        { method: 'POST', body: JSON.stringify(body) },
      ), { params: Promise.resolve({ caseId, command }) });
      expect(response.status).toBe(200);
    }
    const [revisionUrl, revisionInit] = upstream.mock.calls[0];
    const [resumeUrl, resumeInit] = upstream.mock.calls[1];
    expect(String(revisionUrl)).toBe(
      `https://api.example.com/v1/manager/cases/${caseId}/revise-plan`,
    );
    expect(revisionInit).toEqual(expect.objectContaining({ body: JSON.stringify(commands[0][1]) }));
    expect(String(resumeUrl)).toBe(
      `https://api.example.com/v1/manager/cases/${caseId}/resume-monitoring`,
    );
    expect(resumeInit).toEqual(expect.objectContaining({ body: JSON.stringify(commands[1][1]) }));
  });
});
