import { fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { VacancyCoordination } from './VacancyCoordination';
const id = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', store = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
function projection() { return { data: { id, store_id: store, shift_start_at: '2026-10-05T17:00:00+09:00', shift_end_at: '2026-10-05T21:00:00+09:00', external_effect_count: 0,
  responses: [{ staff_id: 'synthetic-staff', display_name: '합성 직원', response_state: 'partially_available', available_windows: [{ start_at: '2026-10-05T18:00:00+09:00', end_at: '2026-10-05T21:00:00+09:00' }], response_ref: `state:schedule_vacancy_artifacts:${id}`, note: 'private-synthetic' }] },
  effect_capability: 'PROPOSAL_ONLY', data_source_mode: 'USER_INPUT', projection_as_of: '2026-10-05T12:00:00Z', available_actions: [] }; }
afterEach(() => vi.unstubAllGlobals());
describe('owner coordination read', () => {
  it('uses the exact no-query read, shows only own time intent and does not mutate the schedule', async () => {
    const fetch = vi.fn(async () => new Response(JSON.stringify(projection()))); vi.stubGlobal('fetch', fetch);
    render(<VacancyCoordination vacancyId={id} storeId={store} />);
    await screen.findByText('합성 직원'); await screen.findByText('일부 시간 가능');
    expect(fetch).toHaveBeenCalledWith(`/api/vacancies/${id}/coordination`, expect.objectContaining({ cache: 'no-store', signal: expect.any(AbortSignal) }));
    expect(screen.queryByText('private-synthetic')).toBeNull();
    expect(screen.getByText(/응답 기록은 확정된 근무표가 아닙니다/)).toBeTruthy();
    expect(screen.queryByRole('button', { name: /확정|배정/ })).toBeNull();
  });
  it('does not show a wrong store as an empty or successful read', async () => {
    const data = projection(); data.data.store_id = id; vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify(data))));
    render(<VacancyCoordination vacancyId={id} storeId={store} />);
    await screen.findByRole('alert'); expect(screen.queryByText('합성 직원')).toBeNull();
  });
  it('rereads after an upstream failure and never reports a lack of requests', async () => {
    const fetch = vi.fn().mockResolvedValueOnce(new Response('{}', { status: 503 })).mockResolvedValueOnce(new Response(JSON.stringify(projection()))); vi.stubGlobal('fetch', fetch);
    render(<VacancyCoordination vacancyId={id} storeId={store} />);
    fireEvent.click(await screen.findByRole('button', { name: '응답 다시 확인' }));
    await screen.findByText('합성 직원');
    // 대체 근무자 선택 패널의 상세 조회는 세지 않는다.
    expect(fetch.mock.calls.filter(([url]) => String(url).endsWith('/coordination'))).toHaveLength(2);
  });
});
