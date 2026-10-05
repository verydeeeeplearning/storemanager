import { vacancyRequestId } from '@/lib/staff-vacancy';

export type ReviewOutcome = 'confirmed_fair' | 'adjustment_required';
export type VacancyReviewItem = { id: string; createdAt: string; outcome: ReviewOutcome | null };
export type VacancyReview = { vacancyId: string; storeId: string; startAt: string; endAt: string;
  items: VacancyReviewItem[]; outcomes: ReviewOutcome[]; canReview: boolean };
const record = (value: unknown): value is Record<string, unknown> => value !== null
  && typeof value === 'object' && !Array.isArray(value);
const time = (value: unknown): value is string => typeof value === 'string'
  && /(?:Z|[+-]\d{2}:\d{2})$/.test(value) && Number.isFinite(Date.parse(value));
const outcome = (value: unknown): value is ReviewOutcome => value === 'confirmed_fair' || value === 'adjustment_required';

/** A canonical Case ref is a navigation target; the destination rechecks authority. */
export function vacancyReviewHref(ref: unknown): string | null {
  if (typeof ref !== 'string' || !ref.startsWith('schedule-vacancy:')) return null;
  const id = vacancyRequestId(ref.slice('schedule-vacancy:'.length));
  return id ? `/ops/schedule/vacancies/${id}` : null;
}

/** Keep only the current request IDs and public outcomes, never employee private reasons. */
export function parseVacancyReview(value: unknown, vacancyId: string, storeId: string): VacancyReview | null {
  if (!record(value) || !record(value.data)
    || value.effect_capability !== 'PROPOSAL_ONLY' || !time(value.projection_as_of)
    || typeof value.data_source_mode !== 'string'
    || !['LIVE', 'USER_INPUT', 'CSV', 'MANUAL_ATTESTATION', 'MIXED'].includes(value.data_source_mode)
    || !Array.isArray(value.available_actions) || !value.available_actions.every((a) => typeof a === 'string')) return null;
  const data = value.data;
  if (data.id !== vacancyId || !vacancyRequestId(vacancyId) || data.store_id !== storeId
    || !time(data.shift_start_at) || !time(data.shift_end_at)
    || Date.parse(data.shift_start_at) >= Date.parse(data.shift_end_at)
    || data.external_effect_count !== 0 || !Array.isArray(data.requests)
    || !Array.isArray(data.available_review_outcomes)
    || !data.available_review_outcomes.every(outcome)
    || new Set(data.available_review_outcomes).size !== data.available_review_outcomes.length) return null;
  const items: VacancyReviewItem[] = [];
  for (const item of data.requests) {
    if (!record(item) || !vacancyRequestId(item.id) || !time(item.created_at)
      || !(item.outcome === null || outcome(item.outcome))
      || (item.outcome !== null && (typeof item.review_ref !== 'string'
        || !item.review_ref.startsWith('state:schedule_vacancy_artifacts:')
        || !vacancyRequestId(item.review_ref.slice('state:schedule_vacancy_artifacts:'.length))))
      || (item.outcome === null && item.review_ref !== null)) return null;
    items.push({ id: item.id as string, createdAt: item.created_at, outcome: item.outcome });
  }
  if (new Set(items.map((item) => item.id)).size !== items.length) return null;
  return { vacancyId, storeId, startAt: data.shift_start_at, endAt: data.shift_end_at,
    items, outcomes: data.available_review_outcomes,
    canReview: value.available_actions.includes('review_fairness') && data.available_review_outcomes.length > 0 };
}

export const reviewOutcomeLabel: Record<ReviewOutcome, string> = {
  confirmed_fair: '검토 결과: 기존 요청 유지', adjustment_required: '검토 결과: 조정 필요',
};
