import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { StaffSchedule } from './StaffSchedule';

const store = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const vacancy = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const shifts = [{ shift_id: 'own', start_at: '2026-10-08T16:30:00Z', end_at: '2026-10-08T20:00:00Z', break_minutes: 30, role: null }];
function payload(month: string) {
  return { data: { cycle_state: month === '2026-10' ? 'published' : 'none', shifts: month === '2026-10' ? shifts : [],
    vacancies: month === '2026-10' ? [5, 8].map((day, index) => ({ vacancy_id: index ? store : vacancy,
      shift_start_at: `2026-10-${String(day).padStart(2, '0')}T17:00:00+09:00`, shift_end_at: `2026-10-${String(day).padStart(2, '0')}T21:00:00+09:00` })) : [], availability: [] } };
}
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
function stub(override?: (url: string) => Promise<Response>) {
  const fn = vi.fn(async (url: RequestInfo | URL, _init?: RequestInit) => {
    const path = String(url);
    if (path === '/api/stores') return json({ items: [{ id: store, name: '본인 매장' }], default_store_id: store });
    if (path.includes('/confirmations/me?')) return json({ items: [] });
    if (override) return override(path);
    const query = new URL(path, 'http://local.test').searchParams;
    return json(payload(query.get('dateFrom')!.slice(0, 7)));
  });
  vi.stubGlobal('fetch', fn); return fn;
}
beforeEach(() => vi.setSystemTime(new Date('2026-10-06T00:00:00Z')));
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });
const calendar = () => screen.getByRole('region', { name: '근무 달력' });

describe('staff month calendar and exact selected-day detail', () => {
  it('requests the complete month and groups the UTC-night shift on its KST day', async () => {
    const fn = stub(); render(<StaffSchedule />);
    const day = await screen.findByRole('button', { name: /10월 9일.*근무 1건/ });
    expect(within(calendar()).getAllByRole('button', { name: /10월 .*일/ })).toHaveLength(31);
    expect(fn.mock.calls.some(([url]) => String(url).includes('dateFrom=2026-10-01&dateTo=2026-10-31'))).toBe(true);
    expect(screen.queryByText('01:30 – 05:00 · 휴게 30분')).toBeNull();
    fireEvent.click(day);
    await screen.findByText('01:30 – 05:00 · 휴게 30분');
    expect(day.getAttribute('aria-pressed')).toBe('true');
    expect(fn.mock.calls.filter(([, init]) => init?.method === 'POST')).toHaveLength(0);
  });
  it('shows only the selected date requests, preserving each self response address', async () => {
    stub(); render(<StaffSchedule />);
    fireEvent.click(await screen.findByRole('button', { name: /10월 5일.*공석 1건/ }));
    expect((await screen.findByRole('link', { name: '내 응답 확인' })).getAttribute('href')).toBe(`/work/vacancies/${vacancy}`);
    fireEvent.click(screen.getByRole('button', { name: /10월 8일.*공석 1건/ }));
    expect((await screen.findByRole('link', { name: '내 응답 확인' })).getAttribute('href')).toBe(`/work/vacancies/${store}`);
    expect(screen.getAllByRole('link', { name: '내 응답 확인' })).toHaveLength(1);
  });
  it('hides stale October rows immediately and ignores a late November read after returning to today', async () => {
    let finish: (response: Response) => void = () => undefined;
    const late = new Promise<Response>((resolve) => { finish = resolve; });
    stub(async (url) => url.includes('dateFrom=2026-11-01') ? late : json(payload('2026-10')));
    render(<StaffSchedule />);
    await screen.findByRole('button', { name: /10월 9일.*근무 1건/ });
    fireEvent.click(screen.getByRole('button', { name: '다음 달' }));
    expect(screen.queryByRole('button', { name: /10월 9일/ })).toBeNull();
    await waitFor(() => expect(screen.getByText('2026년 11월')).toBeTruthy());
    fireEvent.click(screen.getByRole('button', { name: '오늘' }));
    await screen.findByRole('button', { name: /10월 9일.*근무 1건/ });
    finish(json(payload('2026-11')));
    await waitFor(() => expect(screen.getByRole('button', { name: /10월 9일.*근무 1건/ })).toBeTruthy());
    expect(screen.queryByText('2026년 11월')).toBeNull();
  });
  it('marks a failed month as unconfirmed data, with disabled dates and explicit retry', async () => {
    let fails = true;
    stub(async () => fails ? json({}, 503) : json(payload('2026-10')));
    render(<StaffSchedule />);
    await screen.findByText(/근무가 없는 것이 아니라 확인하지 못한 것/);
    expect((screen.getByRole('button', { name: /10월 9일/ }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.queryByText('이 날짜에 표시할 확정 근무가 없습니다.')).toBeNull();
    fails = false;
    fireEvent.click(screen.getByRole('button', { name: '근무표 다시 불러오기' }));
    await screen.findByRole('button', { name: /10월 9일.*근무 1건/ });
  });
  it('moves correctly across year and leap-February without querying padded adjacent dates', async () => {
    vi.setSystemTime(new Date('2028-01-31T16:00:00Z'));
    const fn = stub(); render(<StaffSchedule />);
    await screen.findByText('2028년 2월');
    await waitFor(() => expect((screen.getByRole('button', { name: /2월 29일/ }) as HTMLButtonElement).disabled).toBe(false));
    expect(within(calendar()).getAllByRole('button', { name: /2월 .*일/ })).toHaveLength(29);
    expect(fn.mock.calls.some(([url]) => String(url).includes('dateFrom=2028-02-01&dateTo=2028-02-29'))).toBe(true);
    fireEvent.click(screen.getByRole('button', { name: '이전 달' }));
    await screen.findByText('2028년 1월');
    fireEvent.click(screen.getByRole('button', { name: '이전 달' }));
    await screen.findByText('2027년 12월');
  });
it('returns to today within the already loaded month without trapping the calendar in loading', async () => {
  vi.setSystemTime(new Date('2026-10-06T00:00:00Z'));
  const json = (body: unknown) => new Response(JSON.stringify(body), { headers: { 'content-type': 'application/json' } });
  const fetcher = vi.fn(async (url: RequestInfo | URL, _init?: RequestInit) => {
    const path = String(url);
    if (path === '/api/stores') return json({ items: [{ id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', name: '본인 매장' }] });
    if (path.includes('/confirmations/me?')) return json({ items: [] });
    return json({ data: { cycle_state: 'published', shifts: [{ shift_id: 'own', start_at: '2026-10-09T00:30:00Z', end_at: '2026-10-09T04:00:00Z', break_minutes: 30, role: null }], vacancies: [], availability: [] } });
  });
  vi.stubGlobal('fetch', fetcher);
  render(<StaffSchedule />);
  fireEvent.click(await screen.findByRole('button', { name: /10월 9일.*근무 1건/ }));
  await screen.findByText('09:30 – 13:00 · 휴게 30분');
  fireEvent.click(screen.getByRole('button', { name: '오늘' }));
  await waitFor(() => {
    const today = screen.getByRole('button', { name: /10월 6일/ }) as HTMLButtonElement;
    expect(today.disabled).toBe(false);
    expect(today.getAttribute('aria-pressed')).toBe('true');
    expect(screen.queryByText('근무표를 불러오는 중입니다.')).toBeNull();
  });
  fireEvent.click(screen.getByRole('button', { name: '오늘' }));
  expect((screen.getByRole('button', { name: /10월 6일/ }) as HTMLButtonElement).disabled).toBe(false);
  expect(fetcher.mock.calls.filter(([, init]) => init?.method === 'POST')).toHaveLength(0);
});
});
