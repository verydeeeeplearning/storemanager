/**
 * 근태 예외 검토 — **표에 사람 이름이 뜨는가** (2026-08-27 리메디에이션).
 *
 * ## 🔴 무엇이 있었나 (라이브 실측 2026-08-27)
 *
 * `직원` 열에 `eeb510c7-bb03-5e52-ab31-764651974003` 이 그대로 찍혔다. 바로 위의
 * `StoreAttendanceLedger` 는 같은 화면에서 **최민지·박준호**를 제대로 쓰고 있었으므로,
 * 점주는 한 화면에서 같은 사람을 두 가지로 보게 됐다 — 위에서는 이름, 아래에서는 uuid.
 *
 * 근태 행의 주인은 **인증 주체 id** 이고 명부(`/api/members`)는 그 값을 일부러 싣지
 * 않는다(C4 Phase 6 privacy 단언). 이름은 `/api/assignable-members` 가 준다 — 원장이
 * 이미 그렇게 하고 있었는데 이 구획만 그 호출을 하지 않았다.
 *
 * 🔒 **이름이 없어도 표는 뜬다.** 이름을 못 받았다고 예외를 감추면 부수적인 문 하나가
 *    급여에 닿는 주된 정보를 통째로 가린다(원장과 같은 규칙).
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { LaborCorrectionSection } from './LaborCorrectionSection';

vi.mock('next/navigation', () => ({ useRouter: () => ({ refresh: () => {} }) }));

afterEach(() => {
  vi.unstubAllGlobals();
});

const STORE = '22222222-2222-4222-8222-222222222222';
/** 🔒 라이브에서 실제로 관측한 값이다 — 이 uuid 가 화면에 그대로 나오던 것이 결함이다. */
const CHOI = 'eeb510c7-bb03-5e52-ab31-764651974003';
const PARK = '3b750b4d-a174-5b23-b308-8bae0e625e1d';

/**
 * 🔒 **백엔드 봉투에서 출발한다.** 뷰 객체를 손으로 지어 넣으면 파서가 버리는 필드를
 *    테스트가 대신 채워 주게 되고, 그때 초록은 화면이 아니라 픽스처에 대한 진술이 된다
 *    ([[empty-table-hides-a-false-green]]). 아래 모양은 라이브 응답 그대로다.
 */
const EXCEPTIONS = {
  data: {
    store_id: STORE,
    date_from: '2026-08-01',
    date_to: '2026-08-31',
    normal_records_folded: true,
    employee_fault_inference: false,
    normal_hidden_count: 5,
    exceptions: [
      {
        record_ref: 'state:attendance_records:78091c1f-970b-411f-9432-d6f1917a04ba',
        work_date: '2026-08-25',
        staff_id: CHOI,
        type: 'early',
        status: 'early_leave',
        deterministic_basis: { late_minutes: 0, early_minutes: 120 },
        payroll_impact: true,
        employee_fault_confirmed: false,
        correction: null,
      },
      {
        record_ref: 'state:attendance_records:75078d1c-2af8-4e9a-8602-3c58e2b94256',
        work_date: '2026-08-26',
        staff_id: PARK,
        type: 'late',
        status: 'late',
        deterministic_basis: { late_minutes: 60, early_minutes: 0 },
        payroll_impact: true,
        employee_fault_confirmed: false,
        correction: null,
      },
    ],
  },
};

const MEMBERS = {
  status: 'ok',
  items: [
    { assignee_id: CHOI, name: '최민지', role: 'staff', is_self: false },
    { assignee_id: PARK, name: '박준호', role: 'staff', is_self: false },
  ],
};

function stubFetch(members: unknown = MEMBERS, membersOk = true) {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes('/api/assignable-members')) {
        return new Response(JSON.stringify(members), {
          status: membersOk ? 200 : 500,
          headers: { 'content-type': 'application/json' },
        });
      }
      return new Response(JSON.stringify(EXCEPTIONS), {
        status: 200,
        headers: { 'content-type': 'application/json' },
      });
    }),
  );
}

describe('근태 예외 검토 — 직원 열', () => {
  it('uuid 가 아니라 이름을 보여 준다', async () => {
    stubFetch();
    render(<LaborCorrectionSection storeId={STORE} month="2026-08" />);

    // 🔴 고치기 전에는 이 두 줄이 빨갛다.
    expect(await screen.findByText('최민지')).toBeTruthy();
    expect(screen.getByText('박준호')).toBeTruthy();
  });

  it('사람이 읽을 수 없는 식별자를 화면에 남기지 않는다', async () => {
    stubFetch();
    render(<LaborCorrectionSection storeId={STORE} month="2026-08" />);
    await screen.findByText('최민지');

    // 🔒 이름 옆에 uuid 를 덧붙이는 것으로는 고쳐지지 않는다 — 열이 여전히 못 읽힌다.
    expect(screen.queryByText(CHOI)).toBeNull();
    expect(screen.queryByText(PARK)).toBeNull();
  });

  it('이름을 못 받아도 예외 표는 그대로 뜬다', async () => {
    // ⚠️ 부수적인 문 하나가 급여에 닿는 주된 정보를 가리면 안 된다.
    stubFetch(null, false);
    render(<LaborCorrectionSection storeId={STORE} month="2026-08" />);

    await waitFor(() => expect(screen.getByText('2026-08-25')).toBeTruthy());
    // 이름이 없으면 최후 수단으로 식별자를 쓴다 — 빈 칸보다 낫다.
    expect(screen.getByText(CHOI)).toBeTruthy();
  });

  it('명부에 없는 사람도 행을 잃지 않는다', async () => {
    // 🔒 조인 키가 안 맞으면 0건이 조용히 돌아온다 — 행이 사라지면 그 사람은
    //    근태 예외가 없는 것으로 보인다.
    stubFetch({ status: 'ok', items: [MEMBERS.items[0]] });
    render(<LaborCorrectionSection storeId={STORE} month="2026-08" />);

    expect(await screen.findByText('최민지')).toBeTruthy();
    expect(screen.getByText(PARK)).toBeTruthy();
  });
});

describe('근태 예외 검토 - 기록 없음 후보 (P71-F020)', () => {
  it('확정 근무에 기록이 없는 후보를 결근이 아닌 확인 필요로 보이고 정정 버튼을 만들지 않는다', async () => {
    const withCandidate = {
      data: {
        ...EXCEPTIONS.data,
        exceptions: [
          {
            record_ref: 'state:shifts:3b750b4d-a174-5b23-b308-8bae0e625e1d',
            shift_ref: 'state:shifts:3b750b4d-a174-5b23-b308-8bae0e625e1d',
            candidate_basis: 'committed_shift_without_record',
            work_date: '2026-08-27',
            staff_id: CHOI,
            type: 'missing_in_or_record',
            status: 'record_missing',
            deterministic_basis: { late_minutes: 0, early_minutes: 0, planned_hours: 8, worked_hours: 0 },
            payroll_impact: true,
            employee_fault_confirmed: false,
            correction: null,
          },
        ],
      },
    };
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) =>
        new Response(
          JSON.stringify(String(input).includes('/api/assignable-members') ? MEMBERS : withCandidate),
          { status: 200, headers: { 'content-type': 'application/json' } },
        ),
      ),
    );
    render(<LaborCorrectionSection storeId={STORE} month="2026-08" />);

    expect(await screen.findByText('기록 누락 · 확인 필요')).toBeTruthy();
    expect(screen.getByText(/확정 근무가 있었는데 출퇴근 기록이 없어요/)).toBeTruthy();
    expect(screen.queryByText(/결근/)).toBeNull();
    expect(screen.queryByRole('button', { name: /정정 검토/ })).toBeNull();
  });
});

describe("근태 예외 검토 — '기록 없음' 후보에서 기록 열기", () => {
  const SHIFT = '9b1d4f5e-6c7a-4d8b-9e0f-1a2b3c4d5e6f';
  const CANDIDATE = {
    record_ref: `state:shifts:${SHIFT}`,
    shift_ref: `state:shifts:${SHIFT}`,
    candidate_basis: 'committed_shift_without_record',
    work_date: '2026-08-20',
    staff_id: CHOI,
    type: 'missing_in_or_record',
    status: 'record_missing',
    deterministic_basis: { late_minutes: 0, early_minutes: 0 },
    payroll_impact: true,
    employee_fault_confirmed: false,
    correction: null,
  };

  function stubWithCandidate() {
    const calls: Array<{ url: string; body?: unknown }> = [];
    let opened = false;
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url.includes('/api/assignable-members')) {
          return new Response(JSON.stringify(MEMBERS), { status: 200 });
        }
        if (url.includes('/api/attendance/records/open-from-shift')) {
          calls.push({ url, body: JSON.parse(String(init?.body)) });
          opened = true;
          return new Response(JSON.stringify({ status: 'created' }), { status: 201 });
        }
        const rows = opened
          ? [{ ...CANDIDATE, record_ref: 'state:attendance_records:aaaa', candidate_basis: null, shift_ref: null }]
          : [CANDIDATE];
        return new Response(
          JSON.stringify({ data: { ...EXCEPTIONS.data, exceptions: rows } }),
          { status: 200 },
        );
      }),
    );
    return calls;
  }

  it('후보 행에만 기록 열기 버튼이 있고, 누르면 근무 id 만 보낸다', async () => {
    const calls = stubWithCandidate();
    render(<LaborCorrectionSection storeId={STORE} month="2026-08" />);
    const button = await screen.findByRole('button', { name: '기록 열기' });
    fireEvent.click(button);

    await waitFor(() => expect(calls).toHaveLength(1));
    expect(calls[0]?.body).toEqual({ storeId: STORE, shiftId: SHIFT });
    // 열린 뒤에는 기록 행이 있는 예외로 바뀌어 버튼이 사라진다.
    await waitFor(() => expect(screen.queryByRole('button', { name: '기록 열기' })).toBeNull());
  });

  it('기록 행이 있는 예외에는 기록 열기 버튼이 없다', async () => {
    stubFetch();
    render(<LaborCorrectionSection storeId={STORE} month="2026-08" />);
    await screen.findByText('최민지');
    expect(screen.queryByRole('button', { name: '기록 열기' })).toBeNull();
  });
});

describe('퇴근 누락 후보와 점주 입력 출처 (P71-F020)', () => {
  const SESSION = '99999999-9999-4999-8999-999999999999';
  const envelope = (exceptions: unknown[], extra: Record<string, unknown> = {}) => ({
    data: {
      store_id: STORE,
      date_from: '2026-08-01',
      date_to: '2026-08-31',
      normal_records_folded: true,
      employee_fault_inference: false,
      normal_hidden_count: 0,
      exceptions,
      ...extra,
    },
  });
  const candidate = {
    record_ref: `state:work_sessions:${SESSION}`,
    session_ref: `state:work_sessions:${SESSION}`,
    candidate_basis: 'clock_session_without_clock_out',
    work_date: '2026-08-25',
    staff_id: CHOI,
    actual_in: '2026-08-25T01:00:00+00:00',
    type: 'clock_out_missing',
    status: 'clock_out_missing',
    deterministic_basis: { late_minutes: 0, early_minutes: 0, planned_hours: 8, worked_hours: 0 },
    payroll_impact: true,
    employee_fault_confirmed: false,
    entry_provenance: null,
    correction: null,
  };

  it('퇴근 누락을 무단 이탈로 쓰지 않고 세션 id만으로 닫는 요청을 보낸다', async () => {
    const calls: Array<{ url: string; body: Record<string, unknown> }> = [];
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url.startsWith('/api/assignable-members')) return Response.json({ items: [] });
        if (init?.method === 'POST') {
          calls.push({ url, body: JSON.parse(String(init.body)) });
          return Response.json({ status: 'closed' }, { status: 201 });
        }
        return Response.json(envelope([candidate]));
      }),
    );
    render(<LaborCorrectionSection storeId={STORE} month="2026-08" />);
    expect(await screen.findByText(/출근만 기록되고 퇴근이 없어요/)).toBeTruthy();
    expect(screen.queryByText(/무단/)).toBeNull();

    fireEvent.click(screen.getByText('퇴근 시각 입력'));
    fireEvent.change(screen.getByLabelText('퇴근 시각 (한국 시간)'), { target: { value: '2026-08-25T18:00' } });
    fireEvent.change(screen.getByLabelText('입력 사유 (확인한 내용)'), { target: { value: '직원이 알려 왔습니다' } });
    fireEvent.click(screen.getByText('퇴근 시각으로 닫기'));

    await waitFor(() => expect(calls).toHaveLength(1));
    expect(calls[0].url).toBe(`/api/attendance/sessions/${SESSION}/close`);
    expect(calls[0].body).toEqual({
      storeId: STORE,
      actualOut: '2026-08-25T18:00:00+09:00',
      breakMinutes: 0,
      reason: '직원이 알려 왔습니다',
    });
  });

  it('사유 없이는 요청하지 않는다', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, _init?: RequestInit) =>
      String(input).startsWith('/api/assignable-members')
        ? Response.json({ items: [] })
        : Response.json(envelope([candidate])),
    );
    vi.stubGlobal('fetch', fetchMock);
    render(<LaborCorrectionSection storeId={STORE} month="2026-08" />);
    fireEvent.click(await screen.findByText('퇴근 시각 입력'));
    fireEvent.change(screen.getByLabelText('퇴근 시각 (한국 시간)'), { target: { value: '2026-08-25T18:00' } });
    fireEvent.click(screen.getByText('퇴근 시각으로 닫기'));
    expect(await screen.findByText(/입력 사유를 모두 입력해 주세요/)).toBeTruthy();
    expect(fetchMock.mock.calls.some(([, init]) => init?.method === 'POST')).toBe(false);
  });

  it('점주가 직접 입력한 기록은 출처와 사유를 보이고 직원 기록은 보이지 않는다', async () => {
    const entered = {
      ...candidate,
      record_ref: 'state:attendance_records:78091c1f-970b-411f-9432-d6f1917a04ba',
      session_ref: undefined,
      candidate_basis: undefined,
      type: 'early',
      status: 'early_leave',
      entry_provenance: { kind: 'forgotten_clock_out', entered_by: CHOI, reason: '직원이 알려 왔습니다' },
    };
    const plain = { ...entered, record_ref: 'state:attendance_records:75078d1c-2af8-4e9a-8602-3c58e2b94256', work_date: '2026-08-26', entry_provenance: null };
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) =>
        String(input).startsWith('/api/assignable-members')
          ? Response.json({ items: [] })
          : Response.json(envelope([entered, plain], { manager_entered_count: 1 })),
      ),
    );
    render(<LaborCorrectionSection storeId={STORE} month="2026-08" />);
    const badges = await screen.findAllByTestId('entry-provenance');
    expect(badges).toHaveLength(1);
    expect(badges[0].textContent).toContain('점주가 퇴근 시각을 입력해 닫은 기록');
    expect(badges[0].textContent).toContain('직원이 알려 왔습니다');
    expect(screen.getByText(/점주가 직접 입력하거나 닫은 기록이 1건/)).toBeTruthy();
  });
});
