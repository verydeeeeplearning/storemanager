/**
 * 관찰 기록 **생산자** (PLAN_54 C2 Phase 6 · x4 하네스).
 *
 * 🔴 이 파일이 지키는 사실 하나: **누르면 실제로 상류로 나간다.** 이 레포는 "쓰는
 *    함수는 있는데 부르는 곳이 0건" 을 이미 세 번 겪었고, 그때마다 모듈 테스트가
 *    자기를 불러 끝까지 초록이었다. 그래서 여기서는 `fetch` 로 무엇이 나가는지를
 *    직접 붙잡는다 — 경로·본문·열쇠까지.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { observationIdempotencyKey } from '@/lib/margin-observation';

import { MarginObserveAction } from './MarginObserveAction';

vi.mock('next/navigation', () => ({ useRouter: () => ({ refresh: () => {} }) }));

afterEach(() => {
  vi.unstubAllGlobals();
});

const OK = {
  snapshot_id: 'snap-1',
  observed_at: '2026-08-22T02:30:00+00:00',
  calculation_status: 'complete',
  deduplicated: false,
  exceptions: [{ exception_id: 'e1', type: 'negative_margin', high_impact: true }],
  projected_case_ids: ['case-1'],
};

function stubFetch(response: { ok: boolean; status: number; body?: unknown }) {
  const calls: { url: string; body: unknown }[] = [];
  vi.stubGlobal('fetch', async (url: string, init: RequestInit) => {
    calls.push({ url, body: JSON.parse(String(init.body)) });
    return {
      ok: response.ok,
      status: response.status,
      json: async () => response.body ?? {},
    } as Response;
  });
  return calls;
}

describe('MarginObserveAction — 생산자', () => {
  it('🔴 누르면 관찰 기록 경로로 나간다 — 이것이 유일한 production 호출자다', async () => {
    const calls = stubFetch({ ok: true, status: 200, body: OK });
    render(<MarginObserveAction storeId="s1" businessDate="2026-08-22" />);

    fireEvent.click(screen.getByRole('button', { name: /근거로 남기기/ }));

    await waitFor(() => expect(calls).toHaveLength(1));
    expect(calls[0].url).toBe('/api/finance/margin-observations');
    expect(calls[0].body).toEqual({
      store_id: 's1',
      business_date: '2026-08-22',
      idempotency_key: observationIdempotencyKey('s1', '2026-08-22'),
    });
  });

  it('🔒 두 번 눌러도 같은 열쇠다 — 매번 새 열쇠면 알림함에 같은 카드가 쌓인다', async () => {
    const calls = stubFetch({ ok: true, status: 200, body: OK });
    const view = render(<MarginObserveAction storeId="s1" businessDate="2026-08-22" />);

    fireEvent.click(screen.getByRole('button', { name: /근거로 남기기/ }));
    await waitFor(() => expect(calls).toHaveLength(1));
    view.rerender(<MarginObserveAction storeId="s1" businessDate="2026-08-22" />);
    fireEvent.click(screen.getByRole('button', { name: /근거로 남기기/ }));

    await waitFor(() => expect(calls).toHaveLength(2));
    expect(calls[1].body).toEqual(calls[0].body);
  });

  it('알림함으로 보낸 건수를 화면에 말한다', async () => {
    stubFetch({ ok: true, status: 200, body: OK });
    render(<MarginObserveAction storeId="s1" businessDate="2026-08-22" />);

    fireEvent.click(screen.getByRole('button', { name: /근거로 남기기/ }));

    await waitFor(() => expect(screen.getByRole('status').textContent).toContain('알림함'));
    expect(screen.getByRole('status').textContent).toContain('1건');
  });

  it('🔴 이미 기록된 날이면 **그 뒤 자료가 빠졌다**고 말한다', async () => {
    stubFetch({ ok: true, status: 200, body: { ...OK, deduplicated: true } });
    render(<MarginObserveAction storeId="s1" businessDate="2026-08-22" />);

    fireEvent.click(screen.getByRole('button', { name: /근거로 남기기/ }));

    await waitFor(() =>
      expect(screen.getByRole('status').textContent).toContain('그 뒤 들어온 자료는'),
    );
  });

  it('🔒 409 에 "잠시 후" 를 붙이지 않는다 — 같은 열쇠라 다시 눌러도 같다', async () => {
    stubFetch({ ok: false, status: 409 });
    render(<MarginObserveAction storeId="s1" businessDate="2026-08-22" />);

    fireEvent.click(screen.getByRole('button', { name: /근거로 남기기/ }));

    await waitFor(() => expect(screen.getByRole('alert')).toBeTruthy());
    expect(screen.getByRole('alert').textContent).not.toContain('잠시 후');
  });

  it('🔒 읽지 못한 응답을 성공으로 덮지 않는다', async () => {
    stubFetch({ ok: true, status: 200, body: { unexpected: true } });
    render(<MarginObserveAction storeId="s1" businessDate="2026-08-22" />);

    fireEvent.click(screen.getByRole('button', { name: /근거로 남기기/ }));

    await waitFor(() => expect(screen.getByRole('alert')).toBeTruthy());
    expect(screen.queryByRole('status')).toBeNull();
    expect(screen.getByRole('alert').textContent).toContain('알림함에서 확인');
  });

  it('매장이 없으면 누를 수 없다 — 빈 값을 보내면 상류 422 로만 보인다', () => {
    render(<MarginObserveAction storeId="" businessDate="2026-08-22" />);

    expect(screen.getByRole('button', { name: /근거로 남기기/ })).toHaveProperty('disabled', true);
  });
});
