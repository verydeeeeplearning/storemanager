import type { components } from './api/generated';

type Self = components['schemas']['VacancySelfStatusDTO'];
export type VacancyResponse = NonNullable<Self['available_response_options']>[number];
export type StaffVacancyRequest = {
  vacancyId: string;
  startAt: string;
  endAt: string;
  responseState: Self['response_state'];
  objectionState: NonNullable<Self['objection_state']>;
  reviewOutcome: NonNullable<Self['latest_review_outcome']> | null;
  reviewRef: string | null;
  options: VacancyResponse[];
  actions: string[];
  asOf: string;
};

const uuid = (value: unknown): value is string => typeof value === 'string'
  && /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(value);
const record = (value: unknown): value is Record<string, unknown> =>
  value !== null && typeof value === 'object' && !Array.isArray(value);
const time = (value: unknown): value is string => typeof value === 'string'
  && /(?:Z|[+-]\d{2}:\d{2})$/.test(value) && Number.isFinite(Date.parse(value));
const strings = (value: unknown): value is string[] => Array.isArray(value)
  && value.every((item) => typeof item === 'string');

export const vacancyRequestId = (value: unknown): string | null => uuid(value) ? value.toLowerCase() : null;

/** Extract only the own-request display fields; arbitrary private JSON is never rendered. */
export function parseStaffVacancy(value: unknown, vacancyId: string): StaffVacancyRequest | null {
  if (!record(value) || !record(value.data) || !uuid(vacancyId)
    || typeof value.data_source_mode !== 'string'
    || !['LIVE', 'USER_INPUT', 'CSV', 'MANUAL_ATTESTATION', 'MIXED'].includes(value.data_source_mode)
    || value.effect_capability !== 'PROPOSAL_ONLY'
    || !strings(value.available_actions) || !time(value.projection_as_of)) return null;
  const data = value.data;
  const options = data.available_response_options ?? [];
  const objection = data.objection_state ?? 'none';
  const reviewOutcome = data.latest_review_outcome ?? null;
  const reviewRef = data.latest_review_ref ?? null;
  const receiptRef = (ref: unknown): ref is string => typeof ref === 'string'
    && ref.startsWith('state:schedule_vacancy_artifacts:') && uuid(ref.slice('state:schedule_vacancy_artifacts:'.length));
  if (data.id !== vacancyId || data.vacancy_ref !== `state:schedule_vacancies:${vacancyId}`
    || !time(data.shift_start_at) || !time(data.shift_end_at)
    || Date.parse(data.shift_start_at) >= Date.parse(data.shift_end_at)
    || !strings(data.relations) || data.relations.length === 0
    || data.relations.some((relation) => !['affected_staff', 'candidate'].includes(relation))
    || typeof data.response_state !== 'string'
    || !['not_responded', 'available', 'unavailable', 'question', 'withdrawn'].includes(data.response_state)
    || typeof objection !== 'string' || !['none', 'pending', 'reviewed'].includes(objection)
    || !(reviewOutcome === null || reviewOutcome === 'confirmed_fair' || reviewOutcome === 'adjustment_required')
    || (reviewOutcome === null ? reviewRef !== null : objection !== 'reviewed'
      || !receiptRef(reviewRef) || !receiptRef(data.latest_objection_ref))
    || !strings(options) || options.some((option) => !['available', 'unavailable', 'question'].includes(option))
    || (options.length > 0 && !data.relations.includes('candidate'))
    || (options.includes('available') && data.candidate_eligible !== true)
    || (data.external_effect_count !== undefined && data.external_effect_count !== 0)) return null;
  return {
    vacancyId, startAt: data.shift_start_at, endAt: data.shift_end_at,
    responseState: data.response_state as Self['response_state'],
    objectionState: objection as NonNullable<Self['objection_state']>,
    reviewOutcome, reviewRef: reviewRef as string | null,
    options: options as VacancyResponse[], actions: value.available_actions,
    asOf: value.projection_as_of,
  };
}

export function vacancyArtifactRecorded(value: unknown, kind: string): boolean {
  return record(value) && uuid(value.id) && value.artifact_kind === kind
    && typeof value.payload_hash === 'string' && /^[0-9a-f]{64}$/.test(value.payload_hash)
    && value.effect_capability === 'PROPOSAL_ONLY' && value.external_effect_count === 0;
}

export type StaffRequestReturnTarget =
  | { kind: 'absent' }
  | { kind: 'invalid' }
  | { kind: 'valid'; path: string };

/** A request destination identifies a page; current employee authority is checked there. */
export function staffRequestReturnTarget(value: unknown): StaffRequestReturnTarget {
  if (value === undefined) return { kind: 'absent' };
  const prefix = '/work/vacancies/';
  if (typeof value !== 'string' || !value.startsWith(prefix)
    || value.length !== prefix.length + 36) return { kind: 'invalid' };
  const id = vacancyRequestId(value.slice(prefix.length));
  return id ? { kind: 'valid', path: `${prefix}${id}` } : { kind: 'invalid' };
}

/** Invalid-present targets remain present on retry, without reflecting their original value. */
export function staffRequestAuthPath(
  path: '/login' | '/auth/confirm' | '/auth/callback',
  target: StaffRequestReturnTarget,
  reason?: string,
): string {
  const query = new URLSearchParams({
    ...(reason ? { reason } : {}),
    ...(target.kind === 'absent' ? {} : { next: target.kind === 'valid' ? target.path : '' }),
  }).toString();
  return query ? `${path}?${query}` : path;
}
