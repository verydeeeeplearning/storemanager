// @vitest-environment jsdom
/**
 * 점검 세션의 사진 증빙 (R4 현장 · F015/F016).
 *
 * 서버는 사진을 서버가 보관한 `manual-check:<id>` 로만 받고, 사진 항목의 완료는 점주 판정으로만
 * 허용한다. 화면은 그 계약대로 직원에게는 본인이 올린 사진을 고르는 자리를, 점주에게는 사진을 보고
 * 통과·불합격을 보내는 자리를 준다. 화면이 판정 근거(confidence, 판정 ref)나 사진 해시·시각을
 * 만들어 보내면 서버가 422 로 거절하므로, 보내지 않는다는 것도 이 파일이 확인한다.
 */
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { InspectionSession } from '@/components/InspectionSession';

const SESSION = 'sess-photo';
const STORE = 'store-a';
const ITEM = 'fridge-temperature';
const CHECK = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const OTHER_CHECK = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';

type EvidenceRow = { ref: string; kind: string; activeAssignment?: boolean };

function makeSession(
  opts: {
    status?: string;
    version?: number;
    kinds?: string[];
    evidence?: EvidenceRow[];
  } = {},
) {
  return {
    data: {
      sessionId: SESSION,
      storeId: STORE,
      lifecycle: 'open',
      businessDate: '2026-07-15',
      version: opts.version ?? 4,
      attentionRequired: false,
      items: [
        {
          itemId: ITEM,
          label: '냉장고 온도 확인',
          status: opts.status ?? 'missing',
          assigneeId: 'staff-a',
          evidenceRule: {
            allowedKinds: opts.kinds ?? ['photo', 'acknowledgment'],
            minimumCount: 1,
            acknowledgmentRequired: false,
          },
          evidence: (opts.evidence ?? []).map((row) => ({
            evidenceRef: row.ref,
            kind: row.kind,
            activeAssignment: row.activeAssignment ?? true,
          })),
        },
      ],
    },
  };
}

type Mine = { id: string; status: string; captured_at?: string }[];

function stubFetch(opts: {
  session: ReturnType<typeof makeSession>;
  mine?: Mine;
  onPost?: (url: string, body: Record<string, unknown>) => void;
}) {
  const requested: string[] = [];
  vi.stubGlobal('fetch', async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    if (init?.method === 'POST') {
      opts.onPost?.(url, JSON.parse(String(init.body)) as Record<string, unknown>);
      return Response.json(opts.session);
    }
    requested.push(url);
    if (url.startsWith('/api/manual-checks/mine')) {
      return Response.json({ items: opts.mine ?? [] });
    }
    return Response.json(opts.session);
  });
  return requested;
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe('직원 — 본인이 올린 사진을 항목에 제출', () => {
  it('사진 목록은 누를 때만 불러오고, 고른 사진은 서버 보관 참조만으로 제출한다', async () => {
    const posts: { url: string; body: Record<string, unknown> }[] = [];
    const requested = stubFetch({
      session: makeSession(),
      mine: [{ id: CHECK, status: 'received', captured_at: '2026-07-15T08:50:00+09:00' }],
      onPost: (url, body) => posts.push({ url, body }),
    });
    render(<InspectionSession sessionId={SESSION} storeId={STORE} canSubmitEvidence />);
    await screen.findByText('냉장고 온도 확인');
    expect(requested.some((url) => url.startsWith('/api/manual-checks/mine'))).toBe(false);

    fireEvent.click(screen.getByRole('button', { name: '내 사진에서 고르기' }));
    const select = await screen.findByRole('combobox', { name: '제출할 사진' });
    fireEvent.change(select, { target: { value: CHECK } });
    fireEvent.click(screen.getByRole('button', { name: '사진 제출' }));

    await waitFor(() => expect(posts).toHaveLength(1));
    expect(posts[0].url).toBe(
      `/api/operations/sessions/${SESSION}/items/${ITEM}/evidence?storeId=${STORE}`,
    );
    expect(posts[0].body).toEqual({
      expectedVersion: 4,
      evidenceRef: `manual-check:${CHECK}`,
      kind: 'photo',
      targetStatus: 'uncertain',
      deterministicCheckRefs: [],
      purpose: 'operation_evidence',
    });
    for (const forbidden of ['visionConfidence', 'visionJudgmentRef', 'contentSha256', 'observedAt']) {
      expect(posts[0].body).not.toHaveProperty(forbidden);
    }
  });

  it('이미 낸 사진과 재확인·불합격이 된 사진은 고르는 목록에 없다', async () => {
    stubFetch({
      session: makeSession({
        evidence: [{ ref: `manual-check:${CHECK}`, kind: 'photo' }],
      }),
      mine: [
        { id: CHECK, status: 'received' },
        { id: OTHER_CHECK, status: 'INVALID' },
        { id: 'cccccccc-cccc-4ccc-8ccc-cccccccccccc', status: 'FAIL' },
        { id: 'dddddddd-dddd-4ddd-8ddd-dddddddddddd', status: 'received' },
      ],
    });
    render(<InspectionSession sessionId={SESSION} storeId={STORE} canSubmitEvidence />);
    await screen.findByText('냉장고 온도 확인');
    fireEvent.click(screen.getByRole('button', { name: '내 사진에서 고르기' }));
    const select = await screen.findByRole('combobox', { name: '제출할 사진' });
    const values = within(select)
      .getAllByRole('option')
      .map((option) => (option as HTMLOptionElement).value)
      .filter((value) => value !== '');
    expect(values).toEqual(['dddddddd-dddd-4ddd-8ddd-dddddddddddd']);
  });

  it('고른 사진이 없으면 제출 버튼이 막혀 있다', async () => {
    stubFetch({ session: makeSession(), mine: [{ id: CHECK, status: 'received' }] });
    render(<InspectionSession sessionId={SESSION} storeId={STORE} canSubmitEvidence />);
    await screen.findByText('냉장고 온도 확인');
    fireEvent.click(screen.getByRole('button', { name: '내 사진에서 고르기' }));
    await screen.findByRole('combobox', { name: '제출할 사진' });
    expect((screen.getByRole('button', { name: '사진 제출' }) as HTMLButtonElement).disabled).toBe(true);
  });

  it('사진 목록을 불러오지 못하면 목록이 비었다고 말하지 않고 실패를 말한다', async () => {
    vi.stubGlobal('fetch', async (input: RequestInfo | URL) => {
      if (String(input).startsWith('/api/manual-checks/mine')) return new Response('x', { status: 502 });
      return Response.json(makeSession());
    });
    render(<InspectionSession sessionId={SESSION} storeId={STORE} canSubmitEvidence />);
    await screen.findByText('냉장고 온도 확인');
    fireEvent.click(screen.getByRole('button', { name: '내 사진에서 고르기' }));
    expect(await screen.findByText(/사진 목록을 불러오지 못했습니다/)).toBeTruthy();
    expect(screen.queryByText(/올린 사진이 없습니다/)).toBeNull();
  });

  it('사진과 확인이 함께 필요한 항목의 확인은 완료가 아니라 판정 대기로 보낸다', async () => {
    const posts: Record<string, unknown>[] = [];
    stubFetch({ session: makeSession(), onPost: (_url, body) => posts.push(body) });
    render(<InspectionSession sessionId={SESSION} storeId={STORE} canSubmitEvidence />);
    fireEvent.click(await screen.findByRole('button', { name: '확인했습니다' }));
    await waitFor(() => expect(posts).toHaveLength(1));
    expect(posts[0]).toMatchObject({ kind: 'acknowledgment', targetStatus: 'uncertain' });
  });

  it('확인만 필요한 항목은 지금처럼 완료로 보낸다', async () => {
    const posts: Record<string, unknown>[] = [];
    stubFetch({
      session: makeSession({ kinds: ['acknowledgment'] }),
      onPost: (_url, body) => posts.push(body),
    });
    render(<InspectionSession sessionId={SESSION} storeId={STORE} canSubmitEvidence />);
    fireEvent.click(await screen.findByRole('button', { name: '확인했습니다' }));
    await waitFor(() => expect(posts).toHaveLength(1));
    expect(posts[0]).toMatchObject({ kind: 'acknowledgment', targetStatus: 'done' });
    expect(screen.queryByRole('button', { name: '내 사진에서 고르기' })).toBeNull();
  });

  it('사진만 필요한 항목에는 확인 버튼 없이 사진 고르기만 있다', async () => {
    stubFetch({ session: makeSession({ kinds: ['photo'] }) });
    render(<InspectionSession sessionId={SESSION} storeId={STORE} canSubmitEvidence />);
    await screen.findByText('냉장고 온도 확인');
    expect(screen.getByRole('button', { name: '내 사진에서 고르기' })).toBeTruthy();
    expect(screen.queryByRole('button', { name: '확인했습니다' })).toBeNull();
  });

  it('점주 권한만 있는 사람에게는 사진 제출 자리가 없다', async () => {
    stubFetch({ session: makeSession() });
    render(<InspectionSession sessionId={SESSION} storeId={STORE} canManage />);
    await screen.findByText('냉장고 온도 확인');
    expect(screen.queryByRole('button', { name: '내 사진에서 고르기' })).toBeNull();
  });
});

describe('점주 — 사진을 보고 통과·불합격 판정', () => {
  const attached = { evidence: [{ ref: `manual-check:${CHECK}`, kind: 'photo' }], status: 'uncertain' };

  it('통과는 판정 요청 하나만 보내고 판정 근거 필드는 보내지 않는다', async () => {
    const posts: { url: string; body: Record<string, unknown> }[] = [];
    stubFetch({ session: makeSession(attached), onPost: (url, body) => posts.push({ url, body }) });
    render(<InspectionSession sessionId={SESSION} storeId={STORE} canManage />);
    await screen.findByText('냉장고 온도 확인');
    expect(screen.getByRole('button', { name: '사진 보기' })).toBeTruthy();

    fireEvent.click(screen.getByRole('button', { name: '통과' }));
    await waitFor(() => expect(posts).toHaveLength(1));
    expect(posts[0].url).toBe(
      `/api/operations/sessions/${SESSION}/items/${ITEM}/evidence-decisions?storeId=${STORE}`,
    );
    expect(posts[0].body).toEqual({
      expectedVersion: 4,
      evidenceRef: `manual-check:${CHECK}`,
      decision: 'pass',
      idempotencyKey: `decide-${SESSION}-${ITEM}-${CHECK}-pass`,
    });
  });

  it('불합격은 사유 없이 보내지 않고, 사유를 쓰면 note 로 보낸다', async () => {
    const posts: Record<string, unknown>[] = [];
    stubFetch({ session: makeSession(attached), onPost: (_url, body) => posts.push(body) });
    render(<InspectionSession sessionId={SESSION} storeId={STORE} canManage />);
    await screen.findByText('냉장고 온도 확인');

    fireEvent.click(screen.getByRole('button', { name: '불합격' }));
    expect(await screen.findByText(/불합격 사유를 입력해 주세요/)).toBeTruthy();
    expect(posts).toHaveLength(0);

    fireEvent.change(screen.getByRole('textbox', { name: '직원에게 보이는 사유' }), {
      target: { value: '온도계가 보이지 않습니다.' },
    });
    fireEvent.click(screen.getByRole('button', { name: '불합격' }));
    await waitFor(() => expect(posts).toHaveLength(1));
    expect(posts[0]).toMatchObject({
      decision: 'fail',
      note: '온도계가 보이지 않습니다.',
      evidenceRef: `manual-check:${CHECK}`,
    });
  });

  it('판정이 끝난 항목, 사진이 없는 항목, 인수인계 전 사진에는 판정 버튼이 없다', async () => {
    for (const session of [
      makeSession({ ...attached, status: 'done' }),
      makeSession({ ...attached, status: 'rejected' }),
      makeSession({ status: 'uncertain' }),
      makeSession({
        status: 'uncertain',
        evidence: [{ ref: `manual-check:${CHECK}`, kind: 'photo', activeAssignment: false }],
      }),
      makeSession({
        status: 'uncertain',
        evidence: [{ ref: 'evidence:ack-1', kind: 'acknowledgment' }],
      }),
    ]) {
      stubFetch({ session });
      const view = render(<InspectionSession sessionId={SESSION} storeId={STORE} canManage />);
      await screen.findByText('냉장고 온도 확인');
      expect(screen.queryByRole('button', { name: '통과' })).toBeNull();
      expect(screen.queryByRole('button', { name: '불합격' })).toBeNull();
      view.unmount();
    }
  });

  it('같은 항목에 사진이 여러 장이면 가장 최근 사진을 판정한다', async () => {
    const posts: Record<string, unknown>[] = [];
    stubFetch({
      session: makeSession({
        status: 'uncertain',
        evidence: [
          { ref: `manual-check:${OTHER_CHECK}`, kind: 'photo' },
          { ref: `manual-check:${CHECK}`, kind: 'photo' },
        ],
      }),
      onPost: (_url, body) => posts.push(body),
    });
    render(<InspectionSession sessionId={SESSION} storeId={STORE} canManage />);
    await screen.findByText('냉장고 온도 확인');
    fireEvent.click(screen.getByRole('button', { name: '통과' }));
    await waitFor(() => expect(posts).toHaveLength(1));
    expect(posts[0].evidenceRef).toBe(`manual-check:${CHECK}`);
  });

  it('현재 담당자에게 낸 사진인지 서버가 알려 주지 않으면 판정 대상으로 보지 않는다', async () => {
    stubFetch({
      session: {
        data: {
          ...makeSession({ status: 'uncertain' }).data,
          items: [
            {
              ...makeSession({ status: 'uncertain' }).data.items[0],
              // 서버가 담당 여부를 알려 주지 않은 응답을 흉내 내려고 필드를 일부러 뺀다.
              evidence: [{ evidenceRef: `manual-check:${CHECK}`, kind: 'photo' }] as never,
            },
          ],
        },
      },
    });
    render(<InspectionSession sessionId={SESSION} storeId={STORE} canManage />);
    await screen.findByText('냉장고 온도 확인');
    expect(screen.queryByRole('button', { name: '통과' })).toBeNull();
  });

  it('직원과 감사 역할에는 판정 버튼이 없다', async () => {
    stubFetch({ session: makeSession(attached) });
    render(<InspectionSession sessionId={SESSION} storeId={STORE} canSubmitEvidence />);
    await screen.findByText('냉장고 온도 확인');
    expect(screen.queryByRole('button', { name: '통과' })).toBeNull();
    expect(screen.queryByRole('button', { name: '불합격' })).toBeNull();
  });

  it('판정 요청이 409 이면 낡음을 알리고 다시 불러온다', async () => {
    let gets = 0;
    vi.stubGlobal('fetch', async (_input: RequestInfo | URL, init?: RequestInit) => {
      if (init?.method === 'POST') return new Response('{}', { status: 409 });
      gets += 1;
      return Response.json(makeSession(attached));
    });
    render(<InspectionSession sessionId={SESSION} storeId={STORE} canManage />);
    await screen.findByText('냉장고 온도 확인');
    fireEvent.click(screen.getByRole('button', { name: '통과' }));
    expect(await screen.findByText(/선행 항목 또는 점검 상태가 바뀌었습니다/)).toBeTruthy();
    expect(gets).toBeGreaterThanOrEqual(2);
  });
});
