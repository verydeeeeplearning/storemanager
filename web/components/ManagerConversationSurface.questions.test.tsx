import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { ManagerConversationSurface } from './ManagerConversationSurface';

const STORE = { id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', name: '성수점' };
const CASE = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const NOTE = 'cccccccc-cccc-4ccc-8ccc-cccccccccccc';
const CONVERSATION = { conversation_id: 'dddddddd-dddd-4ddd-8ddd-dddddddddddd',
  version: 1, last_sequence: 0, status: 'active', store_ids: [STORE.id],
  created_at: '2026-10-09T00:00:00Z', updated_at: '2026-10-09T00:00:00Z', expires_at: '2026-11-09T00:00:00Z' };
afterEach(() => vi.unstubAllGlobals());
describe('questions beside the ordinary conversation', () => {
  it('shows a real private question while a new ordinary message remains a separate intake', async () => {
    const writes: Array<{ url: string; body: Record<string, unknown> }> = [];
    let savedDraft: unknown = null;
    let draftVersion = 0;
    vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      let body: unknown = { items: [], next_cursor: null };
      if (url.endsWith('/draft')) {
        if (init?.method === 'PUT') savedDraft = { ...JSON.parse(String(init.body)),
          conversation_id: CONVERSATION.conversation_id, version: ++draftVersion,
          updated_at: '2026-10-21T00:00:00Z', expires_at: '2099-01-01T00:00:00Z' };
        body = { draft: savedDraft };
      }
      else if (url.includes('/interaction-default?')) body = { interaction: null };
      else if (url.includes('/activity?')) body = { items: [], next_cursor: null, as_of: '2026-10-21T00:00:00Z' };
      else if (url.includes('/feedback?')) body = { items: [] };
      else if (url.includes('/questions?')) body = { items: [{ note_id: NOTE, case_id: CASE, store_id: STORE.id,
        kind: 'question', result_ref: `manager-agent-case-question:${NOTE}`,
        body: '어느 지시를 먼저 적용할까요?', created_at: '2026-10-09T00:00:00Z',
        conflicting_instructions: true }] };
      else if (init?.method === 'POST') writes.push({ url, body: JSON.parse(String(init.body)) });
      else if (!url.includes('/messages')) body = CONVERSATION;
      return new Response(JSON.stringify(body), { headers: { 'content-type': 'application/json' } });
    }));
    render(<ManagerConversationSurface store={STORE} initial={{ ok: true,
      page: { items: [CONVERSATION], next_cursor: null } }} />);
    await screen.findByText('어느 지시를 먼저 적용할까요?');
    expect(writes).toHaveLength(0);
    fireEvent.change(screen.getByLabelText('매니저에게 보낼 메시지'), { target: { value: '오늘 매장 정보를 알려 주세요.' } });
    fireEvent.click(screen.getByRole('button', { name: '보내기' }));
    await waitFor(() => expect(writes).toHaveLength(1));
    expect(writes[0].url).toBe(`/api/manager/conversations/${CONVERSATION.conversation_id}/messages`);
    expect(writes[0].body).toHaveProperty('message', '오늘 매장 정보를 알려 주세요.');
    expect(JSON.stringify(writes[0].body)).not.toContain(CASE);
    expect(JSON.stringify(writes[0].body)).not.toContain(NOTE);
    expect(screen.getByRole('link', { name: '질문이 있는 업무 보기' }).getAttribute('href')).toBe(`/cases/${CASE}?from=manager`);
  });
});
