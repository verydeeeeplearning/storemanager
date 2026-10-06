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

// U07 RED bundle imports only this existing UUID normalizer. New return helpers are tested in green-only/.
import { vacancyRequestId } from './staff-vacancy';

describe('U07 existing request ID contract', () => {
  it('canonicalizes an existing uppercase UUID without changing request identity', () => {
    expect(vacancyRequestId(id.toUpperCase())).toBe(id);
  });
  it.each([undefined, null, '', [id], { id }, 7, 'not-a-uuid', `${id}/other`, `%61${id.slice(1)}`, ` ${id}`, `${id}?actor_id=foreign`])('rejects malformed request identity %j before a return path can use it', (value) => {
    expect(vacancyRequestId(value)).toBeNull();
  });
});

// Apply this additive tail only after root GREEN exports exist; it is not part of the meaningful baseline RED.
import { staffRequestAuthPath, staffRequestReturnTarget } from './staff-vacancy';

const returnTargetPath = `/work/vacancies/${id}`;
describe('U07 GREEN-only narrow return-target public contract', () => {
  it('distinguishes only undefined absence from an explicitly present invalid value', () => {
    expect(staffRequestReturnTarget(undefined)).toEqual({ kind: 'absent' });
    for (const value of [null, '', [], [returnTargetPath], [returnTargetPath, returnTargetPath], {}, 0, false]) {
      expect(staffRequestReturnTarget(value)).toEqual({ kind: 'invalid' });
    }
  });
  it('accepts only the canonical staff vacancy path and lowercases its UUID without URL normalization', () => {
    expect(staffRequestReturnTarget(returnTargetPath)).toEqual({ kind: 'valid', path: returnTargetPath });
    expect(staffRequestReturnTarget(`/work/vacancies/${id.toUpperCase()}`)).toEqual({ kind: 'valid', path: returnTargetPath });
  });
  it.each([
    '/today', '/', '/work/vacancies/not-a-uuid', `${returnTargetPath}/`, `${returnTargetPath}/other`,
    `https://foreign.synthetic.invalid${returnTargetPath}`, `//foreign.synthetic.invalid${returnTargetPath}`,
    `javascript:${returnTargetPath}`, `${returnTargetPath}?store_id=foreign`, `${returnTargetPath}#foreign`,
    ` ${returnTargetPath}`, `${returnTargetPath}\n`, returnTargetPath.replace('/work/', '/work\\'),
    `/work/vacancies/../vacancies/${id}`, `/work/./vacancies/${id}`, returnTargetPath.replace('/work/', '/work//'),
    encodeURIComponent(returnTargetPath), encodeURIComponent(encodeURIComponent(returnTargetPath)),
    returnTargetPath.replace(id, `%61${id.slice(1)}`), returnTargetPath.replace('/work/', '/work%2F'),
  ])('does not normalize or decode malformed target %s into authority', (value) => {
    expect(staffRequestReturnTarget(value)).toEqual({ kind: 'invalid' });
  });
  it.each(['/login', '/auth/confirm', '/auth/callback'] as const)('serializes %s with the absent/invalid/valid distinction and no duplicate next', (path) => {
    const absent = new URL(staffRequestAuthPath(path, { kind: 'absent' }), 'https://u07.synthetic.invalid');
    const invalid = new URL(staffRequestAuthPath(path, { kind: 'invalid' }, 'expired'), 'https://u07.synthetic.invalid');
    const valid = new URL(staffRequestAuthPath(path, { kind: 'valid', path: returnTargetPath }, 'expired'), 'https://u07.synthetic.invalid');
    for (const url of [absent, invalid, valid]) {
      expect(url.origin).toBe('https://u07.synthetic.invalid'); expect(url.pathname).toBe(path); expect(url.hash).toBe('');
    }
    expect(absent.search).toBe('');
    expect(invalid.searchParams.getAll('next')).toEqual(['']);
    expect(valid.searchParams.getAll('next')).toEqual([returnTargetPath]);
    expect(invalid.searchParams.get('reason')).toBe('expired');
    expect(valid.searchParams.get('reason')).toBe('expired');
  });
});

describe('PLAN68 employee review outcome is narrow and tied to a current own request', () => {
  const reviewRef = `state:schedule_vacancy_artifacts:${id}`;
  it.each(['confirmed_fair', 'adjustment_required'] as const)('projects only the recorded %s outcome', (outcome) => {
    const value = parseStaffVacancy(envelope({ objection_state: 'reviewed', latest_objection_ref: reviewRef, latest_review_outcome: outcome,
      latest_review_ref: reviewRef, private_reason: 'synthetic-private', reviewer_id: 'synthetic-private' }), id);
    expect(value).toMatchObject({ objectionState: 'reviewed', reviewOutcome: outcome, reviewRef });
    expect(JSON.stringify(value)).not.toContain('synthetic-private');
  });
  it.each([
    { latest_review_outcome: 'confirmed' }, { latest_review_outcome: ['confirmed_fair'] },
    { latest_review_outcome: 'confirmed_fair', latest_review_ref: 'foreign' },
    { objection_state: 'pending', latest_review_outcome: 'adjustment_required' },
    { latest_review_outcome: 'confirmed_fair', latest_objection_ref: 'foreign' },
    { latest_review_outcome: 'confirmed_fair', latest_objection_ref: undefined },
  ])('does not fabricate a successful current review from inconsistent source %j', (change) => {
    expect(parseStaffVacancy(envelope({ objection_state: 'reviewed', latest_objection_ref: reviewRef, latest_review_ref: reviewRef, ...change }), id)).toBeNull();
  });
  it('keeps older reviewed records without an outcome generic rather than inventing a result', () => {
    expect(parseStaffVacancy(envelope({ objection_state: 'reviewed' }), id)).toMatchObject({ reviewOutcome: null, reviewRef: null });
  });
});


describe('own APP contact content', () => {
  const message = { id, phase: 'initial', channel: 'app', message: '가능한 시간을 응답해 주세요.',
    sender_label: '점주 요청', published_at: '2026-10-05T11:00:00+09:00', availability_state: 'available' };
  it('extracts actual published content and discards unknown private fields', () => {
    const result = parseStaffVacancy(envelope({ contact_messages: [{ ...message, private_reason: 'hidden' }] }), id);
    expect(result?.contactMessages).toEqual([{ id, phase: 'initial', message: message.message,
      senderLabel: '점주 요청', publishedAt: message.published_at }]);
    expect(JSON.stringify(result)).not.toContain('hidden');
  });
  it.each([{ availability_state: 'queued' }, { channel: 'sms' }, { published_at: null },
    { published_at: '2026-10-05T13:00:00+09:00' }, { phase: 'third' }, { phase: ['initial'] }, { message: '' }, { sender_label: '타인' }])('refuses unavailable or malformed contact %j', (changed) => {
    expect(parseStaffVacancy(envelope({ contact_messages: [{ ...message, ...changed }] }), id)).toBeNull();
  });
  it('refuses duplicate phases or more than the bounded initial and followup messages', () => {
    expect(parseStaffVacancy(envelope({ contact_messages: [message,message] }), id)).toBeNull();
    expect(parseStaffVacancy(envelope({ contact_messages: [message,message,message] }), id)).toBeNull();
  });
});
