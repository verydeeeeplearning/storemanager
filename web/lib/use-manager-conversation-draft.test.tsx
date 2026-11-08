import { act, cleanup, renderHook, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { EMPTY_DRAFT, useManagerConversationDraft } from './use-manager-conversation-draft';

const ID = '11111111-1111-4111-8111-111111111111';
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
function response(body: Record<string, unknown>, version: number) {
  return Response.json({ draft: { ...body, conversation_id: ID, version,
    updated_at: '2026-10-21T00:00:00Z', expires_at: '2099-01-01T00:00:00Z' } });
}
it('replays an unknown snapshot before saving a later edit with the new version', async () => {
  const bodies: string[] = [];
  vi.stubGlobal('fetch', vi.fn(async (_url: string, init?: RequestInit) => {
    if (!init?.method) return Response.json({ draft: null });
    bodies.push(String(init.body));
    if (bodies.length === 1) throw new Error('committed but response lost');
    return response(JSON.parse(String(init.body)), bodies.length === 2 ? 1 : 2);
  }));
  const restore = vi.fn();
  const { result } = renderHook(() => useManagerConversationDraft(ID, restore));
  await waitFor(() => expect(result.current.ready).toBe(true));
  await act(async () => { expect(await result.current.save({ ...EMPTY_DRAFT, text: '첫 초안' })).toBe(false); });
  await act(async () => { expect(await result.current.save({ ...EMPTY_DRAFT, text: '나중에 고친 초안' })).toBe(true); });
  expect(bodies).toHaveLength(3);
  expect(bodies[1]).toBe(bodies[0]);
  expect(JSON.parse(bodies[2])).toMatchObject({ expected_version: 1, text: '나중에 고친 초안' });
});
it('does not overwrite a different tab after a version conflict', async () => {
  const writes: string[] = [];
  vi.stubGlobal('fetch', vi.fn(async (_url: string, init?: RequestInit) => {
    if (!init?.method) return Response.json({ draft: null });
    writes.push(String(init.body));
    return Response.json({ detail: 'draft_changed' }, { status: 409 });
  }));
  const restore = vi.fn();
  const { result } = renderHook(() => useManagerConversationDraft(ID, restore));
  await waitFor(() => expect(result.current.ready).toBe(true));
  await act(async () => { await result.current.save({ ...EMPTY_DRAFT, text: '내가 쓴 내용' }); });
  expect(result.current.conflict).toBe(true);
  await act(async () => { expect(await result.current.save({ ...EMPTY_DRAFT, text: '덮어쓰지 않음' })).toBe(false); });
  expect(writes).toHaveLength(1);
  expect(restore).toHaveBeenCalledTimes(1);
});
it('ignores a late read from a previous conversation', async () => {
  let resolveFirst!: (value: Response) => void;
  vi.stubGlobal('fetch', vi.fn(async (url: string) => url.includes(ID)
    ? new Promise<Response>((resolve) => { resolveFirst = resolve; }) : Response.json({ draft: null })));
  const restore = vi.fn();
  const { result, rerender } = renderHook(({ id }) => useManagerConversationDraft(id, restore), { initialProps: { id: ID } });
  rerender({ id: '22222222-2222-4222-8222-222222222222' });
  await waitFor(() => expect(result.current.ready).toBe(true));
  await act(async () => { resolveFirst(response({ text: '이전 대화의 비공개 초안', pending: [],
    selected_store_id: null, interaction_mode: null }, 1)); });
  expect(restore).toHaveBeenCalledTimes(1);
  expect(restore).toHaveBeenCalledWith(EMPTY_DRAFT);
});
