import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { ManagerConversationSurface } from './ManagerConversationSurface';
const STORE = { id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', name: '성수점' };
const WORKFLOW = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const CONVERSATION = { conversation_id: 'dddddddd-dddd-4ddd-8ddd-dddddddddddd', version: 3,
  last_sequence: 0, status: 'active', store_ids: [STORE.id], created_at: '2026-10-21T00:00:00Z',
  updated_at: '2026-10-21T00:00:00Z', expires_at: '2099-01-01T00:00:00Z' };
const original = { client_message_id: 'eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee', message: '금요일만 한 시간 늦춰 주세요.',
  idempotency_key: 'original-workflow-request', expected_version: 2, selected_store_id: STORE.id,
  selected_workflow_id: WORKFLOW, expected_workflow_revision: 4 };
afterEach(() => vi.unstubAllGlobals());

function setup(restored = false, success = false) {
  const writes: Record<string, unknown>[] = []; const drafts: Record<string, unknown>[] = []; const reads: string[] = [];
  const onChanged = vi.fn(); let revision = 7;
  const workflowContext = () => ({ storeId: STORE.id, workflowId: WORKFLOW, draftRevision: revision, onChanged });
  let history: unknown[] = [];
  let saved: unknown = restored ? { conversation_id: CONVERSATION.conversation_id, version: 1, expires_at: '2099-01-01T00:00:00Z',
    text: '', selected_store_id: STORE.id, interaction_mode: null, selected_workflow_id: WORKFLOW, expected_workflow_revision: 4,
    reply_target: null, pending_reply: null, pending: [original] } : null;
  vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input); let payload: unknown = { items: [], next_cursor: null }; let status = 200;
    if (!init?.method || init.method === 'GET') reads.push(url);
    if (url.endsWith('/draft')) {
      if (init?.method === 'PUT') {
        const body = JSON.parse(String(init.body)); drafts.push(body);
        saved = { ...body, conversation_id: CONVERSATION.conversation_id, version: body.expected_version + 1, expires_at: '2099-01-01T00:00:00Z' };
      }
      payload = { draft: saved };
    } else if (url.includes('/messages') && init?.method === 'POST') {
      const body = JSON.parse(String(init.body)); writes.push(body);
      if (success) history = [
        { message_id: STORE.id, client_message_id: body.client_message_id, role: 'user', sequence: 1, text: body.message,
          created_at: '2026-10-21T00:00:00Z', selected_workflow_id: WORKFLOW, expected_workflow_revision: body.expected_workflow_revision,
          processing: { status: 'completed', result_message_id: WORKFLOW, error_code: null } },
        { message_id: WORKFLOW, role: 'assistant', sequence: 2, text: '금요일 시작 시간을 바꿨습니다.', created_at: '2026-10-21T00:00:01Z' },
      ];
      else { status = 503; payload = null; }
    } else if (url.includes('/messages')) payload = { items: history, next_cursor: null };
    else if (url.includes('/interaction-default?')) payload = { interaction: null };
    else if (url.includes('/activity?')) payload = { items: [], next_cursor: null, as_of: '2026-10-22T00:00:00Z' };
    else if (!url.includes('/questions?') && !url.includes('/feedback?')) payload = CONVERSATION;
    return new Response(JSON.stringify(payload), { status, headers: { 'content-type': 'application/json' } });
  }));
  const props = { store: STORE, workflowContext, initial: { ok: true as const, page: { items: [CONVERSATION], next_cursor: null } } };
  const view = render(<ManagerConversationSurface {...props} />);
  return { writes, drafts, reads, onChanged, changeRevision: () => { revision = 8; view.rerender(<ManagerConversationSurface {...props} />); } };
}

it('sends the selected saved workflow/revision without a visible prefix, new task mode or case target', async () => {
  const { writes, drafts } = setup();
  await waitFor(() => expect((screen.getByRole('textbox') as HTMLTextAreaElement).disabled).toBe(false));
  expect(screen.queryByLabelText('이번 업무의 진행 방식')).toBeNull();
  fireEvent.change(screen.getByRole('textbox'), { target: { value: original.message } });
  fireEvent.click(screen.getByRole('button', { name: '보내기' }));
  await waitFor(() => expect(writes).toHaveLength(1));
  expect(writes[0]).toMatchObject({ message: original.message, selected_store_id: STORE.id, selected_workflow_id: WORKFLOW, expected_workflow_revision: 7 });
  expect(writes[0]).not.toHaveProperty('interaction_choice_required'); expect(writes[0]).not.toHaveProperty('target_case_id');
  expect(drafts.some((draft) => draft.selected_workflow_id === WORKFLOW && (draft.pending as unknown[]).length === 1)).toBe(true);
});
it('keeps the original unknown envelope on retry when the GUI has moved to a newer revision', async () => {
  const { writes, changeRevision } = setup(true); changeRevision();
  fireEvent.click(await screen.findByRole('button', { name: '접수 여부 다시 확인하기' }));
  await waitFor(() => expect(writes).toHaveLength(1)); expect(writes[0]).toEqual(original);
});
it('refreshes the same saved workflow once after a settled assistant reply and does not open an intake review', async () => {
  const { onChanged, reads } = setup(false, true);
  await waitFor(() => expect((screen.getByRole('textbox') as HTMLTextAreaElement).disabled).toBe(false));
  expect(onChanged).not.toHaveBeenCalled();
  fireEvent.change(screen.getByRole('textbox'), { target: { value: original.message } });
  fireEvent.click(screen.getByRole('button', { name: '보내기' }));
  await waitFor(() => expect(onChanged).toHaveBeenCalledTimes(1));
  expect(reads.some((url) => url.startsWith('/api/manager/intents'))).toBe(false);
});
