import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { ManagerConversationSurface } from './ManagerConversationSurface';

const STORE = { id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', name: '성수점' };
const CASE = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const CONVERSATION = { conversation_id: 'dddddddd-dddd-4ddd-8ddd-dddddddddddd', version: 3,
  last_sequence: 0, status: 'active', store_ids: [STORE.id], created_at: '2026-10-21T00:00:00Z',
  updated_at: '2026-10-21T00:00:00Z', expires_at: '2099-01-01T00:00:00Z' };
const original = { client_message_id: 'eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee',
  message: '이 업무는 알아서 진행해 주세요.', idempotency_key: 'original-mode-request',
  expected_version: 2, selected_store_id: STORE.id, target_case_id: CASE };

afterEach(() => vi.unstubAllGlobals());
function setup(restored = false, valid = true, history = false) {
  const writes: Record<string, unknown>[] = [];
  const drafts: Record<string, unknown>[] = [];
  const reads: string[] = [];
  let saved: unknown = restored ? { conversation_id: CONVERSATION.conversation_id, version: 1,
    expires_at: '2099-01-01T00:00:00Z', text: '다음에도 이 업무에 대해 질문', selected_store_id: STORE.id,
    interaction_mode: null, target_case_id: CASE, reply_target: null, pending_reply: null, pending: [original] } : null;
  vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    if (!init?.method || init.method === 'GET') reads.push(url);
    let payload: unknown = { items: [], next_cursor: null };
    let status = 200;
    if (url.endsWith('/draft')) {
      if (init?.method === 'PUT') {
        const body = JSON.parse(String(init.body)); drafts.push(body);
        saved = { ...body, conversation_id: CONVERSATION.conversation_id, version: body.expected_version + 1,
          expires_at: '2099-01-01T00:00:00Z' };
      }
      payload = { draft: saved };
    } else if (url.includes('/cases/')) payload = { case: { case_id: CASE, store_id: STORE.id, title: '근무표 빈 시간 확인', kind: 'task' },
      conversation_context: { conversation_id: valid ? CONVERSATION.conversation_id : CASE, store_id: STORE.id, message_id: STORE.id } };
    else if (url.includes('/messages') && init?.method === 'POST') {
      writes.push(JSON.parse(String(init.body))); status = 503; payload = null;
    } else if (url.includes('/messages')) payload = { items: history ? [
      { message_id: STORE.id, client_message_id: STORE.id, role: 'user', sequence: 1, target_case_id: CASE,
        text: original.message, created_at: '2026-10-21T00:00:00Z', processing: { status: 'completed', result_message_id: CASE, error_code: null } },
      { message_id: CASE, role: 'assistant', sequence: 2, text: '이 업무의 방식을 저장했습니다.', created_at: '2026-10-21T00:00:01Z' },
    ] : [], next_cursor: null };
    else if (url.includes('/interaction-default?')) payload = { interaction: null };
    else if (url.includes('/activity?')) payload = { items: [], next_cursor: null, as_of: '2026-10-22T00:00:00Z' };
    else if (!url.includes('/messages') && !url.includes('/questions?') && !url.includes('/feedback?')) payload = CONVERSATION;
    return new Response(JSON.stringify(payload), { status, headers: { 'content-type': 'application/json' } });
  }));
  render(<ManagerConversationSurface store={STORE} requestedTaskId={restored ? undefined : CASE}
    initial={{ ok: true, page: { items: [CONVERSATION], next_cursor: null } }} />);
  return { writes, drafts, reads };
}

it('selects verified existing work explicitly and freezes its target before POST', async () => {
  const { writes, drafts } = setup();
  fireEvent.click(await screen.findByRole('button', { name: '이 업무에 대해 쓰기' }));
  expect(screen.queryByLabelText('이번 업무의 진행 방식')).toBeNull();
  fireEvent.change(screen.getByRole('textbox'), { target: { value: original.message } });
  fireEvent.click(screen.getByRole('button', { name: '보내기' }));
  await waitFor(() => expect(writes).toHaveLength(1));
  expect(writes[0]).toMatchObject({ target_case_id: CASE, selected_store_id: STORE.id });
  expect(writes[0]).not.toHaveProperty('interaction_mode');
  expect(writes[0]).not.toHaveProperty('interaction_choice_required');
  expect(drafts.some((draft) => draft.target_case_id === CASE && (draft.pending as unknown[]).length === 1)).toBe(true);
});

it('restores root and pending targets and retries an unknown receipt with the original envelope', async () => {
  const { writes, drafts } = setup(true);
  const target = await screen.findByRole('region', { name: '선택한 업무' });
  expect(await within(target).findByText('근무표 빈 시간 확인')).toBeTruthy();
  expect(screen.getByRole('link', { name: '이 대화의 업무 보기' }).getAttribute('href')).toBe(`/cases/${CASE}?from=manager`);
  fireEvent.click(await screen.findByRole('button', { name: '접수 여부 다시 확인하기' }));
  await waitFor(() => expect(writes).toHaveLength(1));
  expect(writes[0]).toEqual(original);
  expect(drafts.every((draft) => draft.target_case_id === CASE)).toBe(true);
});

it('keeps the original Task visible in received messages without fetching or offering new intake reviews', async () => {
  const { reads } = setup(false, true, true);
  await waitFor(() => expect(screen.getAllByRole('link', { name: '이 대화의 업무 보기' })).toHaveLength(2));
  expect(screen.queryByRole('button', { name: '맡길 내용 확인하기' })).toBeNull();
  expect(reads.some((url) => url.startsWith('/api/manager/intents'))).toBe(false);
});

it('blocks a foreign-conversation target and lets the user keep text while clearing the selection', async () => {
  setup(true, false);
  await screen.findByText('이 대화에서 해당 업무를 확인하지 못했습니다. 업무 상세에서 다시 선택해 주세요.');
  expect((screen.getByRole('button', { name: '보내기' }) as HTMLButtonElement).disabled).toBe(true);
  fireEvent.click(screen.getByRole('button', { name: '업무 선택 해제하고 새 요청으로 작성하기' }));
  await waitFor(() => expect(document.activeElement).toBe(screen.getByRole('textbox')));
  expect((screen.getByRole('textbox') as HTMLTextAreaElement).value).toBe('다음에도 이 업무에 대해 질문');
  expect(screen.getByLabelText('이번 업무의 진행 방식')).toBeTruthy();
});
