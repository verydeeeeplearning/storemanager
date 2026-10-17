/**
 * PLAN_70 Phase 7.8 + 사용자 결정 D2-10 아침 점검 설정 화면의 BFF 검사와 view model.
 *
 * 🔒 켜기 여부, 점검 시각, 매장 월 비용 한도는 운영자가 아니라 점주가 이 화면에서 정한다.
 *    화면은 기본값을 지어내지 않는다. 시각과 한도는 비어 있다가 점주가 고른 값만 서버로 간다.
 * 🔒 상류 응답은 키 집합까지 그대로 맞아야 화면에 오른다. 사용자 ID 같은 필드가 끼어 있으면 응답
 *    전체를 버린다. 켜짐 상태인데 시각이나 한도가 비어 있는 응답도 거짓이므로 버린다.
 * 🔒 시각 범위와 한도 상한은 서버가 `limits` 로 알려 주는 값을 쓴다. 이 파일에 숫자를 복사해 두지
 *    않으므로, 서버 상수가 바뀌어도 화면이 허용하지 않는 값을 보내는 일이 없다.
 */
import type { components } from '@/lib/api/generated';
import type { KeyedMutation } from '@/lib/manager-conversation-bff';

export type MorningCheck = components['schemas']['ManagerMorningCheckDTO'];
export type MorningCheckLimits = components['schemas']['ManagerMorningLimitsDTO'];
export type MorningCheckBody = components['schemas']['ManagerMorningCheckBody'];
export type MorningCheckSubmission = MorningCheckBody & { idempotency_key: string };

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const KEY = /^[\x21-\x7e]{8,200}$/;
const CLOCK = /^\d{2}:\d{2}$/;
const DAY = /^\d{4}-\d{2}-\d{2}$/;
const MAX_INT = 2_147_483_647;
const KEYS = ['store_id', 'configured', 'state', 'version', 'epoch', 'check_time', 'next_check_time',
  'next_check_from', 'starts_on', 'monthly_budget_krw', 'spent_krw', 'last_check', 'changed_at',
  'changed_by_role', 'changed_by_self', 'basis_confirmed_at', 'basis_confirmed_role',
  'basis_confirmed_by_self', 'can_change', 'feature_available', 'limits'];
const LIMIT_KEYS = ['earliest_time', 'latest_time', 'step_minutes', 'max_monthly_budget_krw'];

/** 점주가 켤 때 확인하는 근거·동의 문구. 문구를 바꾸면 서버의 `MORNING_BASIS_REF` 버전도 함께 올려야 한다. */
export const MORNING_BASIS_STATEMENT = '이 매장에서 자동 아침 점검을 쓰는 것에 대한 근거와 동의를 확인했습니다.';

/** 서버가 고정 코드로 돌려주는 상세 값. 이 밖의 상류 문구는 화면으로 올리지 않는다. */
export const MORNING_DETAILS = new Set(['morning_check_not_configured', 'morning_check_unavailable',
  'morning_check_not_set_up', 'invalid_morning_check', 'morning_check_conflict',
  'morning_check_feature_unavailable', 'morning_check_budget_required', 'morning_check_budget_invalid',
  'morning_check_time_required', 'morning_check_time_invalid', 'morning_check_basis_required',
  'morning_check_store_inactive']);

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
function day(value: unknown): value is string { return typeof value === 'string' && DAY.test(value); }
function maybeDay(value: unknown): value is string | null { return value === null || day(value); }
function clock(value: unknown): value is string { return typeof value === 'string' && CLOCK.test(value); }
function maybeClock(value: unknown): value is string | null { return value === null || clock(value); }
function role(value: unknown): value is 'owner' | 'hq_admin' | null {
  return value === null || value === 'owner' || value === 'hq_admin';
}

export function morningCheckQuery(params: URLSearchParams): { store_id: string } | null {
  const stores = params.getAll('store_id');
  return [...params.keys()].every((key) => key === 'store_id') && stores.length === 1 && uuid(stores[0])
    ? { store_id: stores[0].toLowerCase() } : null;
}

/** 브라우저가 보낸 저장 요청을 검사한다. 모양이 다르면 상류를 부르지 않는다. */
export function morningCheckMutation(raw: unknown): KeyedMutation<MorningCheckBody> | null {
  if (!exact(raw, ['store_id', 'enabled', 'check_time', 'monthly_budget_krw', 'basis_confirmed',
    'expected_version', 'expected_epoch', 'idempotency_key'])
    || !uuid(raw.store_id) || typeof raw.enabled !== 'boolean' || typeof raw.basis_confirmed !== 'boolean'
    || !(raw.check_time === null || clock(raw.check_time))
    || !(raw.monthly_budget_krw === null || integer(raw.monthly_budget_krw, 1))
    || !integer(raw.expected_version, 0) || !integer(raw.expected_epoch, 0)
    || typeof raw.idempotency_key !== 'string' || !KEY.test(raw.idempotency_key)) return null;
  return { body: { store_id: raw.store_id.toLowerCase(), enabled: raw.enabled, check_time: raw.check_time,
    monthly_budget_krw: raw.monthly_budget_krw, basis_confirmed: raw.basis_confirmed,
    expected_version: raw.expected_version, expected_epoch: raw.expected_epoch },
  idempotencyKey: raw.idempotency_key };
}

function parseLimits(raw: unknown): MorningCheckLimits | null {
  if (!exact(raw, LIMIT_KEYS) || !clock(raw.earliest_time) || !clock(raw.latest_time)
    || !integer(raw.step_minutes, 1) || !integer(raw.max_monthly_budget_krw, 1)) return null;
  return { earliest_time: raw.earliest_time, latest_time: raw.latest_time, step_minutes: raw.step_minutes,
    max_monthly_budget_krw: raw.max_monthly_budget_krw };
}

export function parseMorningCheck(raw: unknown, storeId: string): MorningCheck | null {
  if (!uuid(storeId) || !exact(raw, KEYS) || raw.store_id !== storeId || typeof raw.configured !== 'boolean'
    || (raw.state !== 'on' && raw.state !== 'off') || !integer(raw.version, 0) || !integer(raw.epoch, 0)
    || !maybeClock(raw.check_time) || !maybeClock(raw.next_check_time) || !maybeDay(raw.next_check_from)
    || (raw.next_check_time === null) !== (raw.next_check_from === null) || !maybeDay(raw.starts_on)
    || !(raw.monthly_budget_krw === null || integer(raw.monthly_budget_krw, 1)) || !integer(raw.spent_krw, 0)
    || !maybeTime(raw.changed_at) || !role(raw.changed_by_role) || typeof raw.changed_by_self !== 'boolean'
    || !maybeTime(raw.basis_confirmed_at) || !role(raw.basis_confirmed_role)
    || typeof raw.basis_confirmed_by_self !== 'boolean' || typeof raw.can_change !== 'boolean'
    || typeof raw.feature_available !== 'boolean') return null;
  // 저장된 설정이 없으면 꺼짐이고 version 0 이다. 있으면 version 은 1 이상이다.
  if (raw.configured ? (raw.version as number) < 1 : (raw.version !== 0 || raw.epoch !== 0 || raw.state !== 'off')) return null;
  // 켜짐은 시각과 한도와 근거 확인을 모두 가진다. 하나라도 비면 켜진 것처럼 그리지 않는다.
  if (raw.state === 'on' && (raw.check_time === null || raw.monthly_budget_krw === null
    || raw.basis_confirmed_at === null)) return null;
  let lastCheck: MorningCheck['last_check'] = null;
  if (raw.last_check !== null) {
    const last = raw.last_check;
    if (!exact(last, ['business_date', 'outcome']) || !day(last.business_date)
      || (last.outcome !== 'opened' && last.outcome !== 'budget_exhausted')) return null;
    lastCheck = { business_date: last.business_date, outcome: last.outcome };
  }
  const limits = parseLimits(raw.limits);
  if (!limits) return null;
  return { store_id: storeId, configured: raw.configured, state: raw.state, version: raw.version as number,
    epoch: raw.epoch as number, check_time: raw.check_time as string | null,
    next_check_time: raw.next_check_time as string | null, next_check_from: raw.next_check_from as string | null,
    starts_on: raw.starts_on as string | null, monthly_budget_krw: raw.monthly_budget_krw as number | null,
    spent_krw: raw.spent_krw as number, last_check: lastCheck, changed_at: raw.changed_at as string | null,
    changed_by_role: raw.changed_by_role as MorningCheck['changed_by_role'], changed_by_self: raw.changed_by_self,
    basis_confirmed_at: raw.basis_confirmed_at as string | null,
    basis_confirmed_role: raw.basis_confirmed_role as MorningCheck['basis_confirmed_role'],
    basis_confirmed_by_self: raw.basis_confirmed_by_self, can_change: raw.can_change,
    feature_available: raw.feature_available, limits };
}

// --- 입력 초안 ---------------------------------------------------------------------------------

export type MorningDraft = { enabled: boolean; checkTime: string; budgetText: string; basisConfirmed: boolean };
export type MorningDraftErrors = { time?: string; budget?: string; basis?: string };
export type MorningDraftKind = 'turn_on' | 'turn_off' | 'update' | 'none';

/** 서버가 알려 준 범위의 점검 시각 목록. 예를 들어 05:00 부터 11:30 까지 30분 단위다. */
export function checkTimeOptions(limits: MorningCheckLimits): string[] {
  const toMinutes = (value: string) => Number(value.slice(0, 2)) * 60 + Number(value.slice(3));
  const first = toMinutes(limits.earliest_time);
  const last = toMinutes(limits.latest_time);
  const options: string[] = [];
  for (let minute = first; minute <= last; minute += limits.step_minutes) {
    options.push(`${String(Math.floor(minute / 60)).padStart(2, '0')}:${String(minute % 60).padStart(2, '0')}`);
  }
  return options;
}

/** 저장된 설정에서 입력 초안을 만든다. 켜짐 여부만 서버 값을 따르고, 확인 체크는 항상 비어 있다. */
export function initialDraft(view: MorningCheck): MorningDraft {
  return { enabled: view.state === 'on', checkTime: view.next_check_time ?? view.check_time ?? '',
    budgetText: view.monthly_budget_krw === null ? '' : String(view.monthly_budget_krw), basisConfirmed: false };
}

/** 쉼표와 공백을 뺀 숫자 입력을 읽는다. 0, 소수, 상한 초과는 거절한다. */
export function parseBudgetInput(text: string, limits: MorningCheckLimits): number | null {
  const compact = text.replace(/[,\s]/g, '');
  if (!/^\d{1,9}$/.test(compact)) return null;
  const value = Number(compact);
  return value >= 1 && value <= limits.max_monthly_budget_krw ? value : null;
}

export function formatWon(amount: number): string {
  return `${String(amount).replace(/\B(?=(\d{3})+(?!\d))/g, ',')}원`;
}

/** `2026-10-11` 을 `10월 11일` 로 바꾼다. */
export function formatDay(value: string): string {
  return `${Number(value.slice(5, 7))}월 ${Number(value.slice(8, 10))}일`;
}

export function draftState(view: MorningCheck, draft: MorningDraft): {
  kind: MorningDraftKind; errors: MorningDraftErrors; canSave: boolean;
} {
  const wasOn = view.state === 'on';
  const base = initialDraft(view);
  const timeChanged = draft.checkTime !== base.checkTime;
  const budgetChanged = draft.budgetText.replace(/[,\s]/g, '') !== base.budgetText;
  const errors: MorningDraftErrors = {};
  const kind: MorningDraftKind = draft.enabled !== wasOn ? (draft.enabled ? 'turn_on' : 'turn_off')
    : (timeChanged || budgetChanged ? 'update' : 'none');
  if (kind === 'none' || kind === 'turn_off') return { kind, errors, canSave: kind !== 'none' };
  const needValues = draft.enabled;
  if (!draft.checkTime) { if (needValues) errors.time = '점검 시각을 골라 주세요.'; }
  else if (!checkTimeOptions(view.limits).includes(draft.checkTime)) errors.time = '고를 수 있는 시각이 아닙니다.';
  if (!draft.budgetText.trim()) { if (needValues) errors.budget = '매장 월 비용 한도를 입력해 주세요.'; }
  else if (parseBudgetInput(draft.budgetText, view.limits) === null) {
    errors.budget = `1원 이상 ${formatWon(view.limits.max_monthly_budget_krw)} 이하의 정수로 입력해 주세요.`;
  }
  if (kind === 'turn_on' && !draft.basisConfirmed) errors.basis = '근거와 동의를 확인해야 켤 수 있습니다.';
  if (kind === 'update' && !draft.checkTime && !draft.budgetText.trim()) return { kind, errors, canSave: false };
  return { kind, errors, canSave: Object.keys(errors).length === 0 };
}

/** 저장 요청 본문. 끄는 요청에는 시각·한도·확인을 싣지 않고, 확인은 켜는 요청에만 `true` 로 싣는다. */
export function buildSubmission(view: MorningCheck, draft: MorningDraft, idempotencyKey: string): MorningCheckSubmission {
  const kind = draftState(view, draft).kind;
  const off = kind === 'turn_off';
  return { store_id: view.store_id, enabled: draft.enabled, check_time: off ? null : (draft.checkTime || null),
    monthly_budget_krw: off ? null : parseBudgetInput(draft.budgetText, view.limits),
    basis_confirmed: kind === 'turn_on' && draft.basisConfirmed, expected_version: view.version,
    expected_epoch: view.epoch, idempotency_key: idempotencyKey };
}

export function savedMessage(view: MorningCheck, kind: MorningDraftKind): string {
  if (kind === 'turn_off') return '아침 점검을 껐습니다. 진행 중인 점검도 멈췄습니다.';
  if (kind === 'turn_on') {
    return view.starts_on ? `아침 점검을 켰습니다. 오늘 점검 시각이 지나서 ${formatDay(view.starts_on)}부터 시작합니다.`
      : '아침 점검을 켰습니다. 정해 둔 시각이 되면 오늘 점검이 시작됩니다.';
  }
  return view.next_check_from ? `저장했습니다. 바꾼 점검 시각은 ${formatDay(view.next_check_from)}부터 적용됩니다.` : '저장했습니다.';
}

const FAILURE_MESSAGES: Record<string, string> = {
  morning_check_budget_required: '매장 월 비용 한도를 입력해야 켤 수 있습니다.',
  morning_check_budget_invalid: '매장 월 비용 한도가 허용 범위를 벗어났습니다.',
  morning_check_time_required: '점검 시각을 골라야 켤 수 있습니다.',
  morning_check_time_invalid: '고를 수 없는 점검 시각입니다.',
  morning_check_basis_required: '근거와 동의를 확인해야 켤 수 있습니다.',
  morning_check_store_inactive: '아직 운영 중이 아닌 매장은 켤 수 없습니다.',
  morning_check_feature_unavailable: '지금은 아침 점검 기능을 제공하지 않아 켤 수 없습니다.',
};

/** 저장 실패 안내. 서버가 준 고정 코드가 있으면 그 사유를, 없으면 상태 번호로 일반 안내를 준다. */
export function failureMessage(status: number, detail: string | null): string {
  if (detail && FAILURE_MESSAGES[detail]) return FAILURE_MESSAGES[detail];
  if (status === 401) return '다시 로그인한 뒤 저장해 주세요.';
  if (status === 403) return '이 계정으로는 아침 점검 설정을 바꿀 수 없습니다. 점주나 본사 관리자 계정이 필요합니다.';
  if (status === 503) return '아침 점검 설정을 저장할 준비가 되지 않았습니다. 잠시 뒤 다시 시도해 주세요.';
  return '저장하지 못했습니다. 같은 내용을 다시 보내 주세요.';
}
