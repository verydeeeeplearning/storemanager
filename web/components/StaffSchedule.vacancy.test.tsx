import { fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { StaffSchedule } from './StaffSchedule';

const id = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
function stub(vacancyId = id, status = 200) {
  vi.stubGlobal('fetch', vi.fn(async (url: RequestInfo | URL) => new Response(JSON.stringify(
    String(url) === '/api/stores' ? { items: [{ id, name: '본인 매장' }], default_store_id: id }
      : { data: { cycle_state: 'none', shifts: [], vacancies: [{ vacancy_id: vacancyId,
        shift_start_at: '2026-10-05T17:00:00+09:00', shift_end_at: '2026-10-05T21:00:00+09:00' }], availability: [] } },
  ), { status: String(url) === '/api/stores' ? 200 : status, headers: { 'content-type': 'application/json' } })));
}
beforeEach(() => vi.setSystemTime(new Date('2026-10-06T00:00:00Z')));
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

describe('staff schedule own vacancy request link', () => {
  it('links the related request to its self endpoint rather than the manager vacancy view', async () => {
    stub(); render(<StaffSchedule />);
    fireEvent.click(await screen.findByRole('button', { name: /10월 5일.*공석 1건/ }));
    expect((await screen.findByRole('link', { name: '내 응답 확인' })).getAttribute('href')).toBe(`/work/vacancies/${id}`);
    expect(screen.queryByText(/지원·철회는 준비 중/)).toBeNull();
  });
  it('keeps an unparseable request visible and does not construct an arbitrary destination', async () => {
    stub('https://outside.test'); render(<StaffSchedule />);
    fireEvent.click(await screen.findByRole('button', { name: /10월 5일.*공석 1건/ }));
    await screen.findByText('요청 주소를 확인하지 못했습니다.');
    expect(screen.queryByRole('link', { name: '내 응답 확인' })).toBeNull();
  });
  it('shows no request link when the staff schedule read is denied', async () => {
    stub(id, 403); render(<StaffSchedule />);
    await screen.findByText('이 매장의 근무표를 볼 권한이 없습니다.');
    expect(screen.queryByRole('link', { name: '내 응답 확인' })).toBeNull();
  });
});
