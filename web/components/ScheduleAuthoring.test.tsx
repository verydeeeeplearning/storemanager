/**
 * 근무표 작성의 **렌더와 제출** (PLAN_54 C6 Phase 4 · x4 하네스).
 *
 * 🔴 이 화면이 생기기 전까지 `POST /api/schedules/cycles` 와 `.../drafts` 는 소비자가
 *    0건이었다 — 첫 소비자가 결함을 다 떠안는 자리다.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ScheduleAuthoring } from './ScheduleAuthoring';
import type { ScheduleCycleView } from '@/lib/ops-deep';

const STORE = '00000000-0000-4000-8000-000000000001';

function cycle(overrides: Partial<ScheduleCycleView> = {}): ScheduleCycleView {
  return {
    id: 'c1',
    weekStart: '2026-07-13',
    status: 'planning',
    currentDraftVersion: 0,
    inputDeadline: null,
    ...overrides,
  };
}

const MEMBERS = {
  status: 'ok',
  items: [{ assignee_id: 'staff-1', role: 'staff', is_self: false, name: '김근무' }],
};

type Sent = { url: string; init?: RequestInit };

function stubFetch(writeStatus = 201) {
  const sent: Sent[] = [];
  vi.stubGlobal('fetch', async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    sent.push({ url, init });
    if (url.startsWith('/api/assignable-members')) {
      return { ok: true, status: 200, json: async () => MEMBERS };
    }
    return { ok: writeStatus < 300, status: writeStatus, json: async () => ({}) };
  });
  return sent;
}

beforeEach(() => {
  // 🔒 성공하면 화면이 서버 렌더를 다시 읽는다 — jsdom 에 `reload` 가 없어 스텁한다.
  Object.defineProperty(window, 'location', {
    configurable: true,
    value: { ...window.location, reload: vi.fn() },
  });
});

afterEach(() => {
  vi.unstubAllGlobals();
});

/** 🔒 시계를 고정한다 — 고를 수 있는 주가 오늘에 달려 있다. */
function renderAt(iso: string, cycles: readonly ScheduleCycleView[]) {
  vi.setSystemTime(new Date(iso));
  const view = render(<ScheduleAuthoring cycles={cycles} storeId={STORE} />);
  vi.useRealTimers();
  return view;
}

describe('ScheduleAuthoring — 주기 만들기', () => {
  it('🔴 주기가 없으면 그것이 직원 입력을 막고 있다고 말한다', () => {
    vi.useFakeTimers();
    stubFetch();
    renderAt('2026-07-15T03:00:00Z', []);
    expect(screen.getByText(/주기를 만들어야 직원이 근무 가능 입력을 낼 수 있습니다/)).toBeTruthy();
  });

  it('🔒 월요일만 고를 수 있다 — 주기 테이블이 `isodow=1` 을 CHECK 로 건다', () => {
    vi.useFakeTimers();
    stubFetch();
    renderAt('2026-07-15T03:00:00Z', []);
    const options = [...screen.getByLabelText('어느 주를 만들까요').querySelectorAll('option')];
    expect(options.map((option) => option.getAttribute('value'))).toEqual([
      '2026-07-13', '2026-07-20', '2026-07-27', '2026-08-03',
    ]);
  });

  it('이미 있는 주는 고를 수 없다 — 같은 주를 두 번 만들 수 없다', () => {
    vi.useFakeTimers();
    stubFetch();
    renderAt('2026-07-15T03:00:00Z', [cycle()]);
    const values = [...screen.getByLabelText('어느 주를 만들까요').querySelectorAll('option')]
      .map((option) => option.getAttribute('value'));
    expect(values).not.toContain('2026-07-13');
    // 있는 주기는 상태 어휘로 보인다.
    expect(screen.getByText(/입력 받는 중/)).toBeTruthy();
  });

  it('만들면 정확한 본문을 보낸다', async () => {
    vi.useFakeTimers();
    const sent = stubFetch();
    renderAt('2026-07-15T03:00:00Z', []);
    fireEvent.click(screen.getByRole('button', { name: '근무 주기 만들기' }));

    await waitFor(() => expect(sent.some((call) => call.url === '/api/schedules/cycles')).toBe(true));
    const call = sent.find((item) => item.url === '/api/schedules/cycles');
    expect(JSON.parse(String(call?.init?.body))).toEqual({
      store_id: STORE,
      week_start: '2026-07-13',
      timezone: 'Asia/Seoul',
      idempotency_key: `cycle:${STORE}:2026-07-13`,
    });
  });

  it('🔒 409 는 "이미 있다" 이지 장애가 아니다', async () => {
    vi.useFakeTimers();
    stubFetch(409);
    renderAt('2026-07-15T03:00:00Z', []);
    fireEvent.click(screen.getByRole('button', { name: '근무 주기 만들기' }));
    expect(await screen.findByText(/그 주의 근무 주기는 이미 있습니다/)).toBeTruthy();
  });
});

describe('ScheduleAuthoring — 초안 만들기', () => {
  it('입력을 받는 주기가 없으면 초안 자리를 열지 않는다', () => {
    vi.useFakeTimers();
    stubFetch();
    renderAt('2026-07-15T03:00:00Z', [cycle({ status: 'confirmed' })]);
    expect(screen.getByText(/입력을 받는 중인 주기가 없습니다/)).toBeTruthy();
    expect(screen.queryByRole('button', { name: '초안 만들기' })).toBeNull();
  });

  it('🔒 배정 대상은 상류가 준 사람만이다 — 이름을 손으로 적게 하지 않는다', async () => {
    vi.useFakeTimers();
    stubFetch();
    renderAt('2026-07-15T03:00:00Z', [cycle()]);
    fireEvent.click(await screen.findByRole('button', { name: '배정 한 줄 추가' }));
    expect(screen.getByRole('option', { name: '김근무' })).toBeTruthy();
  });

  it('초안을 만들면 화면이 든 버전과 `missing` 근거로 보낸다', async () => {
    vi.useFakeTimers();
    const sent = stubFetch();
    renderAt('2026-07-15T03:00:00Z', [cycle({ currentDraftVersion: 2 })]);

    fireEvent.click(await screen.findByRole('button', { name: '배정 한 줄 추가' }));
    fireEvent.change(screen.getByRole('combobox', { name: /담당자/ }), {
      target: { value: 'staff-1' },
    });
    fireEvent.click(screen.getByRole('button', { name: '초안 만들기' }));

    await waitFor(() =>
      expect(sent.some((call) => call.url === '/api/schedules/cycles/c1/drafts')).toBe(true),
    );
    const body = JSON.parse(
      String(sent.find((call) => call.url === '/api/schedules/cycles/c1/drafts')?.init?.body),
    );
    // 🔒 CAS 가 지키는 값이다 — 0 으로 접으면 남의 초안을 덮어쓴다.
    expect(body.expected_version).toBe(2);
    expect(body.assignments).toHaveLength(1);
    // 🔒 서버가 제출을 찾아 `employee_submission` 으로 올려 준다. 화면이 주장하면 422 다.
    expect(body.assignments[0].availability_basis).toBe('missing');
    expect(body.assignments[0].start_at).toBe('2026-07-13T09:00:00+09:00');
    expect(body.ruleset_version).toBe('f03.labor-constraints.v1');
  });

  it.each(['draft_ready', 'approval_required'] as const)(
    '직원 응답이 달라진 %s 주기의 새 초안을 현재 버전으로 작성한다',
    async (status) => {
      vi.useFakeTimers();
      const sent = stubFetch();
      renderAt('2026-07-15T03:00:00Z', [cycle({ status, currentDraftVersion: 2 })]);
      fireEvent.click(await screen.findByRole('button', { name: '배정 한 줄 추가' }));
      fireEvent.change(screen.getByRole('combobox', { name: /담당자/ }), {
        target: { value: 'staff-1' },
      });
      fireEvent.click(screen.getByRole('button', { name: '초안 만들기' }));
      await waitFor(() => expect(sent.some((call) =>
        call.url === '/api/schedules/cycles/c1/drafts')).toBe(true));
      const call = sent.find((item) => item.url === '/api/schedules/cycles/c1/drafts');
      expect(JSON.parse(String(call?.init?.body)).expected_version).toBe(2);
      expect(window.location.reload).toHaveBeenCalledOnce();
    },
  );

  it('🔒 담당자를 안 고르면 낼 수 없다', async () => {
    vi.useFakeTimers();
    stubFetch();
    renderAt('2026-07-15T03:00:00Z', [cycle()]);
    fireEvent.click(await screen.findByRole('button', { name: '배정 한 줄 추가' }));
    const button = screen.getByRole('button', { name: '초안 만들기' }) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
    expect(screen.getByText(/누구를 배정할지 골라 주세요/)).toBeTruthy();
  });

  it('🔒 확정 버튼을 만들지 않는다 — 그 배선은 아직 없다', async () => {
    vi.useFakeTimers();
    stubFetch();
    renderAt('2026-07-15T03:00:00Z', [cycle()]);
    await screen.findByRole('button', { name: '배정 한 줄 추가' });
    expect(screen.queryByRole('button', { name: /확정/ })).toBeNull();
  });

  it('🔒 법정 위반을 화면이 미리 판정하지 않는다고 말한다', () => {
    vi.useFakeTimers();
    stubFetch();
    renderAt('2026-07-15T03:00:00Z', [cycle()]);
    expect(screen.getByText(/이 화면은 미리 판정하지 않습니다/)).toBeTruthy();
  });
});
