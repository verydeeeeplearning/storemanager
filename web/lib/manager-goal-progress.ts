/**
 * 목표 진척 화면 모델 (PLAN_70 7.9 · A3).
 *
 * 🔒 묶인 업무의 개수와 상태는 **센 사실**만 보여 준다. 업무가 끝났다는 이유로 목표를 이뤘다고 말하지 않는다.
 *    응답에 달성을 뜻하는 알 수 없는 필드가 끼어들면 파서가 거절한다.
 * 🔒 목표 달성 여부는 `outcome.latest` 로 **저장된 판정 한 건**만 그대로 보여 준다. 읽는 쪽에서 계산하지 않고,
 *    기준이 그 뒤에 바뀌었으면 옛 판의 판정이라고 함께 알린다. 이 값은 점주 본인의 목표에만 온다.
 * 🔒 영문 ref·UUID 는 문장에 쓰지 않는다. UUID 는 업무 링크 주소에만 쓴다.
 * 🔒 다른 관리자가 맡긴 목표에는 제목·요약·종류·결과 기록이 오지 않아야 한다. 오면 거절한다.
 */
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

export const GOAL_PROGRESS_DETAILS = new Set([
  'goal_progress_not_configured', 'goal_progress_unavailable', 'invalid_goal_progress',
]);

const STATES = ['done', 'in_progress', 'awaiting_decision', 'stopped', 'failed'] as const;
type State = (typeof STATES)[number];
const STATE_LABEL: Record<State, string> = {
  done: '완료했어요',
  in_progress: '진행 중이에요',
  awaiting_decision: '판단을 기다려요',
  stopped: '중지했어요',
  failed: '마치지 못했어요',
};
const KIND_LABEL: Record<string, string> = { task: '업무', responsibility: '반복 책임', check: '다음 확인' };
const OPEN: readonly State[] = ['in_progress', 'awaiting_decision'];
const GOAL_KEYS = new Set([
  'goal_id', 'store_id', 'accepted_at', 'expires_at', 'item_count', 'title', 'own', 'counts', 'items',
  'outcome', 'plan_revision', 'derived',
]);
const ITEM_KEYS = new Set(['case_id', 'state', 'updated_at', 'kind', 'summary', 'result_recorded', 'owner_confirmed', 'rounds']);

const VERDICTS = ['not_observed', 'not_achieved', 'achieved', 'needs_owner_confirmation'] as const;
type Verdict = (typeof VERDICTS)[number];
const VERDICT_LABEL: Record<Verdict, string> = {
  not_observed: '아직 관측한 값이 없어서 판단할 수 없어요',
  not_achieved: '관측한 값이 기준에 못 미쳤어요',
  achieved: '관측한 값이 기준을 채웠어요',
  needs_owner_confirmation: '측정 방법이 바뀌어 점주님 확인이 필요해요',
};
const ROLE_LABEL: Record<string, string> = { primary: '이루려는 것', guard: '지켜야 할 것', auxiliary: '참고용 지표' };
const DIRECTION_LABEL: Record<string, string> = {
  decrease_from_baseline: '기준값보다 줄어야 해요',
  not_increase_from_baseline: '기준값보다 늘면 안 돼요',
  at_least: '기준값 이상이어야 해요',
  at_most: '기준값 이하여야 해요',
};
const FEATURE_LABEL: Record<string, string> = { F03: '근무 일정', F05: '마진 점검', F06: '지원사업' };
const PLAN_STATES = ['active', 'cancelled'] as const;
const OUTCOME_KEYS = new Set(['criteria_version', 'statement', 'window_start', 'window_end', 'metrics', 'latest']);
const METRIC_KEYS = new Set(['key', 'label', 'role', 'direction', 'reference', 'definition']);
const VERDICT_KEYS = new Set(['verdict', 'criteria_version', 'evaluated_at', 'unobserved', 'failed', 'current']);
const DERIVED_KEYS = new Set(['case_id', 'feature_id', 'summary', 'state', 'updated_at', 'plan_state', 'generation']);
const MAX_DERIVED = 50;

export const OTHER_MANAGER_GOAL = '다른 관리자가 맡긴 목표';
export const GOAL_DISCLAIMER = '묶인 업무의 현재 상태예요. 목표를 이뤘는지는 판단하지 않아요.';
export const ROUNDS_NOT_CONNECTED = '회차 기록은 아직 연결되지 않았어요.';
// 연결은 되었지만 첫 회차가 아직 열리지 않았다. 0번 기록과 연결 안 됨을 구별해 보여 준다.
export const ROUNDS_NONE_YET = '아직 열린 회차가 없어요.';
export const OUTCOME_NOTE = '관측으로 저장된 판정이에요. 묶인 업무가 끝났다는 사실로 대신하지 않아요.';
export const NO_VERDICT_YET = '아직 판정한 적이 없어요.';

export type GoalItemRow = {
  key: string;
  href: string;
  state: State;
  stateLabel: string;
  kindLabel: string;
  summary: string | null;
  resultLabel: string | null;
  confirmationLabel: string | null;
  roundsLabel: string | null;
  updatedAt: string;
};
export type GoalRow = {
  key: string;
  heading: string;
  own: boolean;
  total: number;
  progressLabel: string;
  breakdown: string[];
  unmatchedLabel: string | null;
  disclaimer: string;
  openItems: GoalItemRow[];
  closedItems: GoalItemRow[];
  acceptedAt: string;
  outcome: GoalOutcomeRow | null;
  planLabel: string | null;
  derived: GoalDerivedRow[];
};
export type GoalMetricRow = {
  key: string;
  label: string;
  roleLabel: string;
  directionLabel: string;
  reference: string;
  definition: string;
};
export type GoalOutcomeRow = {
  statement: string;
  versionLabel: string;
  windowLabel: string;
  metrics: GoalMetricRow[];
  verdict: Verdict | null;
  verdictLabel: string;
  verdictDetail: string | null;
  verdictAt: string | null;
  staleNote: string | null;
  note: string;
};
export type GoalDerivedRow = {
  key: string;
  href: string;
  summary: string;
  featureLabel: string;
  state: State;
  stateLabel: string;
  planLabel: string;
  updatedAt: string;
};
export type GoalProgressView = { goals: GoalRow[]; asOf: string };

function record(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}
function date(value: unknown): value is string {
  return typeof value === 'string' && /^\d{4}-\d{2}-\d{2}T.*(?:Z|[+-]\d{2}:\d{2})$/.test(value)
    && Number.isFinite(new Date(value).valueOf());
}
function uuid(value: unknown): value is string {
  return typeof value === 'string' && UUID.test(value);
}
function count(value: unknown, max: number): value is number {
  return typeof value === 'number' && Number.isInteger(value) && value >= 0 && value <= max;
}

export function goalProgressQuery(params: URLSearchParams): Record<string, string> | null {
  for (const key of params.keys()) {
    if (!['store_id', 'limit'].includes(key) || params.getAll(key).length !== 1) return null;
  }
  const store = params.get('store_id');
  const limit = params.get('limit') ?? '20';
  if (!store || !UUID.test(store) || !/^[1-9]\d?$/.test(limit) || Number(limit) > 50) return null;
  return { store_id: store.toLowerCase(), limit };
}

function parseItem(raw: unknown, own: boolean): (GoalItemRow & { state: State }) | null {
  if (!record(raw) || Object.keys(raw).some((key) => !ITEM_KEYS.has(key))
    || !uuid(raw.case_id) || !date(raw.updated_at)
    || typeof raw.state !== 'string' || !(STATES as readonly string[]).includes(raw.state)) return null;
  const state = raw.state as State;
  const kind = raw.kind;
  const privateFacts = [kind, raw.summary, raw.result_recorded, raw.owner_confirmed];
  const hasPrivate = privateFacts.some((value) => value !== null);
  if (hasPrivate && privateFacts.some((value) => value === null)) return null;
  if (hasPrivate && !own) return null;
  let kindLabel = KIND_LABEL.task;
  let summary: string | null = null;
  let resultLabel: string | null = null;
  let confirmationLabel: string | null = null;
  let roundsLabel: string | null = null;
  if (hasPrivate) {
    if (typeof kind !== 'string' || !Object.hasOwn(KIND_LABEL, kind)
      || typeof raw.summary !== 'string' || !raw.summary.trim()
      || typeof raw.result_recorded !== 'boolean' || typeof raw.owner_confirmed !== 'boolean') return null;
    kindLabel = KIND_LABEL[kind];
    summary = raw.summary;
    resultLabel = raw.result_recorded ? '결과 기록 있음' : '결과 기록 아직 없음';
    confirmationLabel = raw.owner_confirmed ? '점주님이 완료를 확인했어요.' : null;
    if (raw.rounds !== null) {
      const rounds = raw.rounds;
      if (kind !== 'responsibility' || !record(rounds) || Object.keys(rounds).length !== 2
        || !count(rounds.recorded, 100000) || !count(rounds.completed, 100000)
        || rounds.completed > rounds.recorded) return null;
      roundsLabel = rounds.recorded === 0
        ? ROUNDS_NONE_YET
        : `회차 ${rounds.recorded}번 기록 · ${rounds.completed}번 완료`;
    } else if (kind === 'responsibility') {
      roundsLabel = ROUNDS_NOT_CONNECTED;
    }
  } else if (raw.rounds !== null) return null;
  return {
    key: raw.case_id, href: `/cases/${encodeURIComponent(raw.case_id)}`, state,
    stateLabel: STATE_LABEL[state], kindLabel, summary, resultLabel, confirmationLabel, roundsLabel,
    updatedAt: raw.updated_at,
  };
}

function calendarDate(value: unknown): value is string {
  if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const parsed = new Date(`${value}T00:00:00Z`);
  return Number.isFinite(parsed.valueOf()) && parsed.toISOString().startsWith(value);
}
function decimal(value: unknown): value is string {
  return typeof value === 'string' && /^-?\d+(\.\d+)?$/.test(value);
}
function text(value: unknown): value is string {
  return typeof value === 'string' && value.trim().length > 0;
}
function keyList(value: unknown, allowed: Set<string>): string[] | null {
  if (!Array.isArray(value) || value.length > 8) return null;
  const keys: string[] = [];
  for (const entry of value) {
    if (typeof entry !== 'string' || !allowed.has(entry) || keys.includes(entry)) return null;
    keys.push(entry);
  }
  return keys;
}

function parseMetric(raw: unknown): GoalMetricRow | null {
  if (!record(raw) || Object.keys(raw).some((key) => !METRIC_KEYS.has(key))
    || !text(raw.key) || !text(raw.label) || !text(raw.definition) || !decimal(raw.reference)
    || typeof raw.role !== 'string' || !Object.hasOwn(ROLE_LABEL, raw.role)
    || typeof raw.direction !== 'string' || !Object.hasOwn(DIRECTION_LABEL, raw.direction)) return null;
  return {
    key: raw.key, label: raw.label, roleLabel: ROLE_LABEL[raw.role],
    directionLabel: DIRECTION_LABEL[raw.direction], reference: raw.reference, definition: raw.definition,
  };
}

function parseOutcome(raw: unknown): GoalOutcomeRow | null {
  if (!record(raw) || Object.keys(raw).some((key) => !OUTCOME_KEYS.has(key))
    || !count(raw.criteria_version, 100000) || raw.criteria_version < 1 || !text(raw.statement)
    || !calendarDate(raw.window_start) || !calendarDate(raw.window_end) || raw.window_end < raw.window_start
    || !Array.isArray(raw.metrics) || raw.metrics.length < 1 || raw.metrics.length > 8) return null;
  const metrics: GoalMetricRow[] = [];
  for (const entry of raw.metrics) {
    const metric = parseMetric(entry);
    if (!metric || metrics.some((held) => held.key === metric.key)) return null;
    metrics.push(metric);
  }
  if (!metrics.some((metric) => metric.roleLabel === ROLE_LABEL.primary)) return null;
  const labels = new Map(metrics.map((metric) => [metric.key, metric.label]));
  const known = new Set(labels.keys());
  let verdict: Verdict | null = null;
  let verdictDetail: string | null = null;
  let verdictAt: string | null = null;
  let staleNote: string | null = null;
  if (raw.latest !== null) {
    const latest = raw.latest;
    if (!record(latest) || Object.keys(latest).some((key) => !VERDICT_KEYS.has(key))
      || typeof latest.verdict !== 'string' || !(VERDICTS as readonly string[]).includes(latest.verdict)
      || !count(latest.criteria_version, 100000) || latest.criteria_version < 1
      || latest.criteria_version > raw.criteria_version || !date(latest.evaluated_at)
      || typeof latest.current !== 'boolean'
      || latest.current !== (latest.criteria_version === raw.criteria_version)) return null;
    const unobserved = keyList(latest.unobserved, known);
    const failed = keyList(latest.failed, known);
    if (!unobserved || !failed || (latest.verdict === 'not_observed') !== (unobserved.length > 0)
      || (latest.verdict === 'not_achieved') !== (failed.length > 0)) return null;
    verdict = latest.verdict as Verdict;
    verdictAt = latest.evaluated_at;
    const names = (keys: string[]) => keys.map((key) => labels.get(key)).join(', ');
    if (unobserved.length) verdictDetail = `아직 관측한 값이 없는 지표: ${names(unobserved)}`;
    if (failed.length) verdictDetail = `기준에 못 미친 지표: ${names(failed)}`;
    if (!latest.current) staleNote = `기준이 바뀌기 전(${latest.criteria_version}번째 판)에 한 판정이에요.`;
  }
  return {
    statement: raw.statement,
    versionLabel: `기준 ${raw.criteria_version}번째 판`,
    windowLabel: `${raw.window_start}부터 ${raw.window_end}까지 지켜봐요`,
    metrics,
    verdict,
    verdictLabel: verdict === null ? NO_VERDICT_YET : VERDICT_LABEL[verdict],
    verdictDetail,
    verdictAt,
    staleNote,
    note: OUTCOME_NOTE,
  };
}

function parseDerived(raw: unknown): GoalDerivedRow | null {
  if (!record(raw) || Object.keys(raw).some((key) => !DERIVED_KEYS.has(key))
    || !uuid(raw.case_id) || !date(raw.updated_at) || !text(raw.summary)
    || typeof raw.feature_id !== 'string' || !Object.hasOwn(FEATURE_LABEL, raw.feature_id)
    || typeof raw.state !== 'string' || !(STATES as readonly string[]).includes(raw.state)) return null;
  const planState = raw.plan_state;
  const generation = raw.generation;
  if ((planState === null) !== (generation === null)) return null;
  let planLabel = '계획 밖에서 직접 열었어요';
  if (planState !== null) {
    if (typeof planState !== 'string' || !(PLAN_STATES as readonly string[]).includes(planState)
      || !count(generation, 100000) || generation < 1) return null;
    planLabel = planState === 'active' ? '계획에 들어 있어요' : '계획에서 뺐어요';
  }
  const state = raw.state as State;
  return {
    key: raw.case_id, href: `/cases/${encodeURIComponent(raw.case_id)}`, summary: raw.summary,
    featureLabel: FEATURE_LABEL[raw.feature_id], state, stateLabel: STATE_LABEL[state], planLabel,
    updatedAt: raw.updated_at,
  };
}

function parseGoal(raw: unknown, storeId: string): GoalRow | null {
  if (!record(raw) || Object.keys(raw).some((key) => !GOAL_KEYS.has(key))
    || !uuid(raw.goal_id) || typeof raw.store_id !== 'string' || raw.store_id.toLowerCase() !== storeId.toLowerCase()
    || !date(raw.accepted_at) || !date(raw.expires_at)
    || new Date(raw.expires_at) <= new Date(raw.accepted_at)
    || !count(raw.item_count, 20) || raw.item_count < 1
    || typeof raw.own !== 'boolean' || !Array.isArray(raw.items) || raw.items.length > raw.item_count
    || !record(raw.counts) || Object.keys(raw.counts).length !== STATES.length) return null;
  if (raw.own ? typeof raw.title !== 'string' || !raw.title.trim() : raw.title !== null) return null;
  const items: GoalItemRow[] = [];
  const seen = new Set<string>();
  for (const entry of raw.items) {
    const item = parseItem(entry, raw.own);
    if (!item || seen.has(item.key)) return null;
    seen.add(item.key);
    items.push(item);
  }
  const counts = {} as Record<State, number>;
  for (const state of STATES) {
    counts[state] = items.filter((item) => item.state === state).length;
    if (raw.counts[state] !== counts[state]) return null;
  }
  // 새 필드는 이전 응답에 없을 수 있어 빠지면 비어 있는 것으로 읽는다. 있으면 엄격하게 검사한다.
  const rawOutcome = raw.outcome ?? null;
  const rawPlan = raw.plan_revision ?? null;
  const rawDerived = raw.derived ?? [];
  if (!raw.own && (rawOutcome !== null || rawPlan !== null
    || !Array.isArray(rawDerived) || rawDerived.length > 0)) return null;
  const outcome = rawOutcome === null ? null : parseOutcome(rawOutcome);
  if (rawOutcome !== null && !outcome) return null;
  if (rawPlan !== null && (!count(rawPlan, 100000))) return null;
  if (!Array.isArray(rawDerived) || rawDerived.length > MAX_DERIVED) return null;
  const derived: GoalDerivedRow[] = [];
  for (const entry of rawDerived) {
    const work = parseDerived(entry);
    if (!work || seen.has(work.key)) return null;
    seen.add(work.key);
    derived.push(work);
  }
  const open = items.filter((item) => (OPEN as readonly string[]).includes(item.state));
  const breakdown: string[] = [];
  if (counts.in_progress) breakdown.push(`진행 중 ${counts.in_progress}개`);
  if (counts.awaiting_decision) breakdown.push(`판단 대기 ${counts.awaiting_decision}개`);
  if (counts.stopped) breakdown.push(`중지 ${counts.stopped}개`);
  if (counts.failed) breakdown.push(`마치지 못함 ${counts.failed}개`);
  const unmatched = raw.item_count - items.length;
  return {
    key: raw.goal_id,
    heading: raw.own ? String(raw.title) : OTHER_MANAGER_GOAL,
    own: raw.own,
    total: raw.item_count,
    progressLabel: `${raw.item_count}개 중 ${counts.done}개 완료`,
    breakdown,
    unmatchedLabel: unmatched > 0 ? `아직 확인되지 않은 항목이 ${unmatched}개 있어요.` : null,
    disclaimer: GOAL_DISCLAIMER,
    openItems: open,
    closedItems: items.filter((item) => !open.includes(item)),
    acceptedAt: raw.accepted_at,
    outcome,
    planLabel: rawPlan === null ? null : `계획 ${rawPlan}번째 수정`,
    derived,
  };
}

export function parseGoalProgress(payload: unknown, storeId: string): GoalProgressView | null {
  if (!UUID.test(storeId) || !record(payload) || Object.keys(payload).some((key) => !['goals', 'as_of'].includes(key))
    || !Array.isArray(payload.goals) || payload.goals.length > 50 || !date(payload.as_of)) return null;
  const goals: GoalRow[] = [];
  const seen = new Set<string>();
  for (const entry of payload.goals) {
    const goal = parseGoal(entry, storeId);
    if (!goal || seen.has(goal.key)) return null;
    seen.add(goal.key);
    goals.push(goal);
  }
  return { goals, asOf: payload.as_of };
}
