import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ManagerConversationSurface } from './ManagerConversationSurface';

/** PLAN68 U04: '접수하지 않음' 은 한 초안만 바꾸고, 새로고침 뒤에는 서버 상태로 복원한다. */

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
  text: '마진, 재고, 근무표 확인해 줘',
  created_at: '2026-10-04T01:00:00Z',
  processing: { status: 'completed', result_message_id: 'answer-1', error_code: null },
};
const ANSWER = {
  message_id: 'answer-1',
  sequence: 2,
  role: 'assistant',
  text: '검토할 업무 3건을 준비했어요.',
  created_at: '2026-10-04T01:00:05Z',
};

function draft(index: number, summary: string, extra: Record<string, unknown> = {}) {
  return {
    intent_id: `cccccccc-cccc-4ccc-8ccc-00000000000${index}`,
    conversation_id: CONVERSATION.conversation_id,
    source_message_id: USER.message_id,
    draft_version: 1,
    preview_hash: String(index).repeat(64),
    kind: 'task',
    store_id: STORE.id,
    feature_id: 'F06',
    work_summary: summary,
    completion_contract: {},
    target_refs: ['target:1'],
    ambiguity_codes: [],
    due_at: null,
    expires_at: '2026-10-05T01:00:00Z',
    review_state: 'open',
    dismissed_at: null,
    ...extra,
  };
}

const DRAFTS = [
  draft(1, '오늘 상품별 마진을 확인합니다.'),
  draft(2, '재고 부족 품목을 확인합니다.'),
  draft(3, '이번 주 근무표 빈 시간을 확인합니다.'),
];

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

type Route = (url: string, init?: RequestInit) => Response | Promise<Response> | undefined;

function stubFetch(route: Route) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const routed = await route(url, init);
    if (routed) return routed;
    if (url.endsWith('/draft')) return json({ draft: null });
    if (url.includes('/questions?') || url.includes('/feedback?')) return json({ items: [] });
    if (url.includes('/interaction-default?')) return json({ interaction: null });
    if (url.includes('/activity?')) return json({ items: [], next_cursor: null, as_of: '2026-10-04T02:00:00Z' });
    if (url.endsWith(`/conversations/${CONVERSATION.conversation_id}`)) return json(CONVERSATION);
    if (url.includes('/messages')) return json({ items: [USER, ANSWER], next_cursor: null });
    throw new Error(`unexpected ${url}`);
  });
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}

const initial = { ok: true as const, page: { items: [CONVERSATION], next_cursor: null } };

function dismissed(body: { intent_id: string }) {
  return json({
    intent_id: body.intent_id,
    draft_version: 1,
    review_state: 'dismissed',
    dismissal_id: 'ffffffff-ffff-4fff-8fff-ffffffffffff',
    dismissed_at: '2026-10-04T01:02:00Z',
  });
}

function card(summary: string) {
  return screen.getByText(summary).closest('li') as HTMLElement;
}

async function openReview() {
  render(<ManagerConversationSurface initial={initial} store={STORE} />);
  fireEvent.click(await screen.findByRole('button', { name: '맡길 내용 확인하기' }));
  await screen.findByText(DRAFTS[0].work_summary);
}

describe('ManagerConversationSurface dismiss', () => {
  it('keeps the intent open when its replacement draft cannot be loaded safely', async () => {
    const commands: string[] = [];
    stubFetch((url, init) => {
      if (init?.method === 'POST') commands.push(url);
      if (url.endsWith('/draft')) return json({}, 503);
      if (url.startsWith('/api/manager/intents/dismiss')) return dismissed(JSON.parse(String(init?.body)));
      if (url.startsWith('/api/manager/intents')) return json({ items: DRAFTS });
      return undefined;
    });
    await openReview();
    await screen.findByRole('button', { name: '초안 다시 확인' });
    const first = card(DRAFTS[0].work_summary);
    fireEvent.click(within(first).getByRole('button', { name: '이 항목 빼고 고쳐서 다시 말하기' }));
    await screen.findByText('저장된 초안을 먼저 확인한 뒤 요청을 수정해 주세요.');
    expect(commands).toHaveLength(0);
    expect(within(first).getByRole('button', { name: '이 업무 맡기기' })).toBeTruthy();
  });
  it('marks only the dismissed item and keeps the other items confirmable', async () => {
    const bodies: Array<Record<string, unknown>> = [];
    stubFetch((url, init) => {
      if (url.startsWith('/api/manager/intents/dismiss')) {
        const body = JSON.parse(String(init?.body)) as { intent_id: string };
        bodies.push(body);
        return dismissed(body);
      }
      if (url.startsWith('/api/manager/intents')) return json({ items: DRAFTS });
      return undefined;
    });
    await openReview();
    const second = card(DRAFTS[1].work_summary);
    fireEvent.click(within(second).getByRole('button', { name: '접수하지 않기' }));
    expect(await within(second).findByText('접수하지 않기로 했어요.')).toBeTruthy();
    expect(within(second).queryByRole('button')).toBeNull();
    for (const other of [DRAFTS[0], DRAFTS[2]]) {
      expect(within(card(other.work_summary)).getByRole('button', { name: '이 업무 맡기기' })).toBeTruthy();
    }
    expect(bodies).toEqual([
      {
        intent_id: DRAFTS[1].intent_id,
        draft_version: 1,
        expected_version: 1,
        preview_hash: DRAFTS[1].preview_hash,
        idempotency_key: `manager-dismiss-${DRAFTS[1].intent_id}-v1`,
      },
    ]);
  });

  it('restores a dismissed item from the server review state after reload', async () => {
    stubFetch((url) => {
      if (url.startsWith('/api/manager/intents')) {
        return json({
          items: [
            DRAFTS[0],
            { ...DRAFTS[1], review_state: 'dismissed', dismissed_at: '2026-10-04T01:02:00Z' },
          ],
        });
      }
      return undefined;
    });
    await openReview();
    const restored = card(DRAFTS[1].work_summary);
    expect(within(restored).getByText('접수하지 않기로 했어요.')).toBeTruthy();
    expect(within(restored).queryByRole('button')).toBeNull();
    expect(within(card(DRAFTS[0].work_summary)).getByRole('button', { name: '이 업무 맡기기' })).toBeTruthy();
  });

  it('edit dismisses the item first, then fills the composer without sending', async () => {
    const calls: string[] = [];
    stubFetch((url, init) => {
      if (init?.method === 'POST') calls.push(url);
      if (url.startsWith('/api/manager/intents/dismiss')) {
        return dismissed(JSON.parse(String(init?.body)) as { intent_id: string });
      }
      if (url.startsWith('/api/manager/intents')) return json({ items: DRAFTS });
      return undefined;
    });
    await openReview();
    const first = card(DRAFTS[0].work_summary);
    fireEvent.click(within(first).getByRole('button', { name: '이 항목 빼고 고쳐서 다시 말하기' }));
    await within(first).findByText('접수하지 않기로 했어요.');
    const input = screen.getByLabelText('매니저에게 보낼 메시지') as HTMLTextAreaElement;
    expect(input.value).toBe(DRAFTS[0].work_summary);
    expect(document.activeElement).toBe(input);
    expect(calls).toEqual(['/api/manager/intents/dismiss']);
  });

  it('does not overwrite text the owner already typed when editing', async () => {
    stubFetch((url, init) => {
      if (url.startsWith('/api/manager/intents/dismiss')) {
        return dismissed(JSON.parse(String(init?.body)) as { intent_id: string });
      }
      if (url.startsWith('/api/manager/intents')) return json({ items: DRAFTS });
      return undefined;
    });
    await openReview();
    const input = screen.getByLabelText('매니저에게 보낼 메시지') as HTMLTextAreaElement;
    fireEvent.change(input, { target: { value: '이미 쓰던 내용' } });
    const first = card(DRAFTS[0].work_summary);
    fireEvent.click(within(first).getByRole('button', { name: '이 항목 빼고 고쳐서 다시 말하기' }));
    await within(first).findByText('접수하지 않기로 했어요.');
    expect(input.value).toBe('이미 쓰던 내용');
  });

  it('keeps the item open and shows the error when dismiss fails, then retries with the same key', async () => {
    const keys: unknown[] = [];
    let fail = true;
    stubFetch((url, init) => {
      if (url.startsWith('/api/manager/intents/dismiss')) {
        const body = JSON.parse(String(init?.body)) as { intent_id: string; idempotency_key: string };
        keys.push(body.idempotency_key);
        if (fail) return json({ code: 'manager_upstream_unavailable' }, 502);
        return dismissed(body);
      }
      if (url.startsWith('/api/manager/intents')) return json({ items: DRAFTS });
      return undefined;
    });
    await openReview();
    const first = card(DRAFTS[0].work_summary);
    fireEvent.click(within(first).getByRole('button', { name: '접수하지 않기' }));
    expect(await screen.findByText(/운영 서버에 연결하지 못했어요/)).toBeTruthy();
    expect(within(first).getByRole('button', { name: '이 업무 맡기기' })).toBeTruthy();
    fail = false;
    fireEvent.click(within(first).getByRole('button', { name: '접수하지 않기' }));
    await within(first).findByText('접수하지 않기로 했어요.');
    expect(keys).toEqual([
      `manager-dismiss-${DRAFTS[0].intent_id}-v1`,
      `manager-dismiss-${DRAFTS[0].intent_id}-v1`,
    ]);
  });

  it('reloads the review after a conflict and keeps the reason visible', async () => {
    let reads = 0;
    stubFetch((url) => {
      if (url.startsWith('/api/manager/intents/dismiss')) {
        return json({ code: 'manager_upstream_409', detail: 'manager_intent_conflict' }, 409);
      }
      if (url.startsWith('/api/manager/intents')) {
        reads += 1;
        return json({ items: DRAFTS });
      }
      return undefined;
    });
    await openReview();
    fireEvent.click(within(card(DRAFTS[0].work_summary)).getByRole('button', { name: '접수하지 않기' }));
    await waitFor(() => expect(reads).toBe(2));
    expect(await screen.findByText(/다른 변경이 먼저 반영됐어요/)).toBeTruthy();
  });
});
