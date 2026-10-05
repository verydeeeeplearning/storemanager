import { describe, expect, it } from 'vitest';

import { parseVacancyReview, vacancyReviewHref } from './vacancy-review';

const id = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const store = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const request = 'cccccccc-cccc-4ccc-8ccc-cccccccccccc';
function projection(data: Record<string, unknown> = {}, root: Record<string, unknown> = {}) {
  return { data: { id, store_id: store, shift_start_at: '2026-10-05T17:00:00+09:00',
    shift_end_at: '2026-10-05T21:00:00+09:00', requests: [{ id: request, created_at: '2026-10-05T12:00:00+09:00', outcome: null, review_ref: null }],
    available_review_outcomes: ['confirmed_fair', 'adjustment_required'], external_effect_count: 0, ...data },
    effect_capability: 'PROPOSAL_ONLY', data_source_mode: 'USER_INPUT', projection_as_of: '2026-10-05T12:00:00+09:00',
    available_actions: ['review_fairness'], ...root };
}
describe('minimal shared vacancy review', () => {
  it('binds the current selected store and request, and only projects the shared fields', () => {
    const value = parseVacancyReview(projection({ reason: 'private-hidden', subject_staff_id: 'private-hidden' }), id, store);
    expect(value).toMatchObject({ vacancyId: id, storeId: store, canReview: true,
      items: [{ id: request, outcome: null }], outcomes: ['confirmed_fair', 'adjustment_required'] });
    expect(JSON.stringify(value)).not.toContain('private-hidden');
  });
  it.each([{ id: store }, { store_id: id }, { external_effect_count: 1 }, { shift_start_at: 'invalid' },
    { shift_end_at: '2026-10-05T12:00:00+09:00' }, { requests: {} },
    { available_review_outcomes: ['confirmed'] }, { available_review_outcomes: ['confirmed_fair', 'confirmed_fair'] }])('rejects malformed or wrong-scope data %j', (data) => {
    expect(parseVacancyReview(projection(data), id, store)).toBeNull();
  });
  it.each([{ effect_capability: 'EFFECTFUL' }, { data_source_mode: 'FIXTURE' }, { available_actions: 'review_fairness' },
    { projection_as_of: 'invalid' }])('rejects a malformed envelope %j', (root) => {
    expect(parseVacancyReview(projection({}, root), id, store)).toBeNull();
  });
  it.each(['confirmed_fair', 'adjustment_required'])('accepts only an actual %s result with a canonical receipt ref', (outcome) => {
    expect(parseVacancyReview(projection({ requests: [{ id: request, created_at: '2026-10-05T12:00:00+09:00',
      outcome, review_ref: `state:schedule_vacancy_artifacts:${id}` }] }), id, store)?.items).toEqual([{ id: request, createdAt: '2026-10-05T12:00:00+09:00', outcome }]);
  });
  it.each([{ outcome: 'confirmed_fair', review_ref: null }, { outcome: null, review_ref: `state:schedule_vacancy_artifacts:${id}` },
    { outcome: 'adjustment_required', review_ref: 'foreign' }, { outcome: ['confirmed_fair'], review_ref: `state:schedule_vacancy_artifacts:${id}` }])('refuses inconsistent result binding %j', (change) => {
    expect(parseVacancyReview(projection({ requests: [{ id: request, created_at: '2026-10-05T12:00:00+09:00', ...change }] }), id, store)).toBeNull();
  });
  it('does not invent a review action from available outcomes alone', () => {
    expect(parseVacancyReview(projection({}, { available_actions: [] }), id, store)?.canReview).toBe(false);
  });
  it('rejects duplicate current request IDs', () => {
    const item = { id: request, created_at: '2026-10-05T12:00:00+09:00', outcome: null, review_ref: null };
    expect(parseVacancyReview(projection({ requests: [item, item] }), id, store)).toBeNull();
  });
});

describe('canonical vacancy Case navigation', () => {
  it('uses only the existing source ref UUID as the capability review target', () => {
    expect(vacancyReviewHref(`schedule-vacancy:${id.toUpperCase()}`)).toBe(`/ops/schedule/vacancies/${id}`);
  });
  it.each([null, {}, `schedule-vacancy:${id}?staff_id=foreign`, ` schedule-vacancy:${id}`,
    `schedule-vacancy:${id}/other`, `https://foreign.invalid/schedule-vacancy:${id}`, `shift:${id}`])('does not turn %j into a navigation target', (ref) => {
    expect(vacancyReviewHref(ref)).toBeNull();
  });
});
