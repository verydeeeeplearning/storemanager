import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { StaffingDemandEditor } from '@/components/StaffingDemandEditor';

const STORE = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const LUNCH = { weekday: 1, start_minute: 600, end_minute: 840, required: 2 };

function json(payload: unknown, status = 200) {
  return new Response(JSON.stringify(payload), { status, headers: { 'content-type': 'application/json' } });
}

afterEach(() => vi.unstubAllGlobals());

describe('필요 인원 입력', () => {
  it('매장을 바꾼 뒤 늦게 끝난 이전 매장의 저장 결과가 현재 입력을 덮지 않는다', async () => {
    const otherStore = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
    let finishSave!: (response: Response) => void;
    const oldSave = new Promise<Response>((resolve) => { finishSave = resolve; });
    vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      if (init?.method === 'PUT') return oldSave;
      const other = String(input).includes(otherStore);
      return json({ store_id: other ? otherStore : STORE, version: 1, slots: [{ ...LUNCH, required: other ? 4 : 2 }] });
    }));
    const { rerender } = render(<StaffingDemandEditor storeId={STORE} />);
    await screen.findByLabelText('1번째 필요 인원');
    fireEvent.click(screen.getByText('필요 인원 저장'));
    rerender(<StaffingDemandEditor storeId={otherStore} />);
    await waitFor(() => expect((screen.getByLabelText('1번째 필요 인원') as HTMLInputElement).value).toBe('4'));
    await act(async () => { finishSave(json({ store_id: STORE, version: 2, slots: [{ ...LUNCH, required: 8 }] })); });
    expect((screen.getByLabelText('1번째 필요 인원') as HTMLInputElement).value).toBe('4');
    expect(screen.queryByText(/필요 인원을 저장했습니다/)).toBeNull();
  });

  it.each(['upstream', 'sync_throw'])('읽기에 실패하면 입력 칸을 열지 않고 없다고 추정하지 않는다 (%s)', async (failure) => {
    vi.stubGlobal('fetch', vi.fn(() => {
      if (failure === 'sync_throw') throw new TypeError('synthetic network failure');
      return Promise.resolve(json({}, 500));
    }));
    render(<StaffingDemandEditor storeId={STORE} />);
    expect(await screen.findByText(/입력된 값이 없다고 추정하지 않습니다/)).toBeTruthy();
    expect(screen.queryByText('필요 인원 저장')).toBeNull();
  });

  it('아직 입력하지 않은 매장은 서버가 부족 구간을 계산하지 않는다고 알린다', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => json({ store_id: STORE, version: 0, slots: [] })));
    render(<StaffingDemandEditor storeId={STORE} />);
    expect(await screen.findByText(/서버가 부족 구간을 계산하지 않습니다/)).toBeTruthy();
  });

  it('현재 판을 기준으로 저장하고 권한 칸을 보내지 않는다', async () => {
    const calls: Array<{ url: string; method: string; body: Record<string, unknown> | null }> = [];
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const method = init?.method ?? 'GET';
        calls.push({ url: String(input), method, body: init?.body ? JSON.parse(String(init.body)) : null });
        if (method === 'PUT') return json({ store_id: STORE, version: 2, slots: [{ ...LUNCH, required: 3 }] });
        return json({ store_id: STORE, version: 1, slots: [LUNCH] });
      }),
    );
    render(<StaffingDemandEditor storeId={STORE} />);
    const people = await screen.findByLabelText('1번째 필요 인원');
    fireEvent.change(people, { target: { value: '3' } });
    fireEvent.click(screen.getByText('필요 인원 저장'));

    expect(await screen.findByText(/필요 인원을 저장했습니다/)).toBeTruthy();
    const put = calls.find((call) => call.method === 'PUT');
    expect(put?.url).toBe('/api/schedules/staffing-demand');
    expect(put?.body).toMatchObject({
      store_id: STORE,
      expected_version: 1,
      slots: [{ weekday: 1, start_minute: 600, end_minute: 840, required: 3 }],
    });
    expect(Object.keys(put?.body ?? {}).sort()).toEqual(['expected_version', 'idempotency_key', 'slots', 'store_id']);
  });

  it('겹치는 시간대는 저장하기 전에 알려 주고 요청하지 않는다', async () => {
    const fetchMock = vi.fn(async () => json({ store_id: STORE, version: 1, slots: [LUNCH] }));
    vi.stubGlobal('fetch', fetchMock);
    render(<StaffingDemandEditor storeId={STORE} />);
    await screen.findByLabelText('1번째 필요 인원');
    fireEvent.click(screen.getByText('시간대 추가'));
    fireEvent.change(screen.getByLabelText('2번째 시작 시각'), { target: { value: '12:00' } });
    fireEvent.change(screen.getByLabelText('2번째 종료 시각'), { target: { value: '15:00' } });
    fireEvent.click(screen.getByText('필요 인원 저장'));

    expect(await screen.findByText(/겹칠 수 없습니다/)).toBeTruthy();
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('다른 곳에서 먼저 바뀌면 최신 값을 다시 읽는다', async () => {
    let reads = 0;
    vi.stubGlobal(
      'fetch',
      vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
        if (init?.method === 'PUT') return json({}, 409);
        reads += 1;
        return json({ store_id: STORE, version: reads, slots: [LUNCH] });
      }),
    );
    render(<StaffingDemandEditor storeId={STORE} />);
    await screen.findByLabelText('1번째 필요 인원');
    fireEvent.click(screen.getByText('필요 인원 저장'));
    expect(await screen.findByText(/다른 곳에서 먼저 바뀌었습니다/)).toBeTruthy();
    await waitFor(() => expect(reads).toBe(2));
  });
});
