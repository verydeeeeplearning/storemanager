import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('@/lib/manager-route', () => ({ managerProxyContext: vi.fn() }));

import { managerError } from '@/lib/manager-bff';
import { managerProxyContext } from '@/lib/manager-route';

import { GET as getIntents } from '../intents/route';
import { POST as confirmIntents } from '../intents/confirm/route';
import { POST as dismissIntent } from '../intents/dismiss/route';
import { GET as getConversation } from './[conversationId]/route';
import { GET as listMessages, POST as sendMessage } from './[conversationId]/messages/route';
import { GET as listConversations, POST as createConversation } from './route';

const CONVERSATION = 'dddddddd-dddd-4ddd-8ddd-dddddddddddd';
const STORE = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const CLIENT = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const KEY = 'manager-key-0001';
const params = { params: Promise.resolve({ conversationId: CONVERSATION }) };

function upstream(status: number, body: unknown) {
  const fetchMock = vi.fn(
    async (_input: RequestInfo | URL, _init?: RequestInit) =>
      new Response(JSON.stringify(body), {
        status,
        headers: { 'content-type': 'application/json' },
      }),
  );
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}

function post(url: string, body: unknown) {
  return new Request(url, {
    method: 'POST',
    headers: { 'content-type': 'application/json', 'x-role': 'owner' },
    body: JSON.stringify(body),
  });
}

beforeEach(() => {
  vi.mocked(managerProxyContext).mockResolvedValue({
    ok: true,
    accessToken: 'verified-token',
    apiUrl: 'https://api.example.com',
    timeoutMs: 5000,
  });
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.mocked(managerProxyContext).mockReset();
});

describe('conversation routes', () => {
  it('creates a conversation with the key as the upstream header', async () => {
    const fetchMock = upstream(201, { conversation_id: CONVERSATION, version: 1 });
    const response = await createConversation(
      post('http://web.test/api/manager/conversations', {
        store_ids: [STORE],
        idempotency_key: KEY,
      }),
    );
    expect(response.status).toBe(201);
    const [target, init] = fetchMock.mock.calls[0];
    expect(String(target)).toBe('https://api.example.com/v1/manager/conversations');
    expect(init?.headers).toEqual({
      authorization: 'Bearer verified-token',
      'content-type': 'application/json',
      'idempotency-key': KEY,
    });
    expect(init?.body).toBe(JSON.stringify({ store_ids: [STORE] }));
  });

  it('lists with only the allowlisted cursor and limit', async () => {
    const fetchMock = upstream(200, { items: [], next_cursor: null });
    await listConversations(
      new Request('http://web.test/api/manager/conversations?limit=10&cursor=c.1&tenant=x'),
    );
    expect(String(fetchMock.mock.calls[0][0])).toBe(
      'https://api.example.com/v1/manager/conversations?cursor=c.1&limit=10',
    );
  });

  it('reads one conversation and its messages by validated id', async () => {
    const fetchMock = upstream(200, { items: [], next_cursor: null });
    await getConversation(new Request(`http://web.test/x`), params);
    await listMessages(new Request(`http://web.test/x?limit=50`), params);
    expect(fetchMock.mock.calls.map((call) => String(call[0]))).toEqual([
      `https://api.example.com/v1/manager/conversations/${CONVERSATION}`,
      `https://api.example.com/v1/manager/conversations/${CONVERSATION}/messages?limit=50`,
    ]);
    const bad = await getConversation(new Request('http://web.test/x'), {
      params: Promise.resolve({ conversationId: '../intents' }),
    });
    expect(bad.status).toBe(400);
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it('sends a message and keeps the processing-closed detail for the screen', async () => {
    const fetchMock = upstream(503, { detail: 'manager_message_processing_not_configured' });
    const response = await sendMessage(
      post('http://web.test/x', {
        client_message_id: CLIENT,
        message: '오늘 상품별 마진을 확인해 줘',
        expected_version: 1,
        idempotency_key: KEY,
      }),
      params,
    );
    expect(response.status).toBe(503);
    expect((await response.json()).detail).toBe('manager_message_processing_not_configured');
    expect(fetchMock.mock.calls[0][1]?.headers).toMatchObject({ 'idempotency-key': KEY });
  });

  it('forwards only the explicit selected store without allowing browser authority fields', async () => {
    const fetchMock = upstream(201, {});
    const response = await sendMessage(post('http://web.test/x', {
      client_message_id: CLIENT, message: '이 매장 확인', expected_version: 1,
      selected_store_id: STORE, idempotency_key: KEY,
    }), params);
    expect(response.status).toBe(201);
    expect(JSON.parse(String(fetchMock.mock.calls[0][1]?.body))).toEqual({
      client_message_id: CLIENT, message: '이 매장 확인', expected_version: 1, selected_store_id: STORE,
    });
    expect(new Headers(fetchMock.mock.calls[0][1]?.headers).get('Idempotency-Key')).toBe(KEY);
  });

  it('rejects a forged authority field before calling upstream', async () => {
    const fetchMock = upstream(201, {});
    const response = await sendMessage(
      post('http://web.test/x', {
        client_message_id: CLIENT,
        message: '안녕',
        expected_version: 1,
        idempotency_key: KEY,
        role: 'owner',
      }),
      params,
    );
    expect(response.status).toBe(400);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('returns the session failure without calling upstream', async () => {
    const fetchMock = upstream(200, {});
    vi.mocked(managerProxyContext).mockResolvedValue({
      ok: false,
      response: managerError(401, 'unauthorized', '로그인이 필요합니다.', false, '다시 로그인해 주세요.'),
    });
    const response = await listConversations(new Request('http://web.test/api/manager/conversations'));
    expect(response.status).toBe(401);
    expect(fetchMock).not.toHaveBeenCalled();
  });
});

describe('intent routes', () => {
  it('reads drafts for exactly one message', async () => {
    const fetchMock = upstream(200, { items: [] });
    await getIntents(new Request(`http://web.test/x?message_id=${CLIENT}&store=1`));
    expect(String(fetchMock.mock.calls[0][0])).toBe(
      `https://api.example.com/v1/manager/intents?message_id=${CLIENT}`,
    );
    expect((await getIntents(new Request('http://web.test/x'))).status).toBe(400);
  });

  it('confirms a reviewed batch and passes the conflict detail', async () => {
    const fetchMock = upstream(409, { detail: 'manager_intent_conflict' });
    const response = await confirmIntents(
      post('http://web.test/x', {
        items: [
          {
            intent_id: 'cccccccc-cccc-4ccc-8ccc-cccccccccccc',
            draft_version: 1,
            expected_version: 1,
            preview_hash: 'a'.repeat(64),
            resolved_target_refs: [],
          },
        ],
        idempotency_key: KEY,
      }),
    );
    expect(response.status).toBe(409);
    expect((await response.json()).detail).toBe('manager_intent_conflict');
    expect(String(fetchMock.mock.calls[0][0])).toBe(
      'https://api.example.com/v1/manager/intents/confirm',
    );
  });

  it('dismisses one intent through the static upstream path and passes the conflict detail', async () => {
    const fetchMock = upstream(409, { detail: 'manager_intent_conflict' });
    const response = await dismissIntent(
      post('http://web.test/x', {
        intent_id: 'cccccccc-cccc-4ccc-8ccc-cccccccccccc',
        draft_version: 1,
        expected_version: 1,
        preview_hash: 'a'.repeat(64),
        idempotency_key: KEY,
      }),
    );
    expect(response.status).toBe(409);
    expect((await response.json()).detail).toBe('manager_intent_conflict');
    const [url, init] = fetchMock.mock.calls[0];
    expect(String(url)).toBe('https://api.example.com/v1/manager/intents/dismiss');
    expect(new Headers(init?.headers).get('Idempotency-Key')).toBe(KEY);
    expect(JSON.parse(String(init?.body))).not.toHaveProperty('idempotency_key');
  });

  it('rejects a dismiss body that is not one exact review', async () => {
    const fetchMock = upstream(200, {});
    const response = await dismissIntent(post('http://web.test/x', { idempotency_key: KEY }));
    expect(response.status).toBe(400);
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
