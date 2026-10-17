import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ManagerConversationSurface } from './ManagerConversationSurface';

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});

const STORE = { id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', name: '성수점' };
const STORE2 = { id: 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb', name: '홍대점' };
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
    String(input).startsWith('/api/manager/questions?') ? json({ items: [] }) : route(String(input), init),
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
  it('offers input before a long history and keeps the draft when older messages are expanded', async () => {
    const history = Array.from({ length: 14 }, (_, index) => ({
      ...ANSWER, message_id: `history-${index}`, sequence: index + 1, text: `이전 확인 ${index}`,
    }));
    stubFetch((url) => conversationReads(url, history) ?? json({ items: [] }));
    render(<ManagerConversationSurface initial={initial} store={STORE} />);
    const latest = await screen.findByText('이전 확인 13');
    const input = screen.getByLabelText('매니저에게 보낼 메시지');
    expect(input.compareDocumentPosition(latest) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.queryByText('이전 확인 0')).toBeNull();
    fireEvent.change(input, { target: { value: '추가로 맡길 일' } });
    fireEvent.click(screen.getByRole('button', { name: '이전 대화 8개 보기' }));
    expect(screen.getByText('이전 확인 0')).toBeTruthy();
    expect((input as HTMLTextAreaElement).value).toBe('추가로 맡길 일');
  });
  it('does not treat the current cookie/default store as a multi-store selection', async () => {
    const posts: Array<Record<string, unknown>> = [];
    const conversation = { ...CONVERSATION, store_ids: [STORE.id, STORE2.id] };
    stubFetch((url, init) => {
      if (init?.method === 'POST') { posts.push(JSON.parse(String(init.body))); throw new TypeError('lost'); }
      if (url.endsWith(`/conversations/${CONVERSATION.conversation_id}`)) return json(conversation);
      return json({ items: [], next_cursor: null });
    });
    render(<ManagerConversationSurface initial={{ ok: true, page: { items: [conversation], next_cursor: null } }} store={STORE} stores={[STORE, STORE2]} />);
    const picker = await screen.findByLabelText('이번 메시지의 매장') as HTMLSelectElement;
    expect(picker.value).toBe('');
    fireEvent.change(screen.getByLabelText('매니저에게 보낼 메시지'), { target: { value: '마진 확인' } });
    fireEvent.click(screen.getByRole('button', { name: '보내기' }));
    await screen.findByRole('button', { name: '접수 여부 다시 확인하기' });
    expect(posts[0]).not.toHaveProperty('selected_store_id');
  });

  it('keeps the explicit store in a lost-send retry even after the selector changes', async () => {
    const posts: Array<Record<string, unknown>> = [];
    const conversation = { ...CONVERSATION, store_ids: [STORE.id, STORE2.id] };
    stubFetch((url, init) => {
      if (init?.method === 'POST') { posts.push(JSON.parse(String(init.body))); throw new TypeError('lost'); }
      if (url.endsWith(`/conversations/${CONVERSATION.conversation_id}`)) return json(conversation);
      return json({ items: [], next_cursor: null });
    });
    render(<ManagerConversationSurface initial={{ ok: true, page: { items: [conversation], next_cursor: null } }} store={STORE} stores={[STORE, STORE2]} />);
    fireEvent.change(await screen.findByLabelText('이번 메시지의 매장'), { target: { value: STORE2.id } });
    fireEvent.change(screen.getByLabelText('매니저에게 보낼 메시지'), { target: { value: '홍대점 확인' } });
    fireEvent.click(screen.getByRole('button', { name: '보내기' }));
    await screen.findByRole('button', { name: '접수 여부 다시 확인하기' });
    fireEvent.change(screen.getByLabelText('이번 메시지의 매장'), { target: { value: STORE.id } });
    fireEvent.click(screen.getByRole('button', { name: '접수 여부 다시 확인하기' }));
    await waitFor(() => expect(posts).toHaveLength(2));
    expect(posts[0]).toMatchObject({ selected_store_id: STORE2.id });
    expect(posts[1]).toEqual(posts[0]);
  });

  it('restores a confirmed card after revisiting when the acceptance decision is null', async () => {
    stubFetch((url) => {
      if (url.startsWith('/api/manager/intents')) return json({ items: [DRAFT], accepted_outcomes: [{
        intent_id: DRAFT.intent_id, draft_version: 1, status: 'accepted', intent_state: 'accepted',
        command_receipt_id: 'receipt-1', snapshot_id: 'snapshot-1', acceptance_decision_id: null,
        accepted_at: '2026-10-09T00:00:00Z', case_ids: ['case-1'], responsibility_ids: [], reason_code: null,
      }] });
      return conversationReads(url, [USER, ANSWER])!;
    });
    render(<ManagerConversationSurface initial={initial} store={STORE} />);
    fireEvent.click(await screen.findByRole('button', { name: '맡길 내용 확인하기' }));
    expect(await screen.findByText('업무가 접수됐어요.')).toBeTruthy();
    expect(screen.queryByRole('button', { name: '이 업무 맡기기' })).toBeNull();
    expect(screen.getByRole('link', { name: '업무 보기' }).getAttribute('href')).toBe('/cases/case-1');
  });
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

  it('says processing is delayed only while a message waits and the server reports it', async () => {
    const waiting = { ...USER, processing: { status: 'pending', result_message_id: null, error_code: null } };
    stubFetch((url) => {
      if (url.endsWith(`/conversations/${CONVERSATION.conversation_id}`)) return json(CONVERSATION);
      return json({ items: [waiting], next_cursor: null, processing_delayed: true });
    });
    const { unmount } = render(<ManagerConversationSurface initial={initial} store={STORE} />);
    expect(await screen.findByText(/메시지 처리가 늦어지고 있어요/)).toBeTruthy();
    // The row keeps its own status; the delay describes the worker, not the message.
    expect(screen.getByText('메시지가 접수됐어요.')).toBeTruthy();
    unmount();

    stubFetch((url) => conversationReads(url, [USER, ANSWER]) ?? json({}));
    render(<ManagerConversationSurface initial={initial} store={STORE} />);
    expect(await screen.findByText(ANSWER.text)).toBeTruthy();
    expect(screen.queryByText(/메시지 처리가 늦어지고 있어요/)).toBeNull();
  });

  it('polls a completed answer while its actual agent is running, then stops at terminal', async () => {
    vi.useFakeTimers();
    let pages = 0;
    stubFetch((url) => {
      if (url.endsWith(`/conversations/${CONVERSATION.conversation_id}`)) return json(CONVERSATION);
      pages += 1;
      return json({
        items: [{ ...USER, agent_running: pages < 3 }, ANSWER],
        next_cursor: null,
        processing_delayed: true,
      });
    });
    let unmount!: () => void;
    await act(async () => {
      ({ unmount } = render(<ManagerConversationSurface initial={initial} store={STORE} />));
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(pages).toBe(1);
    expect(screen.getByText('매니저가 계속 확인하고 있어요.')).toBeTruthy();
    expect(screen.getByText(ANSWER.text)).toBeTruthy();
    expect(screen.getByText(/메시지 처리가 늦어지고 있어요/)).toBeTruthy();
    await act(() => vi.advanceTimersByTimeAsync(3000));
    expect(pages).toBe(2);
    expect(screen.getByText('매니저가 계속 확인하고 있어요.')).toBeTruthy();
    await act(() => vi.advanceTimersByTimeAsync(3000));
    expect(pages).toBe(3);
    expect(screen.getByText('메시지 처리가 끝났어요.')).toBeTruthy();
    expect(screen.queryByText(/메시지 처리가 늦어지고 있어요/)).toBeNull();
    await act(() => vi.advanceTimersByTimeAsync(9000));
    expect(pages).toBe(3);
    unmount();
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

  it('reviews and accepts every goal item together with the same retry body and key', async () => {
    const goal = 'ffffffff-ffff-4fff-8fff-ffffffffffff';
    const items = [
      { ...DRAFT, goal_id: goal, goal_title: '지원사업 준비를 함께 맡깁니다', declared_completion_conditions: ['점주가 서류를 확인합니다'] },
      { ...DRAFT, intent_id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', goal_id: goal, goal_title: '지원사업 준비를 함께 맡깁니다', work_summary: '신청 응답을 확인합니다', declared_completion_conditions: ['신청 응답을 설명합니다'] },
    ];
    const posts: Array<Record<string, unknown>> = [];
    stubFetch((url, init) => {
      if (url.startsWith('/api/manager/intents/confirm')) {
        posts.push(JSON.parse(String(init?.body)));
        if (posts.length === 1) throw new TypeError('lost response');
        return json({ outcomes: items.map((item, index) => ({
          intent_id: item.intent_id, draft_version: 1, status: 'accepted', intent_state: 'accepted',
          reason_code: null, command_receipt_id: 'receipt-group', snapshot_id: `snapshot-${index}`,
          accepted_at: '2026-10-04T01:01:00Z', acceptance_decision_id: null,
          case_ids: [`case-${index}`], responsibility_ids: [], goal_id: goal,
        })) });
      }
      if (url.startsWith('/api/manager/intents')) return json({ items });
      return conversationReads(url, [USER, ANSWER])!;
    });
    render(<ManagerConversationSurface initial={initial} store={STORE} />);
    fireEvent.click(await screen.findByRole('button', { name: '맡길 내용 확인하기' }));
    expect(await screen.findByText('지원사업 준비를 함께 맡깁니다')).toBeTruthy();
    expect(screen.getByText('점주가 서류를 확인합니다')).toBeTruthy();
    expect(screen.getByText('신청 응답을 설명합니다')).toBeTruthy();
    expect(screen.queryByRole('button', { name: '이 업무 맡기기' })).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: '이 목표 함께 맡기기' }));
    await screen.findByText(/운영 서버에 연결하지 못했어요/);
    fireEvent.click(screen.getByRole('button', { name: '이 목표 함께 맡기기' }));
    await waitFor(() => expect(screen.getAllByText(/업무가 접수됐어요\./)).toHaveLength(2));
    expect(posts).toHaveLength(2);
    expect(posts[1]).toEqual(posts[0]);
    expect((posts[0].items as Array<{ intent_id: string }>).map((item) => item.intent_id).sort())
      .toEqual(items.map((item) => item.intent_id).sort());
    expect(screen.queryByRole('button', { name: '이 목표 함께 맡기기' })).toBeNull();
  });

  it('does not allow a partial goal after any item is dismissed', async () => {
    const items = [
      { ...DRAFT, goal_id: 'ffffffff-ffff-4fff-8fff-ffffffffffff', goal_title: '함께 확인할 목표' },
      { ...DRAFT, intent_id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', goal_id: 'ffffffff-ffff-4fff-8fff-ffffffffffff', goal_title: '함께 확인할 목표', review_state: 'dismissed' },
    ];
    const fetchMock = stubFetch((url) => url.startsWith('/api/manager/intents')
      ? json({ items }) : conversationReads(url, [USER, ANSWER])!);
    render(<ManagerConversationSurface initial={initial} store={STORE} />);
    fireEvent.click(await screen.findByRole('button', { name: '맡길 내용 확인하기' }));
    await screen.findByText(/일부 내용을 접수할 수 없어 함께 맡길 수 없어요/);
    expect(screen.queryByRole('button', { name: '이 목표 함께 맡기기' })).toBeNull();
    expect(screen.queryByRole('button', { name: '이 업무 맡기기' })).toBeNull();
    expect(fetchMock.mock.calls.some(([, init]) => init?.method === 'POST')).toBe(false);
  });

  it('refuses malformed goal review instead of displaying a per-item approval', async () => {
    stubFetch((url) => url.startsWith('/api/manager/intents')
      ? json({ items: [{ ...DRAFT, goal_id: 'ffffffff-ffff-4fff-8fff-ffffffffffff', goal_title: null }] })
      : conversationReads(url, [USER, ANSWER])!);
    render(<ManagerConversationSurface initial={initial} store={STORE} />);
    fireEvent.click(await screen.findByRole('button', { name: '맡길 내용 확인하기' }));
    await screen.findByText(/운영 서버에 연결하지 못했어요/);
    expect(screen.queryByRole('button', { name: '이 업무 맡기기' })).toBeNull();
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

  it('registers a leave guard while unsent text exists and releases it when cleared', async () => {
    const { confirmLeave } = await import('@/lib/leave-guard');
    const confirm = vi.fn(() => false);
    vi.stubGlobal('confirm', confirm);
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes('/messages')) {
          return new Response(JSON.stringify({ items: [], next_cursor: null }), { status: 200 });
        }
        return new Response(JSON.stringify(CONVERSATION), { status: 200 });
      }),
    );
    render(<ManagerConversationSurface initial={initial} store={STORE} />);
    const input = (await screen.findByLabelText('매니저에게 보낼 메시지')) as HTMLTextAreaElement;
    expect(confirmLeave()).toBe(true);
    fireEvent.change(input, { target: { value: '마진 확인해 줘' } });
    expect(confirmLeave()).toBe(false);
    expect(confirm).toHaveBeenCalledWith(expect.stringContaining('보내지 않은 메시지'));
    fireEvent.change(input, { target: { value: '' } });
    confirm.mockClear();
    expect(confirmLeave()).toBe(true);
    expect(confirm).not.toHaveBeenCalled();
  });

  it('asks before an in-app link leaves the screen with unsent text', async () => {
    const confirm = vi.fn(() => false);
    vi.stubGlobal('confirm', confirm);
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes('/messages')) {
          return new Response(JSON.stringify({ items: [], next_cursor: null }), { status: 200 });
        }
        return new Response(JSON.stringify(CONVERSATION), { status: 200 });
      }),
    );
    render(
      <>
        {/* 셸 링크의 대역이다. 문서 단위 가로채기는 Link 와 a 를 구분하지 않는다. */}
        {/* eslint-disable-next-line @next/next/no-html-link-for-pages */}
        <a href="/manager/work">맡긴 일</a>
        <ManagerConversationSurface initial={initial} store={STORE} />
      </>,
    );
    const input = (await screen.findByLabelText('매니저에게 보낼 메시지')) as HTMLTextAreaElement;
    const link = screen.getByRole('link', { name: '맡긴 일' });
    expect(fireEvent.click(link)).toBe(true);
    expect(confirm).not.toHaveBeenCalled();
    fireEvent.change(input, { target: { value: '마진 확인해 줘' } });
    // fireEvent returns false when the default action (navigation) was prevented.
    expect(fireEvent.click(link)).toBe(false);
    expect(confirm).toHaveBeenCalledTimes(1);
    confirm.mockReturnValue(true);
    expect(fireEvent.click(link)).toBe(true);
  });

  it('does not intercept new-tab, download, external or same-screen links', async () => {
    const confirm = vi.fn(() => false);
    vi.stubGlobal('confirm', confirm);
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes('/messages')) {
          return new Response(JSON.stringify({ items: [], next_cursor: null }), { status: 200 });
        }
        return new Response(JSON.stringify(CONVERSATION), { status: 200 });
      }),
    );
    const here = window.location.pathname;
    render(
      <>
        {/* eslint-disable-next-line @next/next/no-html-link-for-pages */}
        <a href="/manager/work">맡긴 일</a>
        <a href="/manager/work" target="_blank" rel="noreferrer">새 탭</a>
        <a href="/manager/work" download>내려받기</a>
        <a href="https://example.com/help">외부 도움말</a>
        <a href="mailto:help@example.com">메일</a>
        <a href={`${here}?tab=2`}>같은 화면</a>
        <ManagerConversationSurface initial={initial} store={STORE} />
      </>,
    );
    const input = (await screen.findByLabelText('매니저에게 보낼 메시지')) as HTMLTextAreaElement;
    fireEvent.change(input, { target: { value: '마진 확인해 줘' } });
    const link = (name: string) => screen.getByRole('link', { name });
    // 수정 키나 가운데 버튼 클릭은 새 창·새 탭이므로 이 화면을 떠나지 않는다.
    for (const init of [{ ctrlKey: true }, { metaKey: true }, { shiftKey: true }, { button: 1 }]) {
      fireEvent.click(link('맡긴 일'), init);
    }
    for (const name of ['새 탭', '내려받기', '외부 도움말', '메일', '같은 화면']) {
      fireEvent.click(link(name));
    }
    // 다른 출처로 떠나는 이동은 beforeunload 가 한 번만 묻는다.
    expect(confirm).not.toHaveBeenCalled();
    expect(fireEvent.click(link('맡긴 일'))).toBe(false);
    expect(confirm).toHaveBeenCalledTimes(1);
  });

  it('names a refused message differently from one whose receipt is unknown', async () => {
    const { leaveNotice } = await import('./ManagerConversationSurface');
    expect(leaveNotice('', [])).toBeNull();
    expect(leaveNotice('초안', [{ state: 'unknown' }])).toContain('보내지 않은 메시지');
    expect(leaveNotice('', [{ state: 'sending' }])).toContain('접수 여부를 아직 확인하지 못한');
    expect(leaveNotice('', [{ state: 'not_received' }])).toContain('접수되지 않은 메시지');
    expect(leaveNotice('', [{ state: 'not_received' }, { state: 'unknown' }])).toContain(
      '접수 여부를 아직 확인하지 못한',
    );
  });
});
