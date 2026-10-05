import { describe, expect, it } from 'vitest';
import { parseStaffVacancy } from './staff-vacancy';
const id = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const window = { start_at: '2026-10-05T18:00:00+09:00', end_at: '2026-10-05T21:00:00+09:00' };
function projection(windows: unknown = [window], extra: Record<string, unknown> = {}) {
  return { data: { id, vacancy_ref: `state:schedule_vacancies:${id}`, shift_start_at: '2026-10-05T17:00:00+09:00', shift_end_at: '2026-10-05T21:00:00+09:00', relations: ['candidate'], candidate_eligible: false,
    response_state: 'partially_available', available_windows: windows, available_response_options: ['partially_available', 'unavailable', 'question'], objection_state: 'none', ...extra },
    data_source_mode: 'USER_INPUT', effect_capability: 'PROPOSAL_ONLY', available_actions: ['submit_response', 'withdraw_response'], projection_as_of: '2026-10-05T12:00:00+09:00' };
}
describe('own partial response times', () => {
  it('preserves exact own times even when the full shift is not eligible, and omits private data', () => {
    const value = parseStaffVacancy(projection([window], { note: 'private-synthetic', rank: 2 }), id);
    expect(value).toMatchObject({ responseState: 'partially_available', availableWindows: [{ startAt: window.start_at, endAt: window.end_at }], options: ['partially_available', 'unavailable', 'question'] });
    expect(JSON.stringify(value)).not.toContain('private-synthetic');
  });
  it.each([[], '18–21', [{}], [{ ...window, start_at: '2026-10-05T18:00:00' }], [{ ...window, start_at: '2026-10-05T16:00:00+09:00' }], [{ ...window, end_at: '2026-10-05T22:00:00+09:00' }], [{ ...window, start_at: '2026-10-05T17:00:00+09:00' }], [{ ...window, end_at: window.start_at }], [window, window]])('rejects malformed/full/outside/overlapping time facts %j', (windows) => {
    expect(parseStaffVacancy(projection(windows), id)).toBeNull();
  });
  it('shows no live time promise after the response is withdrawn', () => {
    expect(parseStaffVacancy(projection([], { response_state: 'withdrawn' }), id)).toMatchObject({ responseState: 'withdrawn', availableWindows: [] });
  });
});
