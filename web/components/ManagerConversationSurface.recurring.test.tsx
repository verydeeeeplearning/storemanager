import { fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ManagerConversationSurface } from './ManagerConversationSurface';

/** PLAN68 U04: 검토 카드는 매장, 실제 영업일, 완료 기준을 보여 준다(PLAN_68B U04 행동). */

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

describe('finite recurring review terms', () => {
  it('shows the original finite period, cadence and restart terms before review', async () => {
    const reviewed = draft(1, DRAFTS[0].work_summary, {
      kind: 'responsibility',
      schedule: {
        starts_at: '2026-10-06T03:00:00Z',
        ends_at: '2026-10-13T03:00:00Z',
        recurrence_seconds: 86400,
        restart_mode: 'latest_only',
      },
    });
    stubFetch((url) => url.startsWith('/api/manager/intents') ? json({ items: [reviewed] }) : undefined);
    await openReview();
    const item = card(DRAFTS[0].work_summary);
    expect(within(item).getByText('살피기 시작')).toBeTruthy();
    expect(within(item).getByText('살피기 종료')).toBeTruthy();
    expect(within(item).getByText('24시간마다')).toBeTruthy();
    expect(within(item).getByText('놓친 확인은 최신 회차 하나로 합쳐요')).toBeTruthy();
    expect(within(item).queryByText('정하지 않았어요')).toBeNull();
    expect(within(item).queryByText(/책임이 완료됐어요/)).toBeNull();
  });

  it.each([null, { starts_at: '2026-10-06T03:00:00Z', ends_at: '2026-10-13T03:00:00Z', recurrence_seconds: 86400, restart_mode: 'replay_all' }])(
    'does not invent a recurring window or restart rule for missing or unknown terms', async (schedule) => {
      const reviewed = draft(1, DRAFTS[0].work_summary, { kind: 'responsibility', schedule });
      stubFetch((url) => url.startsWith('/api/manager/intents') ? json({ items: [reviewed] }) : undefined);
      await openReview();
      const item = card(DRAFTS[0].work_summary);
      expect(within(item).getByText('반복 조건을 확인하지 못했어요')).toBeTruthy();
      expect(within(item).queryByText('24시간마다')).toBeNull();
      expect(within(item).queryByText('놓친 확인은 최신 회차 하나로 합쳐요')).toBeNull();
    },
  );
});
