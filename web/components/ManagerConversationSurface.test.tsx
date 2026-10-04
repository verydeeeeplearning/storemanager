import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ManagerConversationSurface } from './ManagerConversationSurface';

afterEach(() => {
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});

const STORE = { id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', name: '성수점' };
const CONVERSATION = {
  conversation_id: 'dddddddd-dddd-4ddd-8ddd-dddddddddddd',
  version: 3,
  last_sequence: 2,
  status: 'active',
  store_ids: [STORE.id],
  created_at: '2026-10-04T01:00:00Z',
  updated_at: '2026-10-04T01:00:05Z',
  expires_at: '2026-11-04T01:00:00Z',
};
const USER = {
  message_id: 'eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee',
  sequence: 1,
  role: 'user',
  text: '오늘 상품별 마진 확인해 줘',
  created_at: '2026-10-04T01:00:00Z',
  processing: { status: 'completed', result_message_id: 'answer-1', error_code: null },
};
const ANSWER = {
  message_id: 'answer-1',
  sequence: 2,
  role: 'assistant',
  text: '검토할 업무 1건을 준비했어요.',
  created_at: '2026-10-04T01:00:05Z',
};
const DRAFT = {
  intent_id: 'cccccccc-cccc-4ccc-8ccc-cccccccccccc',
  conversation_id: CONVERSATION.conversation_id,
  source_message_id: USER.message_id,
  draft_version: 1,
  preview_hash: 'a'.repeat(64),
  kind: 'task',
  store_id: STORE.id,
  feature_id: 'F06',
  work_summary: '오늘 상품별 마진을 확인합니다.',
  completion_contract: {},
  target_refs: ['target:1'],
  ambiguity_codes: [],
  due_at: null,
  expires_at: '2026-10-05T01:00:00Z',
};

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

type Route = (url: string, init?: RequestInit) => Response | Promise<Response>;

function stubFetch(route: Route) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) =>
    route(String(input), init),
  );
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}

function conversationReads(url: string, messages: unknown[]) {
  if (url.endsWith(`/conversations/${CONVERSATION.conversation_id}`)) return json(CONVERSATION);
  if (url.includes('/messages')) return json({ items: messages, next_cursor: null });
  return undefined;
}

const initial = { ok: true as const, page: { items: [CONVERSATION], next_cursor: null } };

describe('ManagerConversationSurface', () => {
  it('says why sending is closed instead of showing a composer', () => {
    render(
      <ManagerConversationSurface
        initial={{
          ok: false,
          status: 503,
          payload: { code: 'manager_upstream_503', detail: 'manager_message_processing_not_configured' },
        }}
        store={STORE}
      />,
    );
    expect(screen.getByRole('alert').textContent).toContain('처리할 준비가 되지 않아');
    expect(screen.queryByLabelText('매니저에게 보낼 메시지')).toBeNull();
  });

  it('separates a new conversation from a load failure', () => {
    render(
      <ManagerConversationSurface initial={{ ok: true, page: { items: [], next_cursor: null } }} store={STORE} />,
    );
    expect(screen.getByRole('button', { name: '대화 시작하기' })).toBeTruthy();
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it('retries a lost send with the same client id and idempotency key', async () => {
    const posts: unknown[] = [];
    stubFetch((url, init) => {
      if (init?.method === 'POST') {
        posts.push(JSON.parse(String(init.body)));
        throw new TypeError('response lost');
      }
      return conversationReads(url, [])!;
    });
    render(<ManagerConversationSurface initial={initial} store={STORE} />);
    await screen.findByText(/아직 보낸 메시지가 없어요/);
    fireEvent.change(screen.getByLabelText('매니저에게 보낼 메시지'), {
      target: { value: '재고도 봐 줘' },
    });
    fireEvent.click(screen.getByRole('button', { name: '보내기' }));
    await screen.findByText('접수 여부를 아직 확인하지 못했어요.');
    fireEvent.click(screen.getByRole('button', { name: '접수 여부 다시 확인하기' }));
    await waitFor(() => expect(posts).toHaveLength(2));
    expect(posts[1]).toEqual(posts[0]);
    expect(posts[0]).toMatchObject({ message: '재고도 봐 줘', expected_version: 3 });
  });

  it('rechecks a lost send with its first conversation version after the version moved', async () => {
    const posts: Array<Record<string, unknown>> = [];
    let version = 3;
    stubFetch((url, init) => {
      if (init?.method === 'POST') {
        const body = JSON.parse(String(init.body)) as Record<string, unknown>;
        posts.push(body);
        if (body.message === '첫 메시지') throw new TypeError('response lost');
        version = 4;
        return json({ message_id: 'm2' }, 201);
      }
      if (url.endsWith(`/conversations/${CONVERSATION.conversation_id}`)) {
        return json({ ...CONVERSATION, version });
      }
      return json({ items: [], next_cursor: null });
    });
    render(<ManagerConversationSurface initial={initial} store={STORE} />);
    const input = await screen.findByLabelText('매니저에게 보낼 메시지');
    fireEvent.change(input, { target: { value: '첫 메시지' } });
    fireEvent.click(screen.getByRole('button', { name: '보내기' }));
    await screen.findByRole('button', { name: '접수 여부 다시 확인하기' });
    fireEvent.change(input, { target: { value: '두 번째 메시지' } });
    fireEvent.click(screen.getByRole('button', { name: '보내기' }));
    await waitFor(() => expect(posts).toHaveLength(2));
    await waitFor(() => expect(screen.queryByText('두 번째 메시지')).toBeNull());
    fireEvent.click(screen.getByRole('button', { name: '접수 여부 다시 확인하기' }));
    await waitFor(() => expect(posts).toHaveLength(3));
    expect(posts[1]).toMatchObject({ expected_version: 3 });
    expect(posts[2]).toEqual(posts[0]);
    expect(posts[2]).toMatchObject({ expected_version: 3 });
  });

  it('does not send on Enter, including during IME composition', async () => {
    const posts: unknown[] = [];
    stubFetch((url, init) => {
      if (init?.method === 'POST') {
        posts.push(JSON.parse(String(init.body)));
        return json({ message_id: 'm1' }, 201);
      }
      return conversationReads(url, [])!;
    });
    render(<ManagerConversationSurface initial={initial} store={STORE} />);
    const input = await screen.findByLabelText('매니저에게 보낼 메시지');
    fireEvent.change(input, { target: { value: '재고 확인' } });
    fireEvent.keyDown(input, { key: 'Enter', code: 'Enter', keyCode: 229, isComposing: true });
    fireEvent.keyDown(input, { key: 'Enter', code: 'Enter', isComposing: false });
    fireEvent.keyDown(input, { key: 'Enter', code: 'Enter', ctrlKey: true });
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(posts).toHaveLength(0);
    // Positive control: the named button is the only way to send.
    fireEvent.click(screen.getByRole('button', { name: '보내기' }));
    await waitFor(() => expect(posts).toHaveLength(1));
  });

  it('does not write the draft or sent text to browser storage', async () => {
    const setItem = vi.spyOn(Storage.prototype, 'setItem');
    const posts: unknown[] = [];
    stubFetch((url, init) => {
      if (init?.method === 'POST') {
        posts.push(JSON.parse(String(init.body)));
        return json({ message_id: 'm1' }, 201);
      }
      return conversationReads(url, [])!;
    });
    render(<ManagerConversationSurface initial={initial} store={STORE} />);
    fireEvent.change(await screen.findByLabelText('매니저에게 보낼 메시지'), {
      target: { value: '개인 사정으로 내일 쉬어요' },
    });
    fireEvent.click(screen.getByRole('button', { name: '보내기' }));
    await waitFor(() => expect(posts).toHaveLength(1));
    expect(setItem).not.toHaveBeenCalled();
    for (const storage of [window.localStorage, window.sessionStorage]) {
      expect(storage.length).toBe(0);
    }
    setItem.mockRestore();
  });

  it('marks a send refused for closed processing as not received', async () => {
    stubFetch((url, init) => {
      if (init?.method === 'POST') {
        return json(
          { code: 'manager_upstream_503', detail: 'manager_message_processing_not_configured' },
          503,
        );
      }
      return conversationReads(url, [])!;
    });
    render(<ManagerConversationSurface initial={initial} store={STORE} />);
    fireEvent.change(await screen.findByLabelText('매니저에게 보낼 메시지'), {
      target: { value: '안녕' },
    });
    fireEvent.click(screen.getByRole('button', { name: '보내기' }));
    expect(await screen.findByText('아직 접수되지 않았어요.')).toBeTruthy();
    expect(screen.getByRole('button', { name: '다시 보내기' })).toBeTruthy();
  });

  it('reads every history page and keeps one copy at page edges', async () => {
    const calls: string[] = [];
    stubFetch((url) => {
      calls.push(url);
      if (url.endsWith(`/conversations/${CONVERSATION.conversation_id}`)) return json(CONVERSATION);
      if (url.includes('cursor=next')) return json({ items: [ANSWER], next_cursor: null });
      return json({ items: [USER, ANSWER], next_cursor: 'next' });
    });
    render(<ManagerConversationSurface initial={initial} store={STORE} />);
    expect(await screen.findByText(ANSWER.text)).toBeTruthy();
    expect(screen.getAllByText(ANSWER.text)).toHaveLength(1);
    expect(calls.some((url) => url.includes('cursor=next'))).toBe(true);
  });

  it('keeps the drafts and offers the same button again after a failed confirm', async () => {
    stubFetch((url) => {
      if (url.startsWith('/api/manager/intents/confirm')) {
        return json({ code: 'manager_upstream_unavailable' }, 502);
      }
      if (url.startsWith('/api/manager/intents')) return json({ items: [DRAFT] });
      return conversationReads(url, [USER, ANSWER])!;
    });
    render(<ManagerConversationSurface initial={initial} store={STORE} />);
    fireEvent.click(await screen.findByRole('button', { name: '맡길 내용 확인하기' }));
    fireEvent.click(await screen.findByRole('button', { name: '이 업무 맡기기' }));
    expect(await screen.findByText(/운영 서버에 연결하지 못했어요/)).toBeTruthy();
    expect(screen.getByText(DRAFT.work_summary)).toBeTruthy();
    expect(screen.getByRole('button', { name: '이 업무 맡기기' })).toBeTruthy();
  });

  it('says the work was handed over only after the confirm receipt has a case', async () => {
    const confirms: unknown[] = [];
    stubFetch((url, init) => {
      if (url.startsWith('/api/manager/intents/confirm')) {
        confirms.push(JSON.parse(String(init?.body)));
        return json({
          command_receipt_id: 'receipt-1',
          created_at: '2026-10-04T01:01:00Z',
          outcomes: [
            {
              intent_id: DRAFT.intent_id,
              draft_version: 1,
              status: 'accepted',
              intent_state: 'accepted',
              reason_code: null,
              command_receipt_id: 'receipt-1',
              accepted_at: '2026-10-04T01:01:00Z',
              case_ids: ['case-1'],
              responsibility_ids: [],
              snapshot_id: null,
              acceptance_decision_id: null,
            },
          ],
        });
      }
      if (url.startsWith('/api/manager/intents')) return json({ items: [DRAFT] });
      return conversationReads(url, [USER, ANSWER])!;
    });
    render(<ManagerConversationSurface initial={initial} store={STORE} />);
    expect(await screen.findByText('메시지 처리가 끝났어요.')).toBeTruthy();
    expect(screen.queryByText('업무가 접수됐어요.')).toBeNull();
    fireEvent.click(await screen.findByRole('button', { name: '맡길 내용 확인하기' }));
    fireEvent.click(await screen.findByRole('button', { name: '이 업무 맡기기' }));
    expect(await screen.findByText(/업무가 접수됐어요\./)).toBeTruthy();
    expect(screen.getByRole('link', { name: '업무 보기' }).getAttribute('href')).toBe('/cases/case-1');
    expect(confirms[0]).toMatchObject({
      idempotency_key: `manager-confirm-${DRAFT.intent_id}-v1`,
      items: [{ intent_id: DRAFT.intent_id, preview_hash: DRAFT.preview_hash }],
    });
  });

  it('does not offer to hand over a question or an ambiguous draft', async () => {
    stubFetch((url) => {
      if (url.startsWith('/api/manager/intents')) {
        return json({
          items: [
            { ...DRAFT, intent_id: 'q', kind: 'question' },
            { ...DRAFT, intent_id: 'a', ambiguity_codes: ['target_ambiguous'] },
          ],
        });
      }
      return conversationReads(url, [USER, ANSWER])!;
    });
    render(<ManagerConversationSurface initial={initial} store={STORE} />);
    fireEvent.click(await screen.findByRole('button', { name: '맡길 내용 확인하기' }));
    expect(await screen.findByText('질문은 업무로 맡기지 않아요.')).toBeTruthy();
    expect(screen.getByText(/확인이 필요한 부분이 있어/)).toBeTruthy();
    expect(screen.queryByRole('button', { name: '이 업무 맡기기' })).toBeNull();
  });
});
