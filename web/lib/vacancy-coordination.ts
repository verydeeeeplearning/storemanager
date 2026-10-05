import type { components } from './api/generated';
import { parsePartialAvailability, vacancyRequestId } from './staff-vacancy';
type State = components['schemas']['VacancyCoordinationResponseDTO']['response_state'];
export type VacancyCoordinationRead = { vacancyId: string; storeId: string; startAt: string; endAt: string;
  responses: { staffId: string; name: string; state: State; windows: { startAt: string; endAt: string }[] }[] };
const record = (value: unknown): value is Record<string, unknown> => value !== null && typeof value === 'object' && !Array.isArray(value);
const time = (value: unknown): value is string => typeof value === 'string' && /(?:Z|[+-]\d{2}:\d{2})$/.test(value) && Number.isFinite(Date.parse(value));
export const coordinationStateLabel: Record<State, string> = { not_responded: '응답 없음', available: '가능', partially_available: '일부 시간 가능', unavailable: '불가', question: '시간 확인 필요', withdrawn: '지원 응답 철회' };

/** Facts are scoped to the selected request/store; arbitrary artifact JSON is never displayed. */
export function parseVacancyCoordination(value: unknown, vacancyId: string, storeId: string): VacancyCoordinationRead | null {
  if (!record(value) || !record(value.data) || value.effect_capability !== 'PROPOSAL_ONLY'
    || !time(value.projection_as_of) || value.data_source_mode !== 'USER_INPUT'
    || !Array.isArray(value.available_actions) || value.available_actions.length !== 0) return null;
  const data = value.data;
  if (!vacancyRequestId(vacancyId) || !vacancyRequestId(storeId) || data.id !== vacancyId || data.store_id !== storeId
    || data.external_effect_count !== 0 || !time(data.shift_start_at) || !time(data.shift_end_at)
    || Date.parse(data.shift_start_at) >= Date.parse(data.shift_end_at) || !Array.isArray(data.responses)) return null;
  const responses: VacancyCoordinationRead['responses'] = [];
  const ids = new Set<string>();
  for (const item of data.responses) {
    if (!record(item) || typeof item.staff_id !== 'string' || !item.staff_id || item.staff_id.length > 200
      || ids.has(item.staff_id) || typeof item.display_name !== 'string' || !item.display_name || item.display_name.length > 200
      || typeof item.response_state !== 'string' || !Object.hasOwn(coordinationStateLabel, item.response_state)) return null;
    const ref = item.response_ref;
    if (item.response_state === 'not_responded' ? ref !== null : typeof ref !== 'string'
      || !ref.startsWith('state:schedule_vacancy_artifacts:') || !vacancyRequestId(ref.slice('state:schedule_vacancy_artifacts:'.length))) return null;
    const windows = item.response_state === 'partially_available'
      ? parsePartialAvailability(item.available_windows, data.shift_start_at, data.shift_end_at) : [];
    if (!windows || (item.response_state !== 'partially_available'
      && (!Array.isArray(item.available_windows) || item.available_windows.length > 0))) return null;
    ids.add(item.staff_id);
    responses.push({ staffId: item.staff_id, name: item.display_name, state: item.response_state as State, windows });
  }
  return { vacancyId, storeId, startAt: data.shift_start_at, endAt: data.shift_end_at, responses };
}
