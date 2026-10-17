// @vitest-environment jsdom
/**
 * P71-F022 직원 '오늘 할 일' 카드의 완료 기록.
 *
 * 🔴 상류에 `PATCH /v1/staff-tasks/{id}` 와 BFF 가 이미 있었지만 직원 화면에는 누를 곳이
 *    없었다([[readers-without-a-writer]]). 이 파일은 카드의 버튼이 그 경로를 실제로 부르고,
 *    서버가 인정한 뒤에만 완료로 그리는지 확인한다.
 */
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { StaffToday } from './StaffToday';

vi.mock('./ManualCheckSubmit', () => ({ ManualCheckSubmit: () => null }));
vi.mock('./StaffManualCheckResults', () => ({ StaffManualCheckResults: () => null }));

const STORE = '1a2b3c4d-0000-4000-8000-000000000001';
const TASK_ID = '2b3c4d5e-0000-4000-8000-000000000002';

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function task(over: Record<string, unknown> = {}) {
  return {
    id: TASK_ID, assignee_id: 'staff-1', title: '오픈 점검', status: 'todo',
    due_at: '2026-10-10T14:59:00Z', evidence_ref: null,
    completed_at: null, completed_by: null, ...over,
  };
}

function envelope(tasks: unknown[]) {
  return {
    data: { business_date: '2026-10-10', tasks, manual_checks: [] },
    data_source_mode: 'LIVE',
    delivery_evidence_level: 'LOCAL_INTEGRATED',
    effect_capability: 'PROPOSAL_ONLY',
    source_evidence: [],
  };
}

type Call = { url: string; method: string; body: unknown };

/**
 * `dailyReplies` 를 읽을 때마다 하나씩 소비한다(마지막 것은 반복). `patch` 가 PATCH 응답이다.
 */
function stubApi(opts: {
  dailyReplies: Array<{ ok: boolean; body?: unknown }>;
  patch?: { ok: boolean; status: number; body: unknown };
}) {
  const calls: Call[] = [];
  let daily = 0;
  vi.stubGlobal('fetch', async (url: string, init?: RequestInit) => {
    const method = init?.method ?? 'GET';
    calls.push({ url, method, body: init?.body ? JSON.parse(String(init.body)) : undefined });
    if (url.startsWith('/api/stores')) {
      return {
        ok: true, status: 200,
        json: async () => ({ items: [{ id: STORE, name: '본점' }], default_store_id: STORE }),
      } as Response;
    }
    if (url.startsWith('/api/attendance/today')) {
      return { ok: false, status: 500, json: async () => ({}) } as Response;
    }
    if (url.startsWith('/api/operations/daily-status')) {
      const reply = opts.dailyReplies[Math.min(daily, opts.dailyReplies.length - 1)];
      daily += 1;
      return { ok: reply.ok, status: reply.ok ? 200 : 500, json: async () => reply.body ?? {} } as Response;
    }
    if (method === 'PATCH') {
      const patch = opts.patch ?? { ok: true, status: 200, body: { status: 'updated' } };
      return { ok: patch.ok, status: patch.status, json: async () => patch.body } as Response;
    }
    throw new Error(`unexpected fetch ${method} ${url}`);
  });
  return calls;
}

const patches = (calls: Call[]) => calls.filter((call) => call.method === 'PATCH');
const BUTTON = { name: '오픈 점검 완료 표시' };

describe('StaffToday — 오늘 할 일 완료 기록', () => {
  it('🔴 직원 카드의 완료 버튼은 본인 업무 id 로 PATCH 를 보내고, 서버 값을 다시 읽어 그린다', async () => {
    const calls = stubApi({
      dailyReplies: [
        { ok: true, body: envelope([task()]) },
        {
          ok: true,
          body: envelope([task({
            status: 'done', completed_by: 'staff-1', completed_at: '2026-10-10T05:05:00Z',
          })]),
        },
      ],
    });
    render(<StaffToday role="staff" />);

    fireEvent.click(await screen.findByRole('button', BUTTON));

    await waitFor(() => expect(patches(calls)).toHaveLength(1));
    expect(patches(calls)[0]).toMatchObject({
      url: `/api/staff-tasks/${TASK_ID}`, body: { status: 'done' },
    });
    expect(await screen.findByText(/담당자가 14:05에 완료 표시/)).toBeTruthy();
    expect(screen.queryByRole('button', BUTTON)).toBeNull();
    const dailyReads = calls.filter((call) => call.url.startsWith('/api/operations/daily-status'));
    expect(dailyReads).toHaveLength(2);
  });

  it('🔒 서버가 거절하면 완료로 그리지 않고 사유를 보여준다', async () => {
    const calls = stubApi({
      dailyReplies: [{ ok: true, body: envelope([task()]) }],
      patch: { ok: false, status: 403, body: { message: '본인에게 배정된 업무만 완료할 수 있습니다.' } },
    });
    render(<StaffToday role="staff" />);

    fireEvent.click(await screen.findByRole('button', BUTTON));

    expect((await screen.findByRole('alert')).textContent).toContain('본인에게 배정된 업무만');
    expect(screen.getByRole('button', BUTTON)).toBeTruthy();
    expect(calls.filter((call) => call.url.startsWith('/api/operations/daily-status'))).toHaveLength(1);
  });

  it('🔒 네트워크가 끊겨도 완료로 그리지 않고 다시 누를 수 있다', async () => {
    stubApi({ dailyReplies: [{ ok: true, body: envelope([task()]) }] });
    const base = globalThis.fetch;
    vi.stubGlobal('fetch', async (url: string, init?: RequestInit) => {
      if (init?.method === 'PATCH') throw new Error('offline');
      return base(url, init);
    });
    render(<StaffToday role="staff" />);

    fireEvent.click(await screen.findByRole('button', BUTTON));

    expect((await screen.findByRole('alert')).textContent).toContain('연결을 확인');
    expect((screen.getByRole('button', BUTTON) as HTMLButtonElement).disabled).toBe(false);
  });

  it('🔒 보내고 기다리는 동안에는 같은 카드를 한 번 더 보내지 않는다', async () => {
    const calls = stubApi({ dailyReplies: [{ ok: true, body: envelope([task()]) }] });
    let release: (value: Response) => void = () => undefined;
    const base = globalThis.fetch;
    vi.stubGlobal('fetch', (url: string, init?: RequestInit) => {
      if (init?.method === 'PATCH') {
        calls.push({ url, method: 'PATCH', body: JSON.parse(String(init.body)) });
        return new Promise<Response>((resolve) => { release = resolve; });
      }
      return base(url, init);
    });
    render(<StaffToday role="staff" />);

    const button = await screen.findByRole('button', BUTTON);
    fireEvent.click(button);
    fireEvent.click(button);

    await waitFor(() => expect(patches(calls)).toHaveLength(1));
    expect((button as HTMLButtonElement).disabled).toBe(true);
    release({ ok: true, status: 200, json: async () => ({ status: 'updated' }) } as Response);
  });

  it('이미 완료된 카드와 점주 계정에는 완료 버튼을 주지 않는다', async () => {
    stubApi({
      dailyReplies: [{
        ok: true,
        body: envelope([
          task({
            id: '3c4d5e6f-0000-4000-8000-000000000003', status: 'done',
            title: '마감 점검', evidence_ref: 'x',
          }),
        ]),
      }],
    });
    const { unmount } = render(<StaffToday role="staff" />);
    await screen.findByText('마감 점검');
    expect(screen.queryByRole('button', { name: /완료 표시/ })).toBeNull();
    unmount();

    stubApi({ dailyReplies: [{ ok: true, body: envelope([task()]) }] });
    render(<StaffToday role="owner" />);
    await screen.findByText('오픈 점검');
    expect(screen.queryByRole('button', { name: /완료 표시/ })).toBeNull();
  });

  it('완료는 기록됐는데 목록을 다시 읽지 못하면 기존 목록을 지우지 않고 알려 준다', async () => {
    stubApi({
      dailyReplies: [{ ok: true, body: envelope([task()]) }, { ok: false }],
    });
    render(<StaffToday role="staff" />);

    fireEvent.click(await screen.findByRole('button', BUTTON));

    expect((await screen.findByRole('alert')).textContent).toContain('목록을 다시 읽지 못했습니다');
    expect(screen.getByText('오픈 점검')).toBeTruthy();
  });
});
