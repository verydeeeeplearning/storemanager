import { afterEach, beforeEach, expect, it, vi } from 'vitest';

vi.mock('@/lib/manager-route', () => ({ managerProxyContext: vi.fn() }));
import { managerProxyContext } from '@/lib/manager-route';
import { executionMutation, proxyExecutionEvents } from './agent-execution-route';

const ID = '33333333-3333-4333-8333-333333333333';
beforeEach(() => vi.mocked(managerProxyContext).mockResolvedValue({ ok: true,
  accessToken: 'verified-token', apiUrl: 'https://api.example.com', timeoutMs: 5000 }));
afterEach(() => { vi.unstubAllGlobals(); vi.mocked(managerProxyContext).mockReset(); });

it('accepts only canonical run/approval references and a bounded idempotency key', () => {
  expect(executionMutation({ source_run_id: ID }, 'retry-key', 'start')).toEqual({
    body: { source_run_id: ID }, idempotencyKey: 'retry-key' });
  expect(executionMutation({ source_run_id: ID, input: {} }, 'retry-key', 'start')).toBeNull();
  expect(executionMutation({ approval_id: ID, command: {} }, 'retry-key', 'resume')).toBeNull();
  expect(executionMutation({ source_run_id: ID }, '', 'start')).toBeNull();
});

it('pipes native SSE IDs and reconnect cursor without buffering or executing again', async () => {
  const sse = 'id: 1-2\nevent: updates\ndata: {"ok":true}\n\n';
  const fetcher = vi.fn(async () => new Response(sse, { headers: {
    'content-type': 'text/event-stream', 'x-storeos-execution-grant': 'must-not-leak' } }));
  vi.stubGlobal('fetch', fetcher);
  const result = await proxyExecutionEvents(new Request('https://web.test', {
    headers: { 'last-event-id': '1-1', authorization: 'forged' } }), ID);
  expect(await result.text()).toBe(sse);
  const [url, options] = fetcher.mock.calls[0] as unknown as [string, RequestInit];
  expect(url).toBe(`https://api.example.com/v1/manager/agent-executions/${ID}/events`);
  expect(new Headers(options.headers).get('authorization')).toBe('Bearer verified-token');
  expect(new Headers(options.headers).get('last-event-id')).toBe('1-1');
  expect(options.method).toBe('GET');
  expect(result.headers.get('x-storeos-execution-grant')).toBeNull();
  expect(result.headers.get('cache-control')).toContain('no-store');
});

it('rejects unsafe paths and cursors before contacting the upstream', async () => {
  const fetcher = vi.fn(); vi.stubGlobal('fetch', fetcher);
  expect((await proxyExecutionEvents(new Request('https://web.test'), '../authority')).status).toBe(400);
  expect((await proxyExecutionEvents(new Request('https://web.test', { headers: {
    'last-event-id': 'a'.repeat(513) } }), ID)).status).toBe(400);
  expect(fetcher).not.toHaveBeenCalled();
});

it.each([401, 403, 404, 503])('keeps permanent stream rejection %s closed without leaking details', async (status) => {
  vi.stubGlobal('fetch', vi.fn(async () => new Response('private upstream detail', { status })));
  const result = await proxyExecutionEvents(new Request('https://web.test'), ID);
  const body = await result.json();
  expect(result.status).toBe(status);
  expect(body.retryable).toBe(false);
  expect(JSON.stringify(body)).not.toContain('private upstream detail');
});
