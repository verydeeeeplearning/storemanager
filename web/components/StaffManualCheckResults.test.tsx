/**
 * 직원 본인의 점검 사진 판정과 재확인 사유 (P71-F016).
 *
 * 재확인은 제출한 다음 날에 붙는 일이 많다. 이 목록은 날짜가 아니라 본인 제출 기준이어야 하고,
 * 사유를 직원이 읽을 수 있는 문장으로 보여야 한다.
 */
import { render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { StaffManualCheckResults } from './StaffManualCheckResults';

const STORE = 'aaaaaaaa-1111-4111-8111-111111111111';

afterEach(() => vi.unstubAllGlobals());

function stubFetch(response: { ok: boolean; status: number; body?: unknown } | 'throw') {
  const calls: string[] = [];
  vi.stubGlobal('fetch', async (url: string) => {
    calls.push(url);
    if (response === 'throw') throw new Error('network');
    return { ok: response.ok, status: response.status, json: async () => response.body ?? {} } as Response;
  });
  return calls;
}

const row = (overrides: Record<string, unknown> = {}) => ({
  id: 'c-1',
  manual_id: '마감 사진',
  captured_at: '2026-10-05T03:00:00Z',
  status: 'INVALID',
  note: '바닥이 보이게 다시 찍어 주세요',
  judged_at: '2026-10-06T01:00:00Z',
  has_photo: true,
  ...overrides,
});

describe('StaffManualCheckResults', () => {
  it('본인 제출 목록을 매장 기준으로 불러온다', async () => {
    const calls = stubFetch({ ok: true, status: 200, body: { status: 'ok', items: [row()] } });
    render(<StaffManualCheckResults storeId={STORE} />);

    await waitFor(() => expect(screen.getByText('마감 사진')).toBeTruthy());
    expect(calls).toEqual([`/api/manual-checks/mine?storeId=${STORE}`]);
  });

  it('재확인 사유를 보이고 같은 항목으로 다시 올리라고 안내한다', async () => {
    stubFetch({ ok: true, status: 200, body: { status: 'ok', items: [row()] } });
    render(<StaffManualCheckResults storeId={STORE} />);

    await waitFor(() => expect(screen.getByText('재확인')).toBeTruthy());
    expect(screen.getByText(/바닥이 보이게 다시 찍어 주세요/)).toBeTruthy();
    expect(screen.getByText(/같은 점검 항목/)).toBeTruthy();
  });

  it('판정 전 제출은 확인 대기로 말하고 사유를 지어내지 않는다', async () => {
    stubFetch({
      ok: true,
      status: 200,
      body: { status: 'ok', items: [row({ status: 'received', note: null, judged_at: null })] },
    });
    render(<StaffManualCheckResults storeId={STORE} />);

    await waitFor(() => expect(screen.getByText('점주 확인 대기')).toBeTruthy());
    expect(screen.queryByText(/사유/)).toBeNull();
  });

  it('통과와 미이행은 재확인 안내를 붙이지 않는다', async () => {
    stubFetch({
      ok: true,
      status: 200,
      body: {
        status: 'ok',
        items: [row({ id: 'a', status: 'PASS', note: null }), row({ id: 'b', status: 'FAIL', note: '미실시' })],
      },
    });
    render(<StaffManualCheckResults storeId={STORE} />);

    await waitFor(() => expect(screen.getByText('통과')).toBeTruthy());
    expect(screen.getByText('미이행')).toBeTruthy();
    expect(screen.queryByText(/같은 점검 항목/)).toBeNull();
  });

  it('비어 있는 것과 불러오지 못한 것을 구별한다', async () => {
    stubFetch({ ok: true, status: 200, body: { status: 'ok', items: [] } });
    const { unmount } = render(<StaffManualCheckResults storeId={STORE} />);
    await waitFor(() => expect(screen.getByText(/최근 14일/)).toBeTruthy());
    expect(screen.queryByText(/불러오지 못했습니다/)).toBeNull();
    unmount();

    stubFetch({ ok: false, status: 502, body: {} });
    render(<StaffManualCheckResults storeId={STORE} />);
    await waitFor(() => expect(screen.getByText(/불러오지 못했습니다/)).toBeTruthy());
  });

  it('네트워크 예외도 불러오지 못함으로 보인다', async () => {
    stubFetch('throw');
    render(<StaffManualCheckResults storeId={STORE} />);
    await waitFor(() => expect(screen.getByText(/불러오지 못했습니다/)).toBeTruthy());
  });
});
