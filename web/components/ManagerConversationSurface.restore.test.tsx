import { fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ManagerConversationSurface } from './ManagerConversationSurface';

/** A cold review restores original accepted work using GET only. */

// 같은 해의 날짜는 해를 생략하므로, 기준 시각을 2026년으로 고정한다. 타이머는 실제 것을 쓴다.
beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'], now: new Date('2026-10-04T03:00:00Z') });
});

afterEach(() => {
  vi.useRealTimers();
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
    if (url.endsWith(`/conversations/${CONVERSATION.conversation_id}`)) return json(CONVERSATION);
    if (url.includes('/messages')) return json({ items: [USER, ANSWER], next_cursor: null });
    throw new Error(`unexpected ${url}`);
  });
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}

const initial = { ok: true as const, page: { items: [CONVERSATION], next_cursor: null } };

function card(summary: string) {
  return screen.getByText(summary).closest('li') as HTMLElement;
}

async function openReview() {
  render(<ManagerConversationSurface initial={initial} store={STORE} />);
  fireEvent.click(await screen.findByRole('button', { name: '맡길 내용 확인하기' }));
  await screen.findByText(DRAFTS[0].work_summary);
}


function accepted(index = 1, version = 1) {
  return {
    intent_id: DRAFTS[index - 1].intent_id, draft_version: version,
    status: 'accepted', intent_state: 'accepted', reason_code: null,
    command_receipt_id: 'original-command', accepted_at: '2026-10-04T01:01:00Z',
    case_ids: ['original-case'], responsibility_ids: [], snapshot_id: 'original-snapshot',
    acceptance_decision_id: 'original-acceptance-decision',
  };
}

describe('ManagerConversationSurface accepted restoration', () => {
  it('opens original accepted work after a fresh mount without posting a command', async () => {
    const fetchMock = stubFetch((url) => url.startsWith('/api/manager/intents')
      ? json({ items: DRAFTS, accepted_outcomes: [accepted()] }) : undefined);
    await openReview();
    const first = card(DRAFTS[0].work_summary);
    expect((await within(first).findByRole('link', { name: '업무 보기' })).getAttribute('href')).toBe('/cases/original-case?from=manager');
    expect(within(first).queryByRole('button', { name: '이 업무 맡기기' })).toBeNull();
    expect((within(card(DRAFTS[1].work_summary)).getByRole('button', { name: '이 업무 맡기기' }) as HTMLButtonElement).disabled).toBe(false);
    expect(fetchMock.mock.calls.every(([, init]) => !init?.method || init.method === 'GET')).toBe(true);
  });

  it('keeps accepted, open and dismissed reviews distinct on a cold mount', async () => {
    stubFetch((url) => url.startsWith('/api/manager/intents') ? json({
      items: [DRAFTS[0], DRAFTS[1], { ...DRAFTS[2], review_state: 'dismissed', dismissed_at: '2026-10-04T01:02:00Z' }],
      accepted_outcomes: [accepted()],
    }) : undefined);
    await openReview();
    expect(await within(card(DRAFTS[0].work_summary)).findByRole('link', { name: '업무 보기' })).toBeTruthy();
    expect((within(card(DRAFTS[1].work_summary)).getByRole('button', { name: '이 업무 맡기기' }) as HTMLButtonElement).disabled).toBe(false);
    expect(within(card(DRAFTS[2].work_summary)).queryByRole('button')).toBeNull();
  });

  it('does not inherit an older accepted version on a newer draft', async () => {
    stubFetch((url) => url.startsWith('/api/manager/intents') ? json({
      items: [{ ...DRAFTS[0], draft_version: 2 }], accepted_outcomes: [accepted()],
    }) : undefined);
    await openReview();
    expect(within(card(DRAFTS[0].work_summary)).queryByRole('link', { name: '업무 보기' })).toBeNull();
    expect((within(card(DRAFTS[0].work_summary)).getByRole('button', { name: '이 업무 맡기기' }) as HTMLButtonElement).disabled).toBe(false);
  });
});
