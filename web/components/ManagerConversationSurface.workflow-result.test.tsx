import { render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { ManagerConversationSurface } from './ManagerConversationSurface';

const anchor = vi.hoisted(() => ({ value: '' }));
vi.mock('./ScrollMemory', () => ({ ElementScrollMemory: (props: { anchorId?: string }) => { anchor.value = props.anchorId ?? ''; return null; } }));
const STORE = { id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', name: '합성 가게' };
const WORKFLOW = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const SOURCE = 'cccccccc-cccc-4ccc-8ccc-cccccccccccc';
const ANSWER = 'dddddddd-dddd-4ddd-8ddd-dddddddddddd';
const CONVERSATION = { conversation_id: 'eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee', version: 3, last_sequence: 2,
  status: 'active', store_ids: [STORE.id], created_at: '2026-10-25T00:00:00Z', updated_at: '2026-10-25T01:05:00Z', expires_at: '2099-01-01T00:00:00Z' };
afterEach(() => vi.unstubAllGlobals());

function setup(text: string) {
  let draft: Record<string, unknown> = { conversation_id: CONVERSATION.conversation_id, version: 1, text, pending: [],
    selected_store_id: STORE.id, selected_workflow_id: WORKFLOW, expected_workflow_revision: 3,
    interaction_mode: null, reply_target: null, pending_reply: null, expires_at: '2099-01-01T00:00:00Z' };
  vi.stubGlobal('fetch', vi.fn(async (input: string, init?: RequestInit) => {
    const path = new URL(input, 'http://local').pathname;
    if (path.endsWith('/draft')) {
      if (init?.method === 'PUT') draft = { ...draft, ...JSON.parse(String(init.body)), version: Number(draft.version) + 1 };
      return Response.json({ draft });
    }
    if (path.endsWith('/messages')) return Response.json({ items: [
      { message_id: SOURCE, client_message_id: SOURCE, role: 'user', text: '내부 적용 명령 confidential-reference', sequence: 1,
        selected_workflow_id: WORKFLOW, workflow_run_id: 'ffffffff-ffff-4fff-8fff-ffffffffffff', created_at: '2026-10-25T01:05:00Z',
        processing: { status: 'completed', result_message_id: ANSWER, error_code: null } },
      { message_id: ANSWER, role: 'assistant', text: '원천 대조 결과입니다.', sequence: 2, created_at: '2026-10-25T01:05:10Z' },
    ], next_cursor: null });
    if (path.endsWith('/interaction-default')) return Response.json({ interaction: null });
    if (path.endsWith(CONVERSATION.conversation_id)) return Response.json(CONVERSATION);
    return Response.json({ items: [], next_cursor: null, as_of: '2026-10-25T01:05:10Z' });
  }));
  render(<ManagerConversationSurface initial={{ ok:true, page:{ items:[CONVERSATION], next_cursor:null } }} store={STORE} anchorMessageId={SOURCE} />);
}

it('opens the stored answer without an empty workflow draft blocking the result', async () => {
  setup('');
  await screen.findByText('원천 대조 결과입니다.');
  await waitFor(() => expect(anchor.value).toBe(`mgr-message-${ANSWER}`));
  expect(screen.getByText('등록된 업무 흐름을 실행합니다.')).toBeTruthy();
  expect(screen.queryByText(/confidential-reference/)).toBeNull();
  expect(screen.queryByRole('link', { name:'작성하던 업무 방식 열기' })).toBeNull();
});

it('preserves a nonempty draft and its original workflow target', async () => {
  setup('아직 보내지 않은 내 설정');
  await screen.findByDisplayValue('아직 보내지 않은 내 설정');
  expect(await screen.findByRole('link', { name:'작성하던 업무 방식 열기' })).toBeTruthy();
  expect(screen.getByRole('button', { name:'보내기' })).toHaveProperty('disabled', true);
});
