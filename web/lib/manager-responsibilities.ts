/**
 * PLAN_70 Phase 7.6 반복 책임 화면의 BFF 검사와 view model.
 *
 * 🔒 상류 응답은 키 집합까지 그대로 맞아야 화면에 오른다. 접수자 ID 나 snapshot ID 같은 필드가
 *    끼어 있으면 응답 전체를 버린다. 검토 본문(`review`)은 `can_view_review` 가 참일 때만 허용한다.
 */
import type { components } from '@/lib/api/generated';
import type { KeyedMutation } from '@/lib/manager-conversation-bff';

export type ManagerResponsibility = components['schemas']['ManagerResponsibilityDTO'];
export type ManagerResponsibilityRound = components['schemas']['ManagerResponsibilityRoundDTO'];
type StopBody = components['schemas']['ManagerResponsibilityStopBody'];
export type PendingResponsibilityStop = StopBody & { idempotency_key: string };

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const KEY = /^[\x21-\x7e]{8,200}$/;
const MAX_INT = 2_147_483_647;
const KEYS = ['responsibility_id', 'store_id', 'feature_id', 'state', 'phase', 'version', 'stop_epoch', 'starts_at',
  'ends_at', 'recurrence_seconds', 'created_at', 'next_round_at', 'last_round_at', 'stopped_at', 'rounds',
  'can_view_review', 'review'];
const ROUND_KEYS = ['round_id', 'ordinal', 'slot_at', 'business_date', 'child_case_id', 'child_lifecycle'];

export const RESPONSIBILITY_DETAILS = new Set(['responsibilities_not_configured', 'responsibilities_unavailable',
  'invalid_responsibility', 'responsibility_conflict', 'responsibility_cannot_resume']);

function exact(value: unknown, keys: readonly string[]): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    && Object.keys(value).sort().join(',') === [...keys].sort().join(',');
}
function uuid(value: unknown): value is string { return typeof value === 'string' && UUID.test(value); }
function integer(value: unknown, min: number): value is number {
  return typeof value === 'number' && Number.isInteger(value) && value >= min && value <= MAX_INT;
}
function time(value: unknown): value is string {
  return typeof value === 'string' && /^\d{4}-\d{2}-\d{2}T.*(?:Z|[+-]\d{2}:\d{2})$/.test(value)
    && Number.isFinite(Date.parse(value));
}
function maybeTime(value: unknown): value is string | null { return value === null || time(value); }

export function responsibilitiesQuery(params: URLSearchParams): { store_id: string } | null {
  const stores = params.getAll('store_id');
  return [...params.keys()].every((key) => key === 'store_id') && stores.length === 1 && uuid(stores[0])
    ? { store_id: stores[0].toLowerCase() } : null;
}

export function responsibilityId(value: string): string | null {
  return UUID.test(value) ? value.toLowerCase() : null;
}

export function responsibilityStopMutation(raw: unknown): KeyedMutation<StopBody> | null {
  if (!exact(raw, ['store_id', 'expected_version', 'expected_stop_epoch', 'idempotency_key'])
    || !uuid(raw.store_id) || !integer(raw.expected_version, 1) || !integer(raw.expected_stop_epoch, 0)
    || typeof raw.idempotency_key !== 'string' || !KEY.test(raw.idempotency_key)) return null;
  return { body: { store_id: raw.store_id.toLowerCase(), expected_version: raw.expected_version,
    expected_stop_epoch: raw.expected_stop_epoch }, idempotencyKey: raw.idempotency_key };
}

function parseRound(raw: unknown): ManagerResponsibilityRound | null {
  if (!exact(raw, ROUND_KEYS) || !uuid(raw.round_id) || !integer(raw.ordinal, 0) || !time(raw.slot_at)
    || typeof raw.business_date !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(raw.business_date)
    || !uuid(raw.child_case_id) || typeof raw.child_lifecycle !== 'string' || !raw.child_lifecycle) return null;
  return { round_id: raw.round_id, ordinal: raw.ordinal, slot_at: raw.slot_at, business_date: raw.business_date,
    child_case_id: raw.child_case_id, child_lifecycle: raw.child_lifecycle };
}

export function parseResponsibility(raw: unknown, storeId: string): ManagerResponsibility | null {
  if (!uuid(storeId) || !exact(raw, KEYS) || !uuid(raw.responsibility_id) || raw.store_id !== storeId
    || typeof raw.feature_id !== 'string' || !raw.feature_id.trim()
    || (raw.state !== 'active' && raw.state !== 'stopped')
    || (raw.phase !== 'running' && raw.phase !== 'ended' && raw.phase !== 'stopped')
    || (raw.state === 'stopped') !== (raw.phase === 'stopped')
    || !integer(raw.version, 1) || !integer(raw.stop_epoch, 0) || !integer(raw.recurrence_seconds, 1)
    || !time(raw.starts_at) || !time(raw.ends_at) || !time(raw.created_at)
    || !maybeTime(raw.next_round_at) || !maybeTime(raw.last_round_at) || !maybeTime(raw.stopped_at)
    || (raw.state === 'stopped') !== (raw.stopped_at !== null)
    || typeof raw.can_view_review !== 'boolean' || !Array.isArray(raw.rounds) || raw.rounds.length > 10) return null;
  const rounds = raw.rounds.map(parseRound);
  if (rounds.some((round) => round === null)) return null;
  let review: ManagerResponsibility['review'] = null;
  if (raw.review !== null) {
    const body = raw.review;
    if (raw.can_view_review !== true || !exact(body, ['work_summary', 'completion_conditions'])
      || typeof body.work_summary !== 'string' || !body.work_summary.trim() || body.work_summary.length > 4000
      || !Array.isArray(body.completion_conditions) || body.completion_conditions.length > 20
      || !body.completion_conditions.every((item) => typeof item === 'string' && item.trim() && item.length <= 1000)) return null;
    review = { work_summary: body.work_summary, completion_conditions: body.completion_conditions as string[] };
  }
  return { responsibility_id: raw.responsibility_id, store_id: storeId, feature_id: raw.feature_id,
    state: raw.state, phase: raw.phase, version: raw.version, stop_epoch: raw.stop_epoch,
    starts_at: raw.starts_at, ends_at: raw.ends_at, recurrence_seconds: raw.recurrence_seconds,
    created_at: raw.created_at, next_round_at: raw.next_round_at, last_round_at: raw.last_round_at,
    stopped_at: raw.stopped_at, rounds: rounds as ManagerResponsibilityRound[],
    can_view_review: raw.can_view_review, review };
}

export function parseResponsibilities(raw: unknown, storeId: string): ManagerResponsibility[] | null {
  if (!exact(raw, ['items']) || !Array.isArray(raw.items) || raw.items.length > 50) return null;
  const items = raw.items.map((item) => parseResponsibility(item, storeId));
  if (items.some((item) => item === null)) return null;
  const ids = new Set((items as ManagerResponsibility[]).map((item) => item.responsibility_id));
  return ids.size === items.length ? (items as ManagerResponsibility[]) : null;
}

/** 주기를 사람이 읽는 말로 바꾼다. 3600초 단위가 아니면 분 단위로 보여 준다. */
export function recurrenceLabel(seconds: number): string {
  if (seconds % 86400 === 0) return `${seconds / 86400}일마다`;
  if (seconds % 3600 === 0) return `${seconds / 3600}시간마다`;
  return `${Math.max(1, Math.round(seconds / 60))}분마다`;
}

const PHASE_LABELS = { running: '진행 중', ended: '기간이 끝남', stopped: '중지됨' } as const;
export function phaseLabel(phase: ManagerResponsibility['phase']): string { return PHASE_LABELS[phase]; }

const CONDITION_LABELS: Record<string, string> = {
  fact: '확인할 자료', internal_write: '기록할 내용', approval: '승인', external_receipt: '외부 처리 확인',
};
/** `fact:cost` 같은 완료 조건 코드를 짧은 문구로 바꾼다. 알 수 없는 코드는 그대로 둔다. */
export function conditionLabel(code: string): string {
  const [kind, ...rest] = code.split(':');
  const label = CONDITION_LABELS[kind];
  return label && rest.length ? `${label} · ${rest.join(':')}` : code;
}

/**
 * 책임 상세에 보여 줄 완료 조건 문구. 회차는 자식 업무가 해결되면 완료이므로 점주 확인을 기다리지 않는다.
 * 예전에 접수된 snapshot이 `human_attestation`을 담고 있어도 점주 확인이 필요하다고 안내하지 않는다.
 */
export function visibleConditions(codes: readonly string[]): string[] {
  return codes.filter((code) => code !== 'human_attestation').map(conditionLabel);
}
