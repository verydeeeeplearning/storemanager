import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { ManagerConversationSurface } from './ManagerConversationSurface';
const STORE = { id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', name: '성수점' };
const WORKFLOW = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const CONVERSATION = { conversation_id: 'dddddddd-dddd-4ddd-8ddd-dddddddddddd', version: 3,
  last_sequence: 0, status: 'active', store_ids: [STORE.id], created_at: '2026-10-21T00:00:00Z',
  updated_at: '2026-10-21T00:00:00Z', expires_at: '2099-01-01T00:00:00Z' };
const failed = (client = STORE.id, sequence = 1) => ({ message_id: WORKFLOW, client_message_id: client, role: 'user', sequence,
  text: '금요일만 한 시간 늦춰 주세요.', selected_workflow_id: WORKFLOW, expected_workflow_revision: 1,
  created_at: '2026-10-21T00:00:00Z', processing: { status: 'failed', result_message_id: null, error_code: 'evaluation_model_call_limit' } });
afterEach(() => vi.unstubAllGlobals());
function setup(historical = false, blank = false) {
  const onChanged = vi.fn(); let storeId = STORE.id; let workflowId: string | null = blank ? null : WORKFLOW;
  let history: unknown[] = historical ? [failed()] : []; let saved: unknown = null;
  const workflowContext = () => ({ storeId, workflowId, draftRevision: 1, onChanged });
  vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input); let payload: unknown = { items: [], next_cursor: null };
    if (url.endsWith('/draft')) {
      if (init?.method === 'PUT') { const body = JSON.parse(String(init.body)); saved = { ...body, conversation_id: CONVERSATION.conversation_id,
        version: body.expected_version + 1, expires_at: '2099-01-01T00:00:00Z' }; }
      payload = { draft: saved };
    } else if (url.includes('/messages') && init?.method === 'POST') {
      const body = JSON.parse(String(init.body)); history = [{ ...failed(body.client_message_id), selected_workflow_id: body.selected_workflow_id }]; payload = { message_id: WORKFLOW };
    } else if (url.includes('/messages')) payload = { items: history, next_cursor: null };
    else if (url.includes('/interaction-default?')) payload = { interaction: null };
    else if (url.includes('/activity?')) payload = { items: [], next_cursor: null, as_of: '2026-10-22T00:00:00Z' };
    else if (!url.includes('/questions?') && !url.includes('/feedback?')) payload = CONVERSATION;
    return new Response(JSON.stringify(payload), { headers: { 'content-type': 'application/json' } });
  }));
  const props = { store: STORE, workflowContext, initial: { ok: true as const, page: { items: [CONVERSATION], next_cursor: null } } };
  const view = render(<ManagerConversationSurface {...props} />);
  return { onChanged, reconnect: () => fireEvent.focus(window), receiveUnselectedFailure: () => {
    history = [{ ...failed(), selected_workflow_id: undefined }]; fireEvent.focus(window);
  }, oldFailureAfterScopeChange: () => {
    storeId = 'cccccccc-cccc-4ccc-8ccc-cccccccccccc'; workflowId = 'eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee';
    view.rerender(<ManagerConversationSurface {...props} />); history = [failed(STORE.id, 5)]; fireEvent.focus(window);
  } };
}
it('refreshes the selected saved workflow once after a new failed message without an assistant while keeping failure visible', async () => {
  const { onChanged, reconnect } = setup();
  await waitFor(() => expect((screen.getByRole('textbox') as HTMLTextAreaElement).disabled).toBe(false));
  fireEvent.change(screen.getByRole('textbox'), { target: { value: '금요일만 한 시간 늦춰 주세요.' } });
  fireEvent.click(screen.getByRole('button', { name: '보내기' }));
  await waitFor(() => expect(onChanged).toHaveBeenCalledTimes(1));
  expect(screen.getAllByText('메시지를 처리하지 못했어요.').length).toBeGreaterThan(0);
  reconnect(); await waitFor(() => expect(onChanged).toHaveBeenCalledTimes(1));
  expect(screen.queryByText('처리를 완료했어요.')).toBeNull();
});
it('does not refresh for an initial historical failure, reconnect, or a previous workflow after scope changes', async () => {
  const { onChanged, reconnect, oldFailureAfterScopeChange } = setup(true);
  await screen.findAllByText('메시지를 처리하지 못했어요.'); expect(onChanged).not.toHaveBeenCalled();
  reconnect(); await waitFor(() => expect((screen.getByRole('textbox') as HTMLTextAreaElement).disabled).toBe(false));
  expect(onChanged).not.toHaveBeenCalled(); oldFailureAfterScopeChange();
  await waitFor(() => expect(screen.queryByRole('region', { name: '선택한 업무 방식' })).toBeNull());
  expect(onChanged).not.toHaveBeenCalled();
});
it('refreshes a blank studio once after a new failed authoring request with no selected workflow or assistant', async () => {
  const { onChanged, reconnect, receiveUnselectedFailure } = setup(false, true);
  await waitFor(() => expect((screen.getByRole('textbox') as HTMLTextAreaElement).disabled).toBe(false));
  receiveUnselectedFailure();
  await waitFor(() => expect(onChanged).toHaveBeenCalledTimes(1));
  expect(screen.getAllByText('메시지를 처리하지 못했어요.').length).toBeGreaterThan(0);
  reconnect(); await waitFor(() => expect(onChanged).toHaveBeenCalledTimes(1));
});
