/**
 * 매장 근태 목록 — 표 (PLAN_55 Phase C3 · 정본 `W-ATT`).
 *
 * ## 🔴 무엇이 있었나 (실측 2026-08-25)
 *
 * 근태는 **숫자를 세로로 비교하는 화면**이다. 누가 몇 분 늦었나, 확인할 것이 몇 건인가.
 * 그런데 우리는 그 셋을 `확인 필요 2건 · 기록 20건 · 지각 누계 34분` 이라는 **한 문장**
 * 으로 이어 붙여 카드에 넣고 있었다. 직원 8명이면 그 문장이 8줄 — 어느 직원의 지각이
 * 많은지 눈으로 못 고른다.
 *
 * 🔒 **일괄 승인은 여기에 두지 않는다.** 계획서 C3 은 *"정정·이의 table + bulk
 *    approve/reject"* 였지만, `app/ops/attendance/page.tsx` 가 코드 주석으로
 *    *"결근 확정은 급여에 영향을 준다 — 일괄 처리로 섞지 않는다"* 를 이미 못박고 있다.
 *    표는 만들고 일괄은 만들지 않는다. 이 단언이 그 결정을 고정한다.
 */
import { render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { StoreAttendanceLedger } from './StoreAttendanceLedger';

/**
 * 🔒 필드명과 **id 모양**은 `lib/attendance-history.ts` 파서가 정본이다.
 *    `id` 는 UUID 검사를 통과해야 하고(`att-1` 은 조용히 버려진다), 지각은
 *    `late_minutes` · 조퇴는 `early_minutes` 다. 한 글자 틀리면 **목록이 빈 채로
 *    성공**하고, 그 증상은 "표를 안 만들었다"와 구별되지 않는다.
 */
let seq = 0;
function row(overrides: Record<string, unknown> = {}) {
  seq += 1;
  return {
    id: `0000000${seq}-1111-4111-8111-111111111111`,
    staff_id: 'staff-1',
    work_date: '2026-08-03',
    status: 'late',
    late_minutes: 12,
    early_minutes: 0,
    ...overrides,
  };
}

function stub(rows: unknown[], members: unknown[] = []) {
  vi.stubGlobal('fetch', async (url: string) => {
    const body = String(url).startsWith('/api/attendance') ? { items: rows } : { items: members };
    return new Response(JSON.stringify(body), {
      status: 200,
      headers: { 'content-type': 'application/json' },
    });
  });
}

afterEach(() => vi.unstubAllGlobals());

describe('StoreAttendanceLedger — 직원별 근태가 표가 된다', () => {
  it('🔴 수치가 각자 열을 갖는다 — 한 문장에 이어 붙이지 않는다', async () => {
    stub([row(), row({ work_date: '2026-08-04', status: 'on_time', late_minutes: 0 })]);
    render(<StoreAttendanceLedger storeId="store-1" month="2026-08" />);

    await waitFor(() => expect(screen.getByRole('table')).toBeTruthy());
    for (const header of ['직원', '기록', '확인 필요', '지각 누계']) {
      expect(screen.getByRole('columnheader', { name: header }), `${header} 열이 없다`).toBeTruthy();
    }
  });

  it('🔴 지각 분이 자릿수 정렬 칸에 들어간다 — 안 그러면 8명을 못 비교한다', async () => {
    stub([row()]);
    render(<StoreAttendanceLedger storeId="store-1" month="2026-08" />);

    await waitFor(() => expect(screen.getByRole('table')).toBeTruthy());
    const cell = screen.getByRole('cell', { name: '12분' });
    expect(cell.getAttribute('data-numeric')).toBe('true');
    expect(cell.getAttribute('data-align')).toBe('right');
  });

  it('🔒 확인할 것이 있는 행은 열림으로 표시하지 않는다', async () => {
    stub([row()]);
    render(<StoreAttendanceLedger storeId="store-1" month="2026-08" />);

    await waitFor(() => expect(screen.getByRole('table')).toBeTruthy());
    const tr = screen.getByRole('cell', { name: 'staff-1' }).closest('tr');
    expect(tr?.getAttribute('data-unlocked')).toBe('false');
  });

  it('🔒 지각이 0이면 0분이 아니라 대시다 — 0은 "쟀는데 없음"으로 읽힌다', async () => {
    stub([row({ status: 'on_time', late_minutes: 0 })]);
    render(<StoreAttendanceLedger storeId="store-1" month="2026-08" />);

    await waitFor(() => expect(screen.getByRole('table')).toBeTruthy());
    const tr = screen.getByRole('cell', { name: 'staff-1' }).closest('tr');
    expect(tr?.querySelectorAll('td')[3]?.textContent).toBe('—');
  });

  it('🔒 일괄 처리 바를 만들지 않는다 — 결근 확정은 급여에 닿는다', async () => {
    stub([row(), row({ staff_id: 'staff-2' })]);
    const { container } = render(<StoreAttendanceLedger storeId="store-1" month="2026-08" />);

    await waitFor(() => expect(screen.getByRole('table')).toBeTruthy());
    expect(container.querySelector('.bulkbar')).toBeNull();
    expect(container.querySelectorAll('input[type="checkbox"]').length).toBe(0);
  });

  it('🔒 기록이 없으면 표를 만들지 않는다 — 머리만 있는 표는 고장으로 읽힌다', async () => {
    stub([]);
    render(<StoreAttendanceLedger storeId="store-1" month="2026-08" />);

    await waitFor(() =>
      expect(screen.getByText(/기록된 근태가 없습니다/)).toBeTruthy(),
    );
    expect(screen.queryByRole('table')).toBeNull();
  });

  it('🔒 못 읽은 것을 "기록 없음"으로 그리지 않는다', async () => {
    vi.stubGlobal('fetch', async () => new Response('', { status: 500 }));
    render(<StoreAttendanceLedger storeId="store-1" month="2026-08" />);

    await waitFor(() => expect(screen.getByText(/불러오지 못했습니다/)).toBeTruthy());
    expect(screen.queryByRole('table')).toBeNull();
  });
});
