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

function stubFetch(route: Route, questions: unknown[] = [], feedback: unknown[] = [], initialDraft: unknown = null, activities: unknown[] = []) {
  let draftVersion = 0;
  let savedDraft: unknown = initialDraft;
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) =>
    String(input).endsWith('/draft') ? (() => {
      if (init?.method === 'PUT') {
        const body = JSON.parse(String(init.body));
        savedDraft = { ...body, conversation_id: CONVERSATION.conversation_id,
          version: ++draftVersion, updated_at: '2026-10-21T00:00:00Z', expires_at: '2099-01-01T00:00:00Z' };
      }
      return json({ draft: savedDraft });
    })() : String(input).startsWith('/api/manager/questions?') ? json({ items: questions })
      : String(input).startsWith('/api/manager/feedback?') ? json({ items: feedback })
        : String(input).startsWith('/api/manager/interaction-default?') ? json({ interaction: null })
          : String(input).includes('/activity?') ? json({ items: activities, next_cursor: null, as_of: '2026-10-04T00:00:00Z' }) : route(String(input), init),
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
  it('connects send, receipt, running and answer to the avatar without claiming business completion',async()=>{
    let phase=0;
    let release!:()=>void;
    const delivered=new Promise<void>(resolve=>{release=resolve;});
    let releaseHistory!:()=>void,refreshRequested=false;
    const historyReady=new Promise<void>(resolve=>{releaseHistory=resolve;});
    let client='';
    stubFetch(async(url,init)=>{
      if(url.endsWith('/messages') && init?.method==='POST'){
        client=JSON.parse(String(init.body)).client_message_id;
        await delivered; phase=1; return json({message_id:USER.message_id});
      }
      if(phase===1 && url.includes('/messages')){refreshRequested=true;await historyReady;}
      const messages=phase===0?[]:phase===3?[{...USER,client_message_id:client},ANSWER]:[
        {...USER,client_message_id:client,processing:{status:'pending',result_message_id:null},agent_running:phase===2}];
      return conversationReads(url,messages) ?? json({items:[],accepted_outcomes:[]});
    });
    const view=render(<ManagerConversationSurface initial={initial} store={STORE}/>);
    const input=await screen.findByLabelText('매니저에게 보낼 메시지');
    await waitFor(()=>expect(input.hasAttribute('disabled')).toBe(false));
    fireEvent.change(input,{target:{value:'오늘 상태를 알려줘'}});
    fireEvent.submit(input.closest('form')!);
    const avatar=()=>view.container.querySelector('.manager-avatar')!;
    await waitFor(()=>expect(avatar().getAttribute('data-motion')).toBe('sending'));
    await act(async()=>release());
    await waitFor(()=>expect(refreshRequested).toBe(true));
    expect(avatar().getAttribute('data-motion')).toBe('sending');
    await act(async()=>releaseHistory());
    await waitFor(()=>expect(avatar().getAttribute('data-motion')).toBe('waiting'));
    expect(avatar().getAttribute('data-state')).toBe('acknowledge');
    fireEvent.click(screen.getByRole('button',{name:'매니저의 현재 업무 보기'}));
    phase=2; fireEvent.click(screen.getByRole('button',{name:'대화 상태 새로 확인'}));
    await waitFor(()=>expect(avatar().getAttribute('data-state')).toBe('working'));
    phase=3; fireEvent.click(screen.getByRole('button',{name:'대화 상태 새로 확인'}));
    await waitFor(()=>expect(avatar().getAttribute('data-motion')).toBe('reply'));
    expect(avatar().getAttribute('data-state')).toBe('idle');
    fireEvent.click(screen.getByRole('button',{name:'대화로 돌아가기'}));
    expect(screen.getByText(ANSWER.text)).toBeTruthy();
    expect((input as HTMLTextAreaElement).value).toBe('');
  });
  it('reports a failed personal default lookup without claiming it is still loading', async () => {
    const fetchMock = stubFetch((url) => conversationReads(url, [USER, ANSWER])!);
    const read = fetchMock.getMockImplementation()!;
    fetchMock.mockImplementation((input, init) => String(input).startsWith('/api/manager/interaction-default?')
      ? Promise.resolve(json({ error: 'unavailable' }, 503)) : read(input, init));
    render(<ManagerConversationSurface initial={initial} store={STORE} />);
    await screen.findByText('개인 기본값을 불러오지 못했습니다. 이번 요청의 방식을 직접 골라 주세요.');
    expect(screen.queryByText(/개인 기본값을 확인하고 있습니다/)).toBeNull();
    expect(screen.getByLabelText('이번 업무의 진행 방식').hasAttribute('disabled')).toBe(false);
  });
  it.each([true, false])('reconciles an unknown reply only with the original command identity (%s)', async (matches) => {
    const target = { kind: 'facts', note_id: '11111111-1111-4111-8111-111111111111', case_id: '22222222-2222-4222-8222-222222222222', store_id: STORE.id,
      artifact_ref: null, interaction_version: null };
    const command = { target, body: '어제 폐기는 3개입니다.', idempotency_key: 'original-reply-command' };
    const saved = { conversation_id: CONVERSATION.conversation_id, text: '', pending: [], selected_store_id: null,
      interaction_mode: null, reply_target: target, pending_reply: command, version: 1, expires_at: '2099-01-01T00:00:00Z' };
    const posts: string[] = [];
    const receipt = { ...target, activity_id: 'reply:33333333-3333-4333-8333-333333333333', kind: 'reply',
      body: command.body, created_at: '2026-10-04T02:00:00Z', source_message_id: USER.message_id,
      case_version: 3, case_state: 'monitoring', expires_at: '2099-01-01T00:00:00Z', observed_at: '2026-10-04T02:01:00Z',
      reply_idempotency_key: matches ? command.idempotency_key : 'another-reply-command' };
    stubFetch((url, init) => {
      if (init?.method === 'POST') posts.push(url);
      return conversationReads(url, [USER, ANSWER])!;
    }, [], [], saved, [receipt]);
    render(<ManagerConversationSurface initial={initial} store={STORE} />);
    if (matches) await screen.findByText('답변이 같은 업무에 저장된 것을 확인했습니다.');
    else await screen.findByRole('button', { name: '같은 답변으로 접수 확인' });
    expect(await screen.findByRole('link', { name: '이 업무의 현재 상태' })).toBeTruthy();
    expect(posts).toHaveLength(0);
  });
  it('reconciles a lost message response from its received client ID without resending', async () => {
    const client = '11111111-1111-4111-8111-111111111111';
    const saved = { conversation_id: CONVERSATION.conversation_id, text: '', selected_store_id: null, interaction_mode: null,
      reply_target: null, pending_reply: null, version: 1, expires_at: '2099-01-01T00:00:00Z', pending: [{
        client_message_id: client, idempotency_key: 'received-original-message', message: USER.text, expected_version: 1,
      }] };
    const posts: string[] = [];
    stubFetch((url, init) => { if (init?.method === 'POST') posts.push(url);
      return conversationReads(url, [{ ...USER, client_message_id: client }, ANSWER])!;
    }, [], [], saved);
    render(<ManagerConversationSurface initial={initial} store={STORE} />);
    await screen.findByText(ANSWER.text);
    await waitFor(() => expect(screen.queryByRole('button', { name: '접수 여부 다시 확인하기' })).toBeNull());
    expect(screen.getAllByText(USER.text)).toHaveLength(1);
    expect(posts).toHaveLength(0);
  });
  it('starts at recent messages and loads an older window explicitly', async () => {
    const paths: string[] = [];
    stubFetch((url) => {
      paths.push(url);
      if (url.endsWith(`/conversations/${CONVERSATION.conversation_id}`)) return json(CONVERSATION);
      if (url.includes('/messages?')) return url.includes('before_sequence=2')
        ? json({ items: [USER], next_cursor: null, has_previous: false })
        : json({ items: [ANSWER], next_cursor: null, has_previous: true });
      return json({ items: [], accepted_outcomes: [] });
    });
    render(<ManagerConversationSurface initial={initial} store={STORE} />);
    await screen.findByText(ANSWER.text);
    expect(paths.some((url) => url.includes('/messages?') && url.includes('latest=1'))).toBe(true);
    fireEvent.click(screen.getByRole('button', { name: '앞선 대화 더 불러오기' }));
    await screen.findByText(USER.text);
    expect(paths.some((url) => url.includes('before_sequence=2'))).toBe(true);
  });
  it('loads the verified return message window instead of the latest window', async () => {
    const paths: string[] = [];
    stubFetch((url) => {
      paths.push(url);
      if (url.endsWith(`/conversations/${CONVERSATION.conversation_id}`)) return json(CONVERSATION);
      return json({ items: [USER], next_cursor: null });
    });
    render(<ManagerConversationSurface initial={initial} store={STORE} anchorMessageId={USER.message_id} />);
    await screen.findByText(USER.text);
    expect(paths.some((url) => url.includes(`anchor_message_id=${USER.message_id}`))).toBe(true);
    expect(paths.some((url) => url.includes('/messages?') && url.includes('latest=1'))).toBe(false);
  });
  it('keeps reply selection disabled until the server draft is restored', async () => {
    const note = 'ffffffff-ffff-4fff-8fff-ffffffffffff';
    const fetchMock = stubFetch((url) => conversationReads(url, []) ?? json({ items: [] }), [{
      note_id: note, case_id: DRAFT.intent_id, store_id: STORE.id, kind: 'question',
      result_ref: `manager-agent-case-question:${note}`, body: '폐기한 수량은 얼마인가요?',
      created_at: '2026-10-20T00:00:00Z', conflicting_instructions: false,
    }]);
    const read = fetchMock.getMockImplementation()!;
    let release!: (response: Response) => void;
    const restored = new Promise<Response>((resolve) => { release = resolve; });
    fetchMock.mockImplementation((input, init) => String(input).endsWith('/draft') && !init?.method ? restored : read(input, init));
    render(<ManagerConversationSurface initial={initial} store={STORE} />);
    const action = await screen.findByRole('button', { name: '이 질문에 답변' }) as HTMLButtonElement;
    expect(action.disabled).toBe(true);
    await act(async () => release(json({ draft: null })));
    await waitFor(() => expect(action.disabled).toBe(false));
    fireEvent.click(action);
    expect(screen.getByLabelText('질문에 대한 답변')).toBeTruthy();
  });
  it('returns keyboard focus to the composer when cancelling a reply target without losing text', async () => {
    const note = 'ffffffff-ffff-4fff-8fff-ffffffffffff';
    const fetchMock = stubFetch((url) => conversationReads(url, []) ?? json({ items: [] }), [{
      note_id: note, case_id: DRAFT.intent_id, store_id: STORE.id, kind: 'question',
      result_ref: `manager-agent-case-question:${note}`, body: '폐기한 수량은 얼마인가요?',
      created_at: '2026-10-20T00:00:00Z', conflicting_instructions: false,
    }]);
    render(<ManagerConversationSurface initial={initial} store={STORE} />);
    fireEvent.click(await screen.findByRole('button', { name: '이 질문에 답변' }));
    screen.getByRole('region', { name: '선택한 답변 대상' }).scrollIntoView = vi.fn();
    const input = screen.getByLabelText('질문에 대한 답변') as HTMLTextAreaElement;
    fireEvent.change(input, { target: { value: '현재 작성하던 내용' } });
    await waitFor(() => expect(document.activeElement).toBe(input));
    const cancel = screen.getByRole('button', { name: '답변 대상 해제하고 새 요청으로 작성하기' });
    cancel.focus(); fireEvent.click(cancel);
    await waitFor(() => expect(document.activeElement).toBe(input));
    expect(input.value).toBe('현재 작성하던 내용');
    expect(fetchMock.mock.calls.some(([, init]) => init?.method === 'POST')).toBe(false);
  });
  it('answers a selected facts question in the common composer without submitting a new Task', async () => {
    const noteId = 'ffffffff-ffff-4fff-8fff-ffffffffffff';
    const question = { note_id: noteId, case_id: DRAFT.intent_id, store_id: STORE.id, kind: 'question',
      result_ref: `manager-agent-case-question:${noteId}`, body: '어제 폐기한 우유는 몇 개인가요?',
      created_at: '2026-10-20T00:00:00Z', conflicting_instructions: false };
    const sent: { url: string; body: Record<string, unknown> }[] = [];
    const questions = [question];
    stubFetch((url, init) => {
      if (init?.method === 'POST') {
        sent.push({ url, body: JSON.parse(String(init.body)) }); questions.splice(0);
        return json({ note_id: noteId, case_id: question.case_id, store_id: STORE.id,
          response_ref: `manager-owner-reply:${noteId}`, case_version: 3, next_check_at: '2026-10-21T02:00:00Z' });
      }
      return conversationReads(url, []) ?? json({ items: [] });
    }, questions);
    render(<ManagerConversationSurface initial={initial} store={STORE} />);
    await waitFor(() => expect((screen.getByLabelText('매니저에게 보낼 메시지') as HTMLTextAreaElement).disabled).toBe(false));
    fireEvent.click(await screen.findByRole('button', { name: '이 질문에 답변' }));
    expect(screen.getByRole('region', { name: '선택한 답변 대상' })).toBeTruthy();
    expect(screen.getByRole('link', { name: /성수점 · 질문 답변/ }).textContent).toContain(question.body);
    fireEvent.change(screen.getByLabelText('질문에 대한 답변'), { target: { value: '두 개입니다.' } });
    fireEvent.click(screen.getByRole('button', { name: '답변 보내기' }));
    await screen.findByText('답변을 같은 업무에 기록하고 다음 확인을 요청했습니다.');
    expect(sent).toHaveLength(1);
    expect(sent[0].url).toBe(`/api/manager/questions/${noteId}/reply`);
    expect(sent[0].body).toMatchObject({ body: '두 개입니다.', store_id: STORE.id,
      conversation_id: CONVERSATION.conversation_id });
  });

  it('restores an unknown feedback reply with its original target and key and never retries automatically', async () => {
    const noteId = 'ffffffff-ffff-4fff-8fff-ffffffffffff';
    const target = { kind: 'feedback', note_id: noteId, case_id: DRAFT.intent_id, store_id: STORE.id,
      artifact_ref: `manager-agent-case-result:${DRAFT.intent_id}`, interaction_version: 2 };
    const command = { target, body: '원가가 오른 메뉴도 비교해 주세요.', idempotency_key: 'original-feedback-reply-key' };
    const restored = { conversation_id: CONVERSATION.conversation_id, text: '', pending: [],
      selected_store_id: null, interaction_mode: 'collaborative', reply_target: target, pending_reply: command,
      version: 4, expires_at: '2099-01-01T00:00:00Z' };
    const sent: Record<string, unknown>[] = [];
    stubFetch((url, init) => {
      if (init?.method === 'POST') { sent.push(JSON.parse(String(init.body))); throw new Error('response lost'); }
      return conversationReads(url, []) ?? json({ items: [] });
    }, [], [], restored);
    render(<ManagerConversationSurface initial={initial} store={STORE} />);
    const input = await screen.findByLabelText('산출물에 대한 의견');
    expect((input as HTMLTextAreaElement).value).toBe(command.body);
    expect((input as HTMLTextAreaElement).disabled).toBe(true);
    expect(sent).toHaveLength(0);
    fireEvent.click(screen.getByRole('button', { name: '같은 답변으로 접수 확인' }));
    await screen.findByText('답변 접수 여부를 확인하지 못했습니다. 같은 답변으로 다시 확인해 주세요.');
    fireEvent.click(screen.getByRole('button', { name: '같은 답변으로 접수 확인' }));
    await waitFor(() => expect(sent).toHaveLength(2));
    expect(sent[0]).toEqual(sent[1]);
    expect(sent[0]).toMatchObject({ idempotency_key: command.idempotency_key,
      artifact_ref: target.artifact_ref, expected_interaction_version: 2, body: command.body });
  });
  it('reaches the composer from above a long history and keeps the draft when older messages are expanded', async () => {
    const history = Array.from({ length: 14 }, (_, index) => ({
      ...ANSWER, message_id: `history-${index}`, sequence: index + 1, text: `이전 확인 ${index}`,
    }));
    stubFetch((url) => conversationReads(url, history) ?? json({ items: [] }));
    render(<ManagerConversationSurface initial={initial} store={STORE} />);
    const latest = await screen.findByText('이전 확인 13');
    const input = screen.getByLabelText('매니저에게 보낼 메시지');
    const shortcut = screen.getByRole('link', { name: '메시지 쓰기' });
    expect(shortcut.compareDocumentPosition(latest) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    fireEvent.click(shortcut);
    expect(document.activeElement).toBe(input);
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

  it('automatically restores a confirmed card without requiring a review click or a fabricated decision', async () => {
    stubFetch((url) => {
      if (url.startsWith('/api/manager/intents')) return json({ items: [DRAFT], accepted_outcomes: [{
        intent_id: DRAFT.intent_id, draft_version: 1, status: 'accepted', intent_state: 'accepted',
        command_receipt_id: 'receipt-1', snapshot_id: 'snapshot-1', acceptance_decision_id: null,
        accepted_at: '2026-10-09T00:00:00Z', case_ids: ['case-1'], responsibility_ids: [], reason_code: null,
      }] });
      return conversationReads(url, [USER, ANSWER])!;
    });
    render(<ManagerConversationSurface initial={initial} store={STORE} />);
    expect(await screen.findByText('업무가 접수됐어요.')).toBeTruthy();
    expect(screen.queryByRole('button', { name: '이 업무 맡기기' })).toBeNull();
    expect(screen.getByRole('link', { name: '업무 보기' }).getAttribute('href')).toBe('/cases/case-1?from=manager');
  });
  it('shows an accepted Task even when the later message response failed', async () => {
    stubFetch((url) => {
      if (url.startsWith('/api/manager/intents')) return json({ items: [DRAFT], accepted_outcomes: [{
        intent_id: DRAFT.intent_id, draft_version: 1, status: 'accepted', intent_state: 'accepted',
        command_receipt_id: 'receipt-1', snapshot_id: 'snapshot-1', acceptance_decision_id: null,
        accepted_at: '2026-10-09T00:00:00Z', case_ids: ['case-1'], responsibility_ids: [], reason_code: null,
      }] });
      return conversationReads(url, [{ ...USER, processing: { status: 'failed', result_message_id: null, error_code: 'failed' } }])!;
    });
    render(<ManagerConversationSurface initial={initial} store={STORE} />);
    expect(await screen.findByText('업무가 접수됐어요.')).toBeTruthy();
    expect(screen.getByRole('link', { name: '업무 보기' })).toBeTruthy();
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

  it('keeps draft and sent text out of browser storage while allowing tab-local scroll coordinates', async () => {
    window.localStorage.clear(); window.sessionStorage.clear();
    const setItem = vi.spyOn(Storage.prototype, 'setItem');
    const posts: unknown[] = [];
    stubFetch((url, init) => {
      if (init?.method === 'POST') {
        posts.push(JSON.parse(String(init.body)));
        return json({ message_id: 'm1' }, 201);
      }
      if (url.startsWith('/api/manager/intents?')) return json({ items: [] });
      return conversationReads(url, [USER, ANSWER])!;
    });
    render(<ManagerConversationSurface initial={initial} store={STORE} />);
    fireEvent.change(await screen.findByLabelText('매니저에게 보낼 메시지'), {
      target: { value: '개인 사정으로 내일 쉬어요' },
    });
    fireEvent.click(screen.getByRole('button', { name: '보내기' }));
    await waitFor(() => expect(posts).toHaveLength(1));
    await act(async () => { await new Promise(requestAnimationFrame); });
    expect(window.localStorage.length).toBe(0);
    for (const [key, value] of setItem.mock.calls) {
      expect(key).toMatch(/^mgr-scroll:[0-9a-f-]+(?::tail)?$/);
      expect(value).toMatch(/^\d+(?:\.\d+)?$/);
      expect(value).not.toContain('개인 사정으로 내일 쉬어요');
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
      if (url.startsWith('/api/manager/intents?')) return json({ items: [] });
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
    expect(screen.getByRole('link', { name: '업무 보기' }).getAttribute('href')).toBe('/cases/case-1?from=manager');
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
