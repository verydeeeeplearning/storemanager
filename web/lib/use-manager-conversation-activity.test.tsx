import { act, cleanup, renderHook, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { useManagerConversationActivity } from './use-manager-conversation-activity';
import type { ConversationActivity } from './manager-conversation-activity';
const ID = '11111111-1111-4111-8111-111111111111';
const item: ConversationActivity = { activity_id: `note:${ID}`, kind: 'artifact', note_id: ID, case_id: ID,
  store_id: ID, body: '다른 권한으로 남으면 안 되는 본문', created_at: '2026-10-20T00:00:00Z',
  expires_at: '2099-01-01T00:00:00Z', observed_at: '2026-10-21T00:00:00Z', source_message_id: ID,
  case_version: 2, case_state: 'planned', reply_idempotency_key: null };
afterEach(() => { cleanup(); vi.useRealTimers(); vi.unstubAllGlobals(); vi.restoreAllMocks(); });
it('clears retained activity when current access is denied on revisit', async () => {
  let denied = false;
  vi.stubGlobal('fetch', vi.fn(async () => denied ? Response.json({}, { status: 403 })
    : Response.json({ items: [item], next_cursor: null, as_of: item.observed_at })));
  const { result } = renderHook(() => useManagerConversationActivity(ID, [ID], 0));
  await waitFor(() => expect(result.current.page?.items).toHaveLength(1));
  denied = true;
  act(() => window.dispatchEvent(new Event('focus')));
  await waitFor(() => expect(result.current.page).toBeNull());
  expect(result.current.error).toBeTruthy();
});
it('removes an expired body without writing it to browser storage', async () => {
  vi.useFakeTimers();
  const now = Date.now();
  const expiring = { ...item, expires_at: new Date(now + 1000).toISOString() };
  const stored = vi.spyOn(Storage.prototype, 'setItem');
  vi.stubGlobal('fetch', vi.fn(async () => Response.json({ items: [expiring], next_cursor: null, as_of: item.observed_at })));
  const { result } = renderHook(() => useManagerConversationActivity(ID, [ID], 0));
  await act(async () => { await Promise.resolve(); await Promise.resolve(); });
  expect(result.current.page?.items).toHaveLength(1);
  act(() => vi.advanceTimersByTime(1001));
  expect(result.current.page?.items).toEqual([]);
  expect(stored).not.toHaveBeenCalled();
});
