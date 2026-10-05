import { describe, expect, it } from 'vitest';

import { parseStaffVacancy, vacancyArtifactRecorded } from './staff-vacancy';

const id = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
function envelope(data: Record<string, unknown> = {}, root: Record<string, unknown> = {}) {
  return {
    data: { id, vacancy_ref: `state:schedule_vacancies:${id}`, shift_ref: `state:shifts:${id}`,
      shift_start_at: '2026-10-05T17:00:00+09:00', shift_end_at: '2026-10-05T21:00:00+09:00',
      relations: ['candidate'], candidate_eligible: true, response_state: 'not_responded',
      objection_state: 'none', available_response_options: ['available', 'unavailable', 'question'],
      external_effect_count: 0, ...data },
    available_actions: ['submit_response', 'submit_objection'], data_source_mode: 'USER_INPUT',
    effect_capability: 'PROPOSAL_ONLY', projection_as_of: '2026-10-05T12:00:00+09:00', ...root,
  };
}

describe('staff vacancy self projection', () => {
  it('reads only the current own request fields and server actions', () => {
    const projection = parseStaffVacancy(envelope({ private_reason: 'not for display', other_staff: ['hidden'] }), id);
    expect(projection).toMatchObject({ vacancyId: id, responseState: 'not_responded', actions: ['submit_response', 'submit_objection'] });
    expect(JSON.stringify(projection)).not.toMatch(/private_reason|not for display|other_staff|hidden/);
  });
  it.each([
    { id: 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb' },
    { vacancy_ref: 'state:schedule_vacancies:foreign' },
    { response_state: 'confirmed' }, { relations: [] }, { relations: ['owner'] },
    { response_state: ['available'] }, { response_state: { value: 'available' } },
    { objection_state: ['none'] }, { objection_state: { value: 'none' } },
    { shift_start_at: '2026-10-05T21:00:00+09:00' }, { shift_end_at: 'invalid' },
    { candidate_eligible: false }, { external_effect_count: 1 },
  ])('refuses an inconsistent or unrelated projection %j', (data) => {
    expect(parseStaffVacancy(envelope(data), id)).toBeNull();
  });
  it.each([{ data_source_mode: 'FIXTURE' }, { data_source_mode: 'unknown' }, { data_source_mode: undefined }, { data_source_mode: ['USER_INPUT'] }, { data_source_mode: { value: 'USER_INPUT' } }, { effect_capability: 'EFFECTFUL' }, { available_actions: 'submit_response' }])('refuses a malformed envelope %j', (root) => {
    expect(parseStaffVacancy(envelope({}, root), id)).toBeNull();
  });
  it('allows an ineligible candidate to see unavailable/question, and an affected employee to object only', () => {
    expect(parseStaffVacancy(envelope({ candidate_eligible: false, available_response_options: ['unavailable', 'question'] }), id)?.options)
      .toEqual(['unavailable', 'question']);
    expect(parseStaffVacancy(envelope({ relations: ['affected_staff'], candidate_eligible: null, available_response_options: [] }, { available_actions: ['submit_objection'] }), id)?.options).toEqual([]);
  });
  it('requires an actual matching saved artifact, including zero external effects', () => {
    const artifact = { id, artifact_kind: 'candidate_response', payload_hash: 'a'.repeat(64), effect_capability: 'PROPOSAL_ONLY', external_effect_count: 0 };
    expect(vacancyArtifactRecorded(artifact, 'candidate_response')).toBe(true);
    for (const changed of [{ artifact_kind: 'selection_proposal' }, { payload_hash: '' }, { external_effect_count: 1 }, { id: 'not-a-uuid' }]) {
      expect(vacancyArtifactRecorded({ ...artifact, ...changed }, 'candidate_response')).toBe(false);
    }
  });
});
