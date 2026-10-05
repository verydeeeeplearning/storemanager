import { describe, expect, it } from 'vitest';
import { parseVacancyCoordination } from './vacancy-coordination';
const id = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const store = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
export function projection() { return { data: { id, store_id: store, shift_start_at: '2026-10-05T17:00:00+09:00', shift_end_at: '2026-10-05T21:00:00+09:00', external_effect_count: 0,
  responses: [{ staff_id: 'synthetic-staff', display_name: '합성 직원', response_state: 'partially_available', available_windows: [{ start_at: '2026-10-05T18:00:00+09:00', end_at: '2026-10-05T21:00:00+09:00' }], response_ref: `state:schedule_vacancy_artifacts:${id}` }] },
  effect_capability: 'PROPOSAL_ONLY', data_source_mode: 'USER_INPUT', projection_as_of: '2026-10-05T12:00:00Z', available_actions: [] }; }
describe('scoped minimal coordination facts', () => {
  it('keeps only factual response/time fields', () => {
    const value = projection(); Object.assign(value.data.responses[0], { note: 'private-synthetic', rank: 3 });
    const parsed = parseVacancyCoordination(value, id, store);
    expect(parsed).toMatchObject({ vacancyId: id, storeId: store, responses: [{ name: '합성 직원', state: 'partially_available', windows: [{ startAt: '2026-10-05T18:00:00+09:00', endAt: '2026-10-05T21:00:00+09:00' }] }] });
    expect(JSON.stringify(parsed)).not.toContain('private-synthetic');
  });
  it.each(['store', 'vacancy', 'window', 'receipt', 'duplicate', 'effect'])('rejects a wrong or malformed %s binding', (kind) => {
    const v = projection();
    if (kind === 'store') v.data.store_id = id;
    if (kind === 'vacancy') v.data.id = store;
    if (kind === 'window') v.data.responses[0].available_windows[0].start_at = v.data.shift_start_at;
    if (kind === 'receipt') v.data.responses[0].response_ref = 'outbox:unrelated';
    if (kind === 'duplicate') v.data.responses.push(v.data.responses[0]);
    if (kind === 'effect') v.data.external_effect_count = 1;
    expect(parseVacancyCoordination(v, id, store)).toBeNull();
  });
});
