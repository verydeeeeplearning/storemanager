import { NextResponse } from 'next/server';
import { explicitSessionCommand } from '@/lib/operation-scheduling';
import { demandAmount } from '@/lib/inventory-demand';

import { upstreamGateFlagOf, type Plan40Flag } from '@/lib/feature-flags';

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
const FEATURE_ID = /^F(?:0[1-9]|10)$/;
const GRANT_MATCH_STATUSES = new Set(['pass', 'fail', 'unknown']);
const CUSTOMER_CASE_STATES = new Set([
  'received',
  'triaged',
  'facts_requested',
  'draft_ready',
  'awaiting_response_approval',
  'published_manually_attested',
  'publish_provider_accepted',
  'publish_provider_delivered',
  'waiting_customer',
  'resolved',
  'reopened',
  'needs_scoped_specialist_or_owner',
]);
const INCIDENT_STATES = new Set([
  'reported',
  'acknowledged',
  'active',
  'needs_takeover',
  'resolved',
  'reopened',
]);
const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;
const ISO_MONTH = /^\d{4}-(?:0[1-9]|1[0-2])$/;
const SHA256 = /^[0-9a-f]{64}$/;
const OPAQUE_REF = /^[A-Za-z0-9._:/-]{1,500}$/;
const PLAN_REF = /^plan:[A-Za-z0-9._:/-]+$/;
const MONITORING_REF = /^monitoring:[A-Za-z0-9._:/-]+$/;
const TRACE_REF = /^[A-Za-z0-9_.:-]{1,120}$/;
const MAX_RESPONSE_BYTES = 1024 * 1024;
const MAX_REQUEST_BYTES = 32 * 1024;
const SAFE_UPSTREAM_STATUS = new Set([400, 401, 403, 404, 409, 410, 422, 424, 429, 503]);

// 🔒 재시도가 통하지 않는 실패에 재시도를 권하지 않는다.
//    `retryable:false` 를 달아 놓고 본문에 "잠시 후 다시" 를 실으면 두 신호가 서로 반대를
//    가리키고, 사용자는 기계 판독용 플래그가 아니라 **문구**를 믿는다 — 그리고 영원히
//    기다린다. 세션 만료(401)와 사라진 자원(404·410)이 특히 그렇다.
//    여기 없는 상태는 기본 문구(재시도)로 떨어지므로, 새 영구 실패를 추가할 때 등재한다.
const UPSTREAM_SAFE_ACTION: Record<number, string> = {
  401: '세션이 만료되었습니다 — 다시 로그인해 주세요.',
  403: '허용된 매장과 역할을 확인해 주세요.',
  404: '목록에서 다시 선택해 주세요.',
  410: '목록에서 다시 선택해 주세요.',
  // 🔒 409 는 **실패가 아니라 상태 변화**다 — 버전 충돌이거나, 같은 대상에 이미 접수된
  //    요청이 있다는 뜻이다(예: 근태 정정의 `record_conflict`). 같은 요청을 다시 보내면
  //    같은 409 가 온다. 기본 문구("잠시 후 다시 조회")를 그대로 쓰면 사용자는 될 때까지
  //    다시 누른다.
  409: '이미 접수되었거나 상태가 바뀌었습니다 — 최신 상태를 확인해 주세요.',
  // 🔒 422 는 요청 자체가 틀린 것이다. 시간이 고쳐 주지 않는다.
  422: '입력한 내용을 확인한 뒤 다시 시도해 주세요.',
};

type FetchLike = typeof fetch;

export const managerRequestMaxBytes = MAX_REQUEST_BYTES;

export type ManagerProxyInput = {
  accessToken: string;
  apiUrl: string;
  path: string;
  requestSignal: AbortSignal;
  searchParams?: URLSearchParams;
  query?: Readonly<Record<string, string>>;
  fetchImpl?: FetchLike;
  timeoutMs?: number;
  /** 상류가 `Idempotency-Key` 헤더로 요구하는 쓰기의 키. 라우트가 먼저 검증한다. */
  idempotencyKey?: string;
  /**
   * 화면이 상태를 구분해야 하는 상류 `detail` 코드 allowlist.
   * 🔒 목록에 있는 고정 어휘만 통과한다. 그 밖의 본문은 계속 버린다.
   */
  upstreamDetails?: ReadonlySet<string>;
};

export type ManagerJsonProxyInput = ManagerProxyInput & {
  body: unknown;
};

export function managerError(
  status: number,
  code: string,
  message: string,
  retryable: boolean,
  nextSafeAction: string,
  traceRef: string | null = null,
  detail?: string,
) {
  return NextResponse.json(
    {
      code,
      message,
      retryable,
      next_safe_action: nextSafeAction,
      trace_ref: traceRef,
      ...(detail === undefined ? {} : { detail }),
    },
    { status, headers: { 'cache-control': 'no-store' } },
  );
}

/** upstream 오류 본문의 상한. 게이트(~60바이트)와 FastAPI `detail`(수십 바이트)만 읽는다. */
const MAX_ERROR_BODY_BYTES = 4096;

/**
 * upstream 오류 본문을 크기 상한 안에서 JSON 으로 읽는다. 읽지 못하면 `undefined`.
 *
 * 🔒 **반환값을 그대로 흘려보내지 않는다.** upstream 오류 본문은 내부 메시지를 담을 수
 *    있다. 호출자는 `upstreamGateFlagOf`(알려진 플래그)와 `allowlistedDetail`(고정 어휘)로만
 *    값을 꺼내고, 그 밖의 필드는 버린다.
 */
async function readUpstreamError(upstream: Response): Promise<unknown> {
  if (!(upstream.headers.get('content-type') ?? '').includes('application/json')) return undefined;
  // ⚠️ `content-length` 는 **있다고 가정하지 않는다.** 중간 프록시가 chunked 로 다시
  //    실어 보내면 헤더가 사라지고, 헤더를 전제로 짜면 게이트 판별이 그때부터 조용히
  //    실패한다(테스트는 통과한 채로). 있으면 먼저 걸러 내고, 없으면 읽고 나서 잰다 —
  //    ok 경로가 이미 쓰는 방식과 같다.
  const declared = Number(upstream.headers.get('content-length') ?? '0');
  if (Number.isFinite(declared) && declared > MAX_ERROR_BODY_BYTES) return undefined;
  let payload: unknown;
  try {
    const text = await upstream.text();
    if (Buffer.byteLength(text, 'utf8') > MAX_ERROR_BODY_BYTES) return undefined;
    payload = JSON.parse(text);
  } catch {
    return undefined;
  }
  return payload;
}

function allowlistedDetail(
  payload: unknown,
  allowed: ReadonlySet<string> | undefined,
): string | undefined {
  if (!allowed || typeof payload !== 'object' || payload === null) return undefined;
  const detail = (payload as Record<string, unknown>).detail;
  return typeof detail === 'string' && allowed.has(detail) ? detail : undefined;
}

/**
 * 기능 게이트 응답.
 *
 * 🔒 **`retryable` 은 `false` 다.** 플래그가 꺼진 기능은 다시 조회해도 열리지 않는다.
 *    여기서 `true` 를 주면 클라이언트는 영원히 성공하지 않을 재시도를 계속하고,
 *    사용자는 "잠시 후"가 오지 않는다는 것을 알 방법이 없다.
 */
export function featureGateError(flag: Plan40Flag | null, traceRef: string | null = null) {
  return NextResponse.json(
    {
      code: 'manager_upstream_feature_disabled',
      message: '아직 열리지 않은 기능입니다.',
      retryable: false,
      next_safe_action: '준비 중인 기능입니다 — 지금은 다른 기능을 이용해 주세요.',
      trace_ref: traceRef,
      featureFlag: flag,
    },
    { status: 503 },
  );
}

export function managerApiBase(raw: string): string | null {
  try {
    const url = new URL(raw);
    if (!['http:', 'https:'].includes(url.protocol)) return null;
    if (url.username || url.password || url.search || url.hash) return null;
    return url.toString().replace(/\/$/, '');
  } catch {
    return null;
  }
}

export function managerStoreId(params: URLSearchParams): string | null | undefined {
  const values = params.getAll('storeId');
  if (values.length === 0) return undefined;
  if (values.length !== 1 || !UUID.test(values[0])) return null;
  return values[0].toLowerCase();
}

export function managerCaseId(value: string): string | null {
  return UUID.test(value) ? value.toLowerCase() : null;
}

export function managerFeatureId(value: string): string | null {
  return FEATURE_ID.test(value) ? value : null;
}

export function grantOpportunityId(value: string): string | null {
  return UUID.test(value) ? value.toLowerCase() : null;
}

function one(params: URLSearchParams, key: string): string | null | undefined {
  const values = params.getAll(key);
  if (values.length === 0) return undefined;
  return values.length === 1 ? values[0] : null;
}

export function delegationPolicyQuery(
  params: URLSearchParams,
): Readonly<Record<string, string>> | null {
  const storeId = managerStoreId(params);
  const featureId = one(params, 'featureId');
  if (storeId === null || featureId === null) return null;
  if (featureId !== undefined && !FEATURE_ID.test(featureId)) return null;
  return {
    ...(storeId ? { storeId } : {}),
    ...(featureId ? { featureId } : {}),
  };
}

export function grantMatchQuery(
  params: URLSearchParams,
): Readonly<Record<string, string>> | null {
  const storeId = managerStoreId(params);
  const status = one(params, 'status');
  if (!storeId || status === null || (status !== undefined && !GRANT_MATCH_STATUSES.has(status))) {
    return null;
  }
  return { store_id: storeId, ...(status ? { status } : {}) };
}

function validDate(value: string | undefined): value is string {
  if (!value || !ISO_DATE.test(value)) return false;
  const parsed = new Date(`${value}T00:00:00Z`);
  return !Number.isNaN(parsed.valueOf()) && parsed.toISOString().slice(0, 10) === value;
}

export function storeDateQuery(
  params: URLSearchParams,
): Readonly<Record<string, string>> | null {
  const storeId = managerStoreId(params);
  const date = one(params, 'date');
  if (!storeId || date === null || !validDate(date)) return null;
  return { store_id: storeId, date };
}

export function storeMonthQuery(
  params: URLSearchParams,
): Readonly<Record<string, string>> | null {
  const storeId = managerStoreId(params);
  const month = one(params, 'month');
  if (!storeId || month === null || !month || !ISO_MONTH.test(month)) return null;
  return { store_id: storeId, month };
}

export function attendanceExceptionQuery(
  params: URLSearchParams,
): Readonly<Record<string, string>> | null {
  const storeId = managerStoreId(params);
  const dateFrom = one(params, 'dateFrom');
  const dateTo = one(params, 'dateTo');
  if (
    !storeId ||
    dateFrom === null ||
    dateTo === null ||
    !validDate(dateFrom) ||
    !validDate(dateTo) ||
    dateFrom > dateTo
  ) {
    return null;
  }
  return { store_id: storeId, date_from: dateFrom, date_to: dateTo };
}

/**
 * `GET /v1/attendance/today` 의 질의.
 *
 * ⚠️ 이 엔드포인트만 **`storeId`(camelCase)** 를 받는다 — 같은 파일의 다른 헬퍼들이
 *    `store_id` 로 넘기는 것과 다르다(백엔드가 `Query(alias="storeId")` 로 선언했다).
 *    맞춰 주지 않으면 422 가 나고, 화면에는 "불러오지 못함"으로만 보인다.
 */
export function clockTodayQuery(
  params: URLSearchParams,
): Readonly<Record<string, string>> | null {
  const storeId = managerStoreId(params);
  return storeId ? { storeId } : null;
}

/**
 * `GET /v1/attendance` 의 질의 — 근태 이력 `F3b`.
 *
 * ⚠️ **`storeMonthQuery` 와 헷갈리기 쉽다.** 이름도 인자도 같아 보이지만 그쪽은
 *    `store_id`(snake)를 내보낸다. 이 엔드포인트는 `storeId`(camel)를 요구하므로
 *    바꿔 쓰면 **422** 이고, 화면에는 "불러오지 못했습니다" 로만 보인다.
 *
 * 🔒 **`staffId` 를 받지 않는다.** 백엔드가 직원 호출이면 본인으로 덮어쓰고, 남의 id 를
 *    명시하면 403 이다. 전달 통로 자체를 두지 않아야 점주 화면에 재사용될 때 새지 않는다.
 */
export function attendanceMonthQuery(
  params: URLSearchParams,
): Readonly<Record<string, string>> | null {
  const storeId = managerStoreId(params);
  const month = one(params, 'month');
  if (!storeId || month === null || !month || !ISO_MONTH.test(month)) return null;
  return { storeId, month };
}

export function customerCaseQuery(
  params: URLSearchParams,
): Readonly<Record<string, string>> | null {
  const storeId = managerStoreId(params);
  const state = one(params, 'state');
  if (!storeId || state === null || (state !== undefined && !CUSTOMER_CASE_STATES.has(state))) {
    return null;
  }
  return { storeId, ...(state ? { state } : {}) };
}

export function incidentQuery(
  params: URLSearchParams,
): Readonly<Record<string, string>> | null {
  const storeId = managerStoreId(params);
  const state = one(params, 'state');
  if (!storeId || state === null || (state !== undefined && !INCIDENT_STATES.has(state))) {
    return null;
  }
  return { storeId, ...(state ? { state } : {}) };
}

export function storeRangeQuery(
  params: URLSearchParams,
): Readonly<Record<string, string>> | null {
  const storeId = managerStoreId(params);
  const dateFrom = one(params, 'dateFrom');
  const dateTo = one(params, 'dateTo');
  if (
    !storeId
    || dateFrom === null
    || dateTo === null
    || !validDate(dateFrom)
    || !validDate(dateTo)
    || dateFrom > dateTo
  ) return null;
  const days = (Date.parse(`${dateTo}T00:00:00Z`) - Date.parse(`${dateFrom}T00:00:00Z`)) / 86_400_000;
  return days <= 42 ? { store_id: storeId, date_from: dateFrom, date_to: dateTo } : null;
}

export function managerPathToken(value: string, max = 120): string | null {
  return value.length > 0 && value.length <= max && /^[A-Za-z0-9._:-]+$/.test(value)
    ? value
    : null;
}

/**
 * 재고 품목 식별자를 경로에 실을 수 있는가 (PLAN_54 C8 Phase 3).
 *
 * 🔴 **`managerPathToken` 을 쓸 수 없다.** 그것은 ASCII 만 통과시키는데, 재고 스냅샷은
 *    sku 를 자유 문자열(1..200)로 받는다 — 즉 점주가 *"원두-1kg"* 로 재고를 넣을 수
 *    있다. 그 sku 에 정책을 걸 수 없으면 그 품목은 **영원히 `policy_missing`** 이고,
 *    화면은 *"발주 정책이 없습니다"* 라고만 말한다. 넣을 문이 없어서 없는 것인데.
 *
 * 🔒 막는 것은 **경로를 깨뜨리는 것**뿐이다 — 제어문자와 경로 구분자. 나머지는
 *    `encodeURIComponent` 가 안전하게 싣는다(백엔드 길이 상한과 같은 200).
 */
export function managerSkuToken(value: string): string | null {
  const trimmed = value.trim();
  return trimmed.length > 0 && trimmed.length <= 200 && !/[\p{C}\/\\]/u.test(trimmed)
    ? trimmed
    : null;
}

type JsonRecord = Record<string, unknown>;
type Check = (value: unknown) => boolean;

function record(value: unknown): value is JsonRecord {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function shape(
  value: unknown,
  required: Readonly<Record<string, Check>>,
  optional: Readonly<Record<string, Check>> = {},
): value is JsonRecord {
  if (!record(value)) return false;
  const allowed = new Set([...Object.keys(required), ...Object.keys(optional)]);
  return Object.keys(value).every((key) => allowed.has(key))
    && Object.entries(required).every(([key, check]) => Object.hasOwn(value, key) && check(value[key]))
    && Object.entries(optional).every(([key, check]) => !Object.hasOwn(value, key) || check(value[key]));
}

const text = (min: number, max: number, pattern?: RegExp): Check => (value) =>
  typeof value === 'string'
  && value.trim().length >= min
  && value.length <= max
  && (!pattern || pattern.test(value));
const integer = (min: number, max = Number.MAX_SAFE_INTEGER): Check => (value) =>
  Number.isInteger(value) && Number(value) >= min && Number(value) <= max;
const number = (min: number, max: number): Check => (value) =>
  typeof value === 'number' && Number.isFinite(value) && value >= min && value <= max;
const literal = (...values: readonly unknown[]): Check => (value) => values.includes(value);
const uuid: Check = (value) => typeof value === 'string' && UUID.test(value);
const hash: Check = (value) => typeof value === 'string' && SHA256.test(value);
const opaque: Check = (value) => typeof value === 'string' && OPAQUE_REF.test(value);
const isoDate: Check = (value) => typeof value === 'string' && validDate(value);
const isoTime: Check = (value) => typeof value === 'string'
  && /(?:Z|[+-]\d{2}:\d{2})$/.test(value)
  && !Number.isNaN(Date.parse(value));
const list = (check: Check, min = 0, max = 100): Check => (value) =>
  Array.isArray(value) && value.length >= min && value.length <= max && value.every(check);

const stockQuantityWithPrecision = (places: number): Check => value => {
  if (typeof value !== 'number' && typeof value !== 'string') return false;
  const raw = String(value);
  if (!new RegExp(`^\\d{1,13}(?:\\.\\d{1,${places}})?$`).test(raw)) return false;
  const [whole, fraction = ''] = raw.split('.');
  const scale = 10n ** BigInt(places);
  return BigInt(whole) * scale + BigInt(fraction.padEnd(places, '0'))
    <= 1_000_000_000_000n * scale;
};
const stockQuantity = stockQuantityWithPrecision(9);

const expectedVersion = { expectedVersion: integer(1) };
const reason = text(1, 1000);
const idempotency = text(1, 200);
const factField = literal('biz_type', 'region', 'annual_revenue_krw', 'employee_count');

export function delegationPolicyMutation(value: unknown): JsonRecord | null {
  const namedNonNegative: Check = (candidate) => record(candidate)
    && Object.keys(candidate).length <= 100
    && Object.entries(candidate).every(([key, amount]) => (
      key.trim().length > 0 && key.length <= 120 && integer(0)(amount)
    ));
  if (!shape(value, {
    scope_kind: literal('TENANT', 'STORE', 'FEATURE', 'STORE_FEATURE'),
    expected_version: integer(0),
    goal: text(1, 500),
    thresholds: namedNonNegative,
    digest_schedule: list(text(1, 120), 0, 50),
    escalation_chain: list(text(1, 120), 0, 50),
    allowed_a0_actions: list(text(1, 120), 0, 100),
    a1_bundle_limits: namedNonNegative,
    forbidden_actions: list(text(1, 120), 0, 100),
    idempotency_key: text(8, 200),
  }, {
    store_id: uuid,
    feature_id: (candidate) => typeof candidate === 'string' && FEATURE_ID.test(candidate),
    retention_days: integer(1, 3650),
    effective_from: isoTime,
    expires_at: isoTime,
  })) return null;
  const scope = String(value.scope_kind);
  const hasStore = Object.hasOwn(value, 'store_id');
  const hasFeature = Object.hasOwn(value, 'feature_id');
  const expectedScope = {
    TENANT: [false, false], STORE: [true, false],
    FEATURE: [false, true], STORE_FEATURE: [true, true],
  }[scope];
  if (!expectedScope || hasStore !== expectedScope[0] || hasFeature !== expectedScope[1]) {
    return null;
  }
  if (
    typeof value.effective_from === 'string'
    && typeof value.expires_at === 'string'
    && Date.parse(value.expires_at) <= Date.parse(value.effective_from)
  ) return null;
  return value;
}

export type FeatureMutationKind =
  | 'operation-template' | 'operation-evidence' | 'operation-evidence-decision' | 'operation-waive'
  | 'operation-reassign' | 'operation-notification-preview'
  // 🔴 C5 Phase 1 — 세션 수명주기. 서비스에는 있었는데 문이 없어 점검이 시작될 수 없었다.
  | 'operation-session' | 'operation-session-open' | 'operation-session-close'
  // 🔴 C5 Phase 6 — 업무 지시. 백엔드에 3라우트가 다 있었는데 웹 소비자가 0건이었다.
  | 'staff-task' | 'staff-task-status'
  // 🔵 PLAN_57 Phase 5 — 자동배정. 담당자를 **받지 않는** 것이 이 계약의 요점이다.
  | 'staff-task-auto-assign'
  | 'schedule-cycle' | 'schedule-draft' | 'vacancy-detect'
  | 'vacancy-response' | 'vacancy-withdrawal' | 'vacancy-objection' | 'vacancy-fairness-review'
  // 결원에서 대체 근무자를 고르고 확정 근무표의 개정 초안을 만든다 (P71-F019).
  | 'vacancy-selection' | 'vacancy-revision-draft'
  // 🔴 C6 Phase 3 — 직원 근무 가능 입력. 백엔드 문은 있었는데 그 문을 열 `cycle_id`·
  //    `expected_version` 을 **직원에게 알려 주는 읽기가 없어** 부를 수 없었다.
  | 'schedule-availability'
  // 🔴 C6 Phase 5 — 확정 승인 요청. 초안을 승인 검토함으로 올리는 **유일한** 문인데
  //    웹 소비자가 0건이라, 만든 초안이 어디로도 가지 못했다.
  | 'schedule-approval-request' | 'schedule-acknowledgement'
  // 직원 이견과 점주 답변 (P71-F022). 이견은 근무표를 바꾸지 않는다.
  | 'schedule-objection' | 'schedule-objection-response'
  // 점주가 요일별 필요 인원을 저장한다. 근무표의 부족 구간은 이 값으로 서버가 계산한다 (P71-F018).
  | 'staffing-demand'
  | 'attendance-correction' | 'attendance-decision' | 'attendance-dispute'
  | 'attendance-withdraw' | 'attendance-clock-in' | 'attendance-clock-out'
  // 끝난 확정 근무에 기록이 없을 때 관리자가 '기록 없음' 행을 연다 (P71-F020).
  | 'attendance-open-record'
  // 퇴근을 누르지 않은 출근 세션을 점주가 퇴근 시각을 입력해 닫는다 (P71-F020).
  | 'attendance-close-session'
  | 'dossier-create' | 'dossier-answers' | 'dossier-preparation'
  // 점주가 공고 원문을 읽고 요건을 확인했다는 기록 (P71-F030 후보 3).
  | 'grant-requirement-confirmation'
  | 'dossier-version' | 'dossier-review' | 'dossier-manual-submission'
  | 'dossier-supplement' | 'order-version' | 'order-export'
  | 'order-manual-attestation' | 'order-arrival' | 'customer-draft'
  | 'customer-fact-response' | 'customer-manual-attestation'
  | 'customer-reopen' | 'customer-resolve'
  | 'incident-intake' | 'redacted-summary'
  // 🔴 PLAN_61 P6.13 — 확인 카드의 ✓/✗/철회. 셋이 **같은 모양**이라 kind 하나다.
  //    이것은 저장이 아니라 **권한 발급**이다 — ✓ 하나가 그 기준을 M2(차단 가능)로 올린다.
  | 'standard-decision'
  // 🔴 PLAN_61 P8.4 — 자율도 승급. 승인은 `autonomy_state` 의 레벨을 올려 **기록**한다.
  //    2026-10-08 PLAN_70 D-42: 그 레벨을 읽는 코드가 없어서(판정 자율도는 `PolicySnapshot` 에
  //    필드가 없어 항상 기본값 L3) 지금은 승인이 판단에 닿지 않는다. 종전에는 "L3 을 넘으면
  //    사람 확인이 빠진다" 고 적었는데 사실이 아니었다.
  | 'promotion-decision'
  | 'menu-cost-entry' | 'sales-entry' | 'margin-observation'
  // 🔴 PLAN_56 Phase 3 — 공헌이익·손익분기의 입력구. 마진 화면은 오래
  //    **재료비 하나만** 뻐서, 컵·뚜꺼·홀더가 들어가는 마진이 실제보다 높게 보였다.
  | 'menu-variable-cost-entry' | 'store-fixed-cost-entry'
  | 'incident-fact' | 'incident-acknowledge' | 'incident-takeover'
  | 'incident-step' | 'incident-closure' | 'incident-reopen' | 'campaign-plan'
  | 'campaign-inventory-unit-acknowledgement'
  | 'campaign-manual-result'
  | 'customer-intake' | 'customer-fact-request'
  | 'customer-segment' | 'campaign-draft'
  // 🔴 C8 Phase 3 — 재고 정책·스냅샷. 백엔드 문 둘이 다 있었는데 **BFF 가 없었다.**
  //    읽기(`/v1/inventory/status`)만 뚫려 있어서, 화면은 *"발주 정책이 없습니다"* 를
  //    보여 주면서 그 정책을 만들 방법을 주지 않았다.
  | 'inventory-policy' | 'inventory-snapshot' | 'inventory-movement' | 'forecast-actuals'
  | 'stock-reservation' | 'stock-reservation-event'
  | 'inventory-demand' | 'inventory-order-allocation' | 'inventory-supplier-event'
  | 'inventory-delivery-promise'
  | 'inventory-pending-reallocation'
  | 'inventory-received-stock'
  // 🔴 C8 Phase 6 — 발주안을 **만드는** 문. 이것이 없어서 발주안 목록이 영원히 비었고,
  //    빈 목록은 "발주할 것이 없다" 로 읽혔다. 실제로는 만들 문이 없었다.
  | 'order-recommendation'
  // 🔴 PLAN_57 Phase 3·4 — 점검 사진 **제출·판정**. 그전까지 `manual_checks` 는 읽는 쪽만
  //    있고 쓰는 쪽이 통째로 없었다(업로드 드라이버·수신 use case 는 완성돼 있었고
  //    호출자가 0건). 화면의 `체크 판정` 이 영구 공백이었던 이유가 이것이다.
  | 'manual-check-submit' | 'manual-check-judge';

/** Exact browser-to-BFF bodies. Actor, role and tenant fields are never accepted. */
export function featureMutation(
  kind: FeatureMutationKind,
  value: unknown,
): JsonRecord | null {
  const evidenceRule: Check = (item) => shape(item, {
    allowedKinds: list(literal('check', 'text', 'photo', 'acknowledgment'), 1, 4),
    minimumCount: integer(0, 20),
    acknowledgmentRequired: literal(true, false),
  });
  const templateItem: Check = (item) => shape(item, {
    itemId: text(1, 100), label: text(1, 300), requiredRole: text(1, 100),
    dueOffsetMinutes: integer(-1440, 1440), severityOnMiss: literal('info', 'warning', 'critical'),
    evidenceRule, privacyClass: literal('public', 'internal', 'personal', 'restricted'),
  });
  const sessionAssignment: Check = (item) =>
    shape(item, { itemId: text(1, 100), assigneeId: text(1, 200) });
  const scheduleAssignment: Check = (item) => shape(item, {
    assignment_id: text(1, 120), staff_id: text(1, 120), start_at: isoTime,
    end_at: isoTime, break_minutes: integer(0, 1440),
    availability_basis: literal('manager_attestation', 'missing'),
  }, { role: (value) => value === null || text(1, 120)(value), availability_ref: text(1, 300) });
  const uncoveredSlot: Check = (item) => shape(item, {
    start_at: isoTime, end_at: isoTime, shortfall: integer(1, 100),
  }, { role: text(1, 120) });
  // 🔒 백엔드 `AvailabilityWindowDTO` 와 같은 모양이다 — `start < end` 와 주기 안쪽
  //    검사는 상류가 다시 한다. 여기서 막는 이유는 422 가 화면에 *"보내지 못했습니다"*
  //    로만 보이기 때문이다.
  const availabilityWindow: Check = (item) => shape(item, { start_at: isoTime, end_at: isoTime });
  const demandSlot: Check = (item) => shape(item, {
    weekday: integer(1, 7), start_minute: integer(0, 1439),
    end_minute: integer(1, 1440), required: integer(1, 100),
  });
  // 🔒 재고 한 줄. `confidence` 는 0..1 이고 `dailyUsageUnits` 는 소수를 받는다
  //    (하루 0.5개씩 나가는 품목이 있다 — 정수로 좁히면 그 품목은 발주 판단에서 빠진다).
  const inventoryLine: Check = (item) => shape(item, {
    sku: text(1, 200), quantity: stockQuantity, unit: text(1, 30),
    dailyUsageUnits: number(0, 1_000_000), unitCostKrw: integer(0, 1_000_000_000),
    confidence: number(0, 1),
  });
  const proposedChange: Check = (item) => shape(item, {}, {
    actualIn: isoTime, actualOut: isoTime, breakMinutes: integer(0, 1440),
    status: literal('on_time', 'late', 'record_missing', 'confirmed_absence', 'sick_leave', 'early_leave', 'unscheduled'),
    absenceReason: text(1, 500),
  }) && Object.keys(item as JsonRecord).length > 0;
  const documentCandidate: Check = (item) => shape(item, {
    document_ref: text(1, 500, /^document:approved:[A-Za-z0-9._:/-]+$/), source_sha256: hash,
  });
  const safeAnswer: Check = (item) => shape(item, {
    field: factField, safe_fact_ref: text(1, 500, /^safe-fact:[A-Za-z0-9._:/-]+$/), source_sha256: hash,
  });
  const valueAnswer: Check = (item) => shape(item, {
    field: factField,
    value: (candidate) => typeof candidate === 'string' ? text(1, 512)(candidate) : integer(0, Number.MAX_SAFE_INTEGER)(candidate),
  }) && (() => {
    const row = item as JsonRecord;
    if (!['annual_revenue_krw', 'employee_count'].includes(String(row.field))) return true;
    const value = String(row.value);
    const maximum = row.field === 'employee_count' ? 2147483647n : 9223372036854775807n;
    return /^[0-9]{1,19}$/.test(value) && BigInt(value) <= maximum;
  })();
  const orderLine: Check = (item) => shape(item, {
    sku: text(1, 200), unit: text(1, 30), quantity: integer(0), unitCostKrw: integer(0),
  });
  // P71-F034: 이카운트용 파일의 열 설정. 서버가 같은 규칙으로 다시 검증한다.
  const ecountColumn: Check = (item) => shape(item, {
    field: literal('order_date', 'supplier_code', 'item_code', 'quantity', 'unit',
      'unit_price_krw', 'amount_krw', 'memo'),
    header: text(1, 40),
  });
  const arrivalLine: Check = (item) => shape(item, {
    sku: text(1, 200), unit: text(1, 30), quantity: stockQuantity,
  });
  const offer: Check = (item) => shape(item, {
    benefit_type: literal('percent_discount', 'amount_discount'), benefit_value: integer(1),
    message_fact_token: text(2, 40), menu_scope: list(opaque, 1, 100), inventory_cap: integer(0),
    valid_from: isoTime, valid_until: isoTime, budget_cap_krw: integer(0), margin_floor_rate: number(0, 1),
  });

  const valid = (() => {
    switch (kind) {
      /*
       * PLAN_54 C2 Phase 3·4 — 점주가 직접 적는 매출·원가.
       *
       * 🔒 **금액을 받지 않는다.** 마진은 `설정된 판매가 × 수량` 으로 계산되고
       *    (`sales_value_basis`), 여기서 금액을 따로 받으면 두 숫자가 갈려 화면이
       *    스스로 *"판매 금액이 설정된 판매가와 다릅니다"* 를 만들어 낸다.
       *
       * 🔒 **`source` 도 받지 않는다.** 수기 입력이 POS 인 척하면 자료 충실도가 부풀고,
       *    그 숫자가 화면이 "이 숫자 얼마나 믿을 수 있나" 에 답하는 근거다. 서버가
       *    `user_input` 으로 못박는다 — 브라우저가 고를 수 있으면 그 못이 아니다.
       */
      case 'menu-cost-entry': return shape(value, {
        store_id: uuid, menu_id: text(1, 200), name: text(1, 200),
        unit_cost_krw: integer(0, 100_000_000), sell_price_krw: integer(0, 100_000_000),
      }, { effective_from: isoDate });
      /*
       * 🔴 **세 칸을 전부 받는다 — 부분 갱신을 허용하지 않는다.**
       *    하나만 오면 *"나머지를 지운 것"* 과 *"그대로 둔 것"* 을 몸통만 보고
       *    가를 수 없다. 안 드는 항목은 화면이 `0` 을 적게 한다.
       */
      case 'menu-variable-cost-entry': return shape(value, {
        store_id: uuid, menu_id: text(1, 200),
        packaging_krw: integer(0, 100_000_000),
        supplies_krw: integer(0, 100_000_000),
        other_krw: integer(0, 100_000_000),
      }, { effective_from: isoDate });
      /*
       * 🔒 `operating_days_per_month` 는 **`null` 을 허용**한다 — 영업일수를 안 적은
       *    것과 0일 은 다른 뜻이고, 상류는 1~31 밖을 거부한다. 여기서 0 을
       *    통과시키면 화면에는 상류 일반 오류만 뜼고 무엇이 틀렸는지가 사라진다.
       */
      case 'store-fixed-cost-entry': return shape(value, {
        store_id: uuid, monthly_fixed_cost_krw: integer(0, 100_000_000),
      }, {
        operating_days_per_month: (item) => item === null || integer(1, 31)(item),
        effective_from: isoDate,
      });
      case 'sales-entry': return shape(value, {
        store_id: uuid, business_date: isoDate, menu_id: text(1, 200),
        // 🔒 하한이 1 이다 — 0개 판매는 기록할 것이 없고, 음수는 마진표를 조용히 틀리게 한다.
        units_sold: integer(1, 1_000_000), idempotency_key: idempotency,
      });
      /*
       * PLAN_54 C2 Phase 6 — 점주가 "이 계산을 근거로 남긴다" 고 누르는 자리.
       *
       * 🔒 **열쇠 하한이 8자다**(`idempotency` 의 1자가 아니다). 상류가 8자 미만을 422 로
       *    막는데, 그것을 여기서 통과시키면 화면에는 상류 일반 오류만 뜨고 무엇이
       *    틀렸는지 사라진다.
       * 🔒 예외·카드 목록을 **받지 않는다.** 무엇이 문제인지는 서버가 결정론적 규칙으로
       *    판단한다 — 브라우저가 실어 보낼 수 있으면 그건 근거가 아니라 주장이다.
       */
      case 'margin-observation': return shape(value, {
        store_id: uuid, business_date: isoDate, idempotency_key: text(8, 200),
      });
      case 'operation-template': return shape(value, {
        storeId: uuid, operationKind: literal('open', 'close'), effectiveFrom: isoTime,
        timezone: text(1, 100), calendarRule: text(1, 1000), items: list(templateItem, 1, 100),
      });
      // 🔒 `retentionUntil` 은 **선택**이다 — 보존 기간은 서버 정책이 정한다(C5 Phase 4).
      //    필수로 두면 화면이 개인정보 보존 정책의 출처가 된다.
      // 🔒 사진 증빙의 해시·촬영 시각은 서버가 보관한 사진의 값이다. 사진은 `observedAt`·
      //    `contentSha256` 없이 `manual-check:<id>` 만 보내고, 판정 참조와 신뢰도는 받지
      //    않는다(점주의 판정으로만 완료된다). 보내면 서버가 거절하므로 여기서 먼저 막는다.
      case 'operation-evidence': return shape(value, {
        ...expectedVersion, evidenceRef: opaque, kind: literal('check', 'text', 'photo', 'acknowledgment'),
        targetStatus: literal('done', 'missing', 'uncertain', 'rejected'),
        deterministicCheckRefs: list(opaque, 0, 50), purpose: literal('operation_evidence'),
      }, { observedAt: isoTime, contentSha256: hash, retentionUntil: isoTime, consentRef: opaque });
      // 🔒 점주가 항목에 붙은 사진 한 장을 판정한다. 완료는 이 판정으로만 일어난다.
      case 'operation-evidence-decision': return shape(value, {
        ...expectedVersion, evidenceRef: opaque, decision: literal('pass', 'fail'), idempotencyKey: text(8, 200),
      }, { note: text(1, 500) });
      case 'operation-session':
        if (value !== null && typeof value === 'object' && ('declarationRef' in value || 'expectedContentSha256' in value)) return explicitSessionCommand(value);
        return shape(value, {
        storeId: uuid, operationKind: literal('open', 'close'), businessDate: isoDate,
        templateVersion: integer(1), dueAt: isoTime,
        assignments: list(sessionAssignment, 1, 100),
      });
      // 🔒 **본문이 없다.** 세션은 경로에, 매장은 질의에 있다. 빈 객체를 요구하는 것은
      //    까다로워 보이지만, 그래야 여기로 임의의 본문이 흘러가지 않는다.
      case 'operation-session-open': return shape(value, {});
      case 'operation-session-close': return shape(value, {});
      /*
       * PLAN_54 C5 Phase 6 — 업무 지시.
       *
       * 🔒 **`assigneeId` 는 인증 주체 id 다**(`tenant_memberships.user_id`). 화면이
       *    지어낼 수 있는 값이 아니라 `/api/assignable-members` 가 준 것을 되돌려주는
       *    것이고, 상류가 *"이 매장의 active 멤버인가"* 를 다시 확인한다.
       * 🔒 **상태(`status`)를 만들 때 받지 않는다.** 새 지시는 언제나 `todo` 로 시작하고
       *    서버가 그것을 못박는다 — 브라우저가 고를 수 있으면 그건 못이 아니다.
       */
      case 'staff-task': return shape(value, {
        storeId: uuid, assigneeId: text(1, 200), title: text(1, 500),
      }, { dueAt: isoTime });
      // ⚠️ CAS 키가 **없다** — 상류 `PATCH /v1/staff-tasks/{id}` 가 `status` 하나만 받는다.
      //    없는 필드를 여기서 지어내면 상류가 `extra="forbid"` 로 통째로 422 를 낸다.
      case 'staff-task-status': return shape(value, {
        status: literal('todo', 'in_progress', 'done'),
      });
      /**
       * 자동배정 (PLAN_57 Phase 5).
       *
       * 🔒 **`assigneeId` 가 없는 것이 계약이다.** 있으면 *"자동배정인데 사람이 고른 것"*
       *    이 되고 `assignment_origin='auto'` 라는 기록이 거짓이 된다. `shape` 은 선언하지
       *    않은 키를 거부하므로 여기서 그것이 막힌다.
       * 🔒 `dueAt` 은 **필수**다 — 마감이 없으면 *"그 시각에 근무 중인 사람"* 을 물을 수
       *    없고, 상류가 하루치를 마감으로 거르므로 지시가 직원 화면에 뜨지도 않는다.
       */
      case 'staff-task-auto-assign': return shape(value, {
        storeId: uuid, title: text(1, 500), dueAt: isoTime,
      });
      /**
       * 점검 사진 제출 (PLAN_57 Phase 3).
       *
       * ⚠️ **multipart 가 아니라 base64 JSON 이다** — 이 API 의 다른 경로가 전부 JSON 이고
       *    이 프록시 계층이 그 모양을 전제한다(`knowledge.py` 가 같은 이유를 적어 뒀다).
       *
       * 🔒 **여기 상한은 업로드 정책이 아니라 전송 backstop 이다.** 진짜 상한은 백엔드의
       *    `UPLOAD_MAX_BYTES`(기본 10MiB)이고 그것을 넘으면 상류가 거부한다. 두 곳에
       *    같은 숫자를 적으면 한쪽만 바뀌는 날 **자름이 조용히** 생긴다
       *    ([[whose-limit-is-this]]) — 그래서 넉넉히 잡고 판정은 상류에 맡긴다.
       *    (10MiB 의 base64 는 약 13.4MB 다.)
       *
       * 🔒 `submittedBy`·`capturedAt` 을 **받지 않는다.** 제출자는 세션이 정하고 촬영
       *    시각은 서버가 찍는다 — 브라우저가 정하면 마감 판정이 무의미해진다.
       */
      case 'manual-check-submit': return shape(value, {
        storeId: uuid, manualId: text(1, 200), filename: text(1, 300),
        contentType: text(1, 200), contentBase64: text(1, 16_000_000),
      });
      /**
       * 점검 사진 판정 (PLAN_57 Phase 4).
       *
       * 🔒 **판정 어휘를 여기서 다시 적지 않는다.** 정본은 도메인
       *    (`src/domain/value_objects/manual_check.py`)이고, 화면 라벨과의 일치는
       *    `test_manual_check_judgment.py` 가 파일을 읽어 고정한다. 여기 세 번째 목록을
       *    두면 그 센서 밖에서 조용히 갈린다 — 모르는 값은 상류가 422 로 거부한다.
       */
      case 'manual-check-judge': return shape(value, {
        judgment: text(1, 32), idempotencyKey: text(8, 200),
      }, { note: text(1, 2_000) });
      case 'operation-waive': return shape(value, { ...expectedVersion, reasonRef: opaque });
      case 'operation-reassign': return shape(value, {
        ...expectedVersion, itemId: text(1, 100), assigneeId: text(1, 200), reasonRef: opaque,
      });
      case 'operation-notification-preview': return shape(value, {
        ...expectedVersion, itemId: text(1, 100), internalTaskId: uuid, recipientRef: text(1, 200),
        channel: literal('push', 'kakao', 'sms', 'email'), messageRef: opaque,
        deadline: isoTime, idempotencyKey: text(8, 200),
      });
      case 'schedule-cycle': return shape(value, {
        store_id: uuid, week_start: isoDate, timezone: text(1, 100), idempotency_key: idempotency,
      }, { input_deadline: isoTime, planning_deadline: isoTime });
      // 🔴 `input_watermark` 는 **선택**이다 (2026-08-23 실측 정정). 필수로 두는 동안
      //    작성 화면의 "초안 만들기" 는 **한 번도 성공한 적이 없었다** — 이 검사가 400 을
      //    돌려주고 화면에는 *"보내지 못했습니다"* 로만 보였다. 상류 DTO 는 이 필드를
      //    `None` 기본값으로 두고, 값이 있을 때만 CAS 비교를 한다.
      // ⚠️ 그래서 **낙관적 잠금이 아직 걸려 있지 않다.** 점주가 화면을 연 뒤 직원이 근무
      //    가능을 새로 내면, 초안은 조용히 새 입력 위에 만들어진다(409 가 아니라 성공).
      //    그것을 닫으려면 읽기 모델이 워터마크를 화면까지 실어 와야 하는데 그 경로가
      //    아직 없다 — `web/lib/ops-deep.ts` 에 watermark 를 읽는 코드가 0건이다.
      case 'schedule-draft': return shape(value, {
        expected_version: integer(0), assignments: list(scheduleAssignment), uncovered_slots: list(uncoveredSlot),
        soft_tradeoffs: list(text(1, 500)),
        ruleset_version: text(1, 200), idempotency_key: idempotency,
      }, { input_watermark: text(64, 64, /^[0-9a-f]{64}$/) });
      // 🔒 네 목록이 **전부 선택**이다 — 빈 제출("이 주는 다 안 됩니다"도 아니고
      //    "아직 모르겠습니다")도 유효한 의사 표시다. 상류 기본값이 `()` 이므로
      //    빠진 목록은 빈 목록으로 저장된다.
      case 'schedule-availability': return shape(value, {
        expected_version: integer(0), idempotency_key: idempotency,
      }, {
        available_windows: list(availabilityWindow, 0, 50),
        unavailable_windows: list(availabilityWindow, 0, 50),
        preferred_windows: list(availabilityWindow, 0, 50),
        avoid_windows: list(availabilityWindow, 0, 50),
      });
      // 🔒 `channel` 을 받지 않는다 — `kakao_alimtalk` 은 커넥터가 묶여 있지 않아
      //    상류가 `runtime_linkage_status: blocked` 로 돌려준다. 고를 수 있게 두면
      //    "보냈는데 아무 일도 안 일어나는" 갈래를 화면이 스스로 만든다.
      case 'schedule-acknowledgement': return shape(value, {
        expected_draft_version: integer(1),
        expected_content_sha256: text(64, 64, /^[0-9a-f]{64}$/), idempotency_key: idempotency,
      });
      case 'schedule-objection': return shape(value, {
        expected_draft_version: integer(1),
        expected_content_sha256: text(64, 64, /^[0-9a-f]{64}$/),
        reason: text(1, 1000), idempotency_key: idempotency,
      }, { assignment_id: text(1, 200) });
      case 'schedule-objection-response': return shape(value, {
        outcome: literal('noted_no_change', 'revision_planned'),
        note: text(1, 1000), idempotency_key: idempotency,
      });
      case 'staffing-demand': return shape(value, {
        store_id: uuid, expected_version: integer(0), idempotency_key: idempotency,
        slots: list(demandSlot, 1, 100),
      });
      case 'schedule-approval-request': return shape(value, {
        execute_before: isoTime, idempotency_key: idempotency,
      }, { expected_cost_per_recipient_krw: integer(0, 100_000) });
      case 'vacancy-detect': return shape(value, {
        store_id: uuid, date_from: isoDate, date_to: isoDate, timezone: text(1, 100),
      });
      // The existing backend /me handlers derive the staff actor from the session.
      // An unavailable response can omit the private note entirely.
      case 'vacancy-response': return shape(value, {
        response: literal('available', 'partially_available', 'unavailable', 'question'), idempotency_key: idempotency,
        ...((value as JsonRecord)?.response === 'partially_available' ? { available_windows: list(availabilityWindow, 1, 8) } : {}),
      }, { note: (note) => note === null || (typeof note === 'string' && note.length <= 500) });
      case 'vacancy-withdrawal': return shape(value, {
        reason: text(1, 500), idempotency_key: idempotency,
      });
      // 🔒 직원 id 하나만 보낸다. 자리 점유와 제한 조건 재검증은 서버가 한다.
      case 'vacancy-selection': return shape(value, {
        candidate_id: text(1, 120), idempotency_key: idempotency,
      });
      // 🔒 선택 제안 id 하나만 보낸다. 배정과 시간은 서버가 확정 근무표에서 가져온다.
      case 'vacancy-revision-draft': return shape(value, { selection_proposal_id: uuid });
      case 'vacancy-fairness-review': return shape(value, {
        objection_id: uuid, outcome: literal('confirmed_fair', 'adjustment_required'),
        reason: text(1, 1000), idempotency_key: idempotency,
      });
      case 'vacancy-objection': return shape(value, {
        reason: text(1, 1000), idempotency_key: idempotency,
      }, { evidence_refs: list((ref) => typeof ref === 'string', 0, 20) });
      case 'attendance-correction': return shape(value, {
        storeId: uuid, staffId: text(1, 200), originalAttendanceId: uuid,
        proposedChange, reason, evidenceRefs: list(text(1, 300), 0, 20), idempotencyKey: text(8, 200),
      });
      case 'attendance-decision': return shape(value, {
        ...expectedVersion, expectedPreviewHash: hash, decision: literal('approve', 'reject'), reason,
      });
      case 'attendance-dispute': return shape(value, {
        ...expectedVersion, reason, evidenceRefs: list(text(1, 300), 0, 20),
      });
      case 'attendance-withdraw': return shape(value, { ...expectedVersion, reason });
      // 🔒 출퇴근은 **서버가 시각을 찍고** `identity.actor_id` 를 쓴다. 그래서 본문에
      //    시각도 직원 id 도 없다 — 받으면 안 된다. 클라이언트가 시각을 정하면 근태가
      //    클라이언트 시계에 달리고, 직원 id 를 받으면 남의 근태를 찍을 수 있다.
      case 'attendance-clock-in': return shape(value, { storeId: uuid });
      // 🔒 직원·날짜·계획 시간은 서버가 확정 근무에서 가져온다. 본문에는 근무 id 뿐이다.
      case 'attendance-open-record': return shape(value, { storeId: uuid, shiftId: uuid });
      // 🔒 직원·날짜·계획은 받지 않는다. 퇴근 시각과 입력 사유만 사람이 정한다.
      case 'attendance-close-session': return shape(value, {
        storeId: uuid, actualOut: isoTime, breakMinutes: integer(0, 1440), reason: text(1, 500),
      }, { earlyLeaveReason: text(1, 500) });
      case 'attendance-clock-out': return shape(value, { storeId: uuid }, {
        breakMinutes: integer(0, 1440), earlyLeaveReason: text(1, 500),
      });
      case 'dossier-create': return shape(value, {
        store_id: uuid, expected_source_version: hash,
        goal_ref: text(1, 300, /^goal:[A-Za-z0-9._:/-]+$/),
        consent_ref: text(1, 300, /^consent:[0-9a-f-]+$/), retention_until: isoTime,
        missing_fact_fields: list(factField, 0, 4), document_candidates: list(documentCandidate, 0, 50),
        idempotency_key: idempotency,
      });
      case 'grant-requirement-confirmation': return shape(value, {
        store_id: uuid, expected_source_version: hash,
        outcome: literal('met', 'not_met', 'not_applicable'), idempotency_key: idempotency,
      });
      case 'dossier-answers': {
        if (!shape(value, { expected_version: integer(1), answers: list((item) => safeAnswer(item) || valueAnswer(item), 1, 4) }, { idempotency_key: idempotency })) return false;
        const body = value as JsonRecord;
        const answers = body.answers as unknown[];
        return answers.every(safeAnswer) || (answers.every(valueAnswer) && idempotency(body.idempotency_key));
      }
      case 'dossier-version': return shape(value, { expected_version: integer(1) });
      case 'dossier-preparation': return shape(value, {
        expected_version: integer(1), expected_source_version: hash,
        consent_ref: text(1, 300, /^consent:[0-9a-f-]+$/),
        retention_until: isoTime, idempotency_key: idempotency,
      });
      case 'dossier-review': return shape(value, {
        expected_version: integer(1), review_ref: text(1, 500, /^review:[A-Za-z0-9._:/-]+$/), reviewed_at: isoTime,
      });
      case 'dossier-manual-submission': return shape(value, {
        expected_version: integer(1), submitted_at: isoTime, portal: text(1, 200),
        receipt_or_reference: text(1, 500), attachment_refs: list(text(1, 500, /^document:approved:/), 0, 50),
      });
      case 'dossier-supplement': return shape(value, {
        expected_version: integer(1), request_ref: text(1, 500, /^manual-supplement:[A-Za-z0-9._:/-]+$/),
        missing_fact_fields: list(factField, 0, 4), recorded_at: isoTime,
      });
      case 'order-version': return shape(value, {
        expectedVersion: integer(1), itemLines: list(orderLine, 1, 500), idempotencyKey: idempotency,
      });
      case 'order-export': return shape(value, {
        proposalVersion: integer(1), format: literal('csv', 'text', 'ecount_csv'), idempotencyKey: idempotency,
      }, { ecountColumns: list(ecountColumn, 1, 8) });
      case 'order-manual-attestation': return shape(value, {
        proposalVersion: integer(1), orderedAt: isoTime, reference: text(1, 500),
        editedLines: list(orderLine, 0, 500), idempotencyKey: idempotency,
      }, { expectedArrival: isoTime });
      case 'order-arrival': return shape(value, {
        proposalVersion: integer(1), arrivedAt: isoTime, eventType: literal('received', 'partial', 'discrepancy'),
        receivedLines: list(arrivalLine, 1, 500), evidenceRef: text(1, 500), idempotencyKey: idempotency,
      });
      case 'customer-draft': return shape(value, {
        ...expectedVersion, channel: text(1, 200), brandVoiceVersion: text(1, 200), bodyRef: text(1, 500),
        bodySha256: hash, factualClaimRefs: list(text(1, 500)), policyWarnings: list(text(1, 500)),
        modelOrRuleVersion: text(1, 200), createdAt: isoTime,
      });
      // 🔴 **점주가 손으로 문의를 등록하는 유일한 문**(PLAN_54 C7 Phase 5). 전화·방문으로
      //    받은 문의는 커넥터가 없어 아무 데도 들어오지 않았고, 그래서 목록이 늘 비어
      //    있었다. `POST /v1/customer-cases` 는 처음부터 있었는데 BFF 만 없었다.
      //
      // 🔒 **`rawQuarantineRef` 를 브라우저에서 받지 않는다.** 그것은 커넥터가 원문을
      //    격리 저장했을 때 쓰는 참조다. 브라우저가 임의 문자열을 실을 수 있게 되면
      //    "원문이 격리돼 있다" 는 주장이 근거 없이 만들어진다.
      case 'customer-intake': return shape(value, {
        storeId: uuid,
        caseType: literal('inquiry', 'review_issue'),
        sourceRef: text(1, 500),
        channelRef: text(1, 200),
        redactedBodyRef: text(1, 500, /^redacted:[A-Za-z0-9._:/-]{1,480}$/),
        occurredAt: isoTime,
        slaDueAt: isoTime,
      }, {
        severity: literal('info', 'normal', 'attention', 'urgent', 'critical'),
        sensitivity: literal('normal', 'sensitive', 'high'),
        customerSubjectRef: text(1, 500),
        orderOrReservationRefs: list(text(1, 500), 0, 50),
        externalMessageId: text(1, 500),
      });
      // 🔒 사실 확인 요청은 **내부 질문 묶음**이다 — 고객에게 나가지 않는다
      //    (`record_customer_fact_request` 가 outbound 내부 채널만 받는다).
      case 'customer-fact-request': return shape(value, {
        ...expectedVersion,
        requestedFrom: literal('staff', 'manager', 'system'),
        questionBundleRef: text(10, 500, /^redacted:[A-Za-z0-9._:/-]+$/),
        purposeRef: text(9, 500, /^purpose:[A-Za-z0-9._:/-]+$/),
        occurredAt: isoTime,
      });
      case 'customer-fact-response': return shape(value, {
        ...expectedVersion,
        factRequestRef: text(14, 500, /^fact-request:[A-Za-z0-9._:/-]+$/),
        redactedValueRef: text(10, 500, /^redacted:[A-Za-z0-9._:/-]+$/),
        redactedEvidenceRefs: list(
          text(10, 500, /^redacted:[A-Za-z0-9._:/-]+$/), 1, 50,
        ),
        idempotencyKey: text(8, 200, /^[A-Za-z0-9._:-]+$/),
        occurredAt: isoTime,
      });
      case 'customer-manual-attestation': return shape(value, {
        ...expectedVersion, channel: text(1, 200), publishedAt: isoTime,
        externalReference: text(1, 500), draftVersion: integer(1),
        action: literal('publish', 'response'),
      });
      case 'customer-reopen': return shape(value, {
        ...expectedVersion, channel: text(1, 200), redactedBodyRef: text(1, 500),
        sourceRef: text(1, 500), occurredAt: isoTime,
      }, { rawQuarantineRef: text(1, 500, /^quarantine:/), externalMessageId: text(1, 500) });
      case 'customer-resolve': return shape(value, {
        ...expectedVersion, code: literal('answered', 'corrected', 'replaced_manually', 'refunded_manually', 'no_response', 'invalid'),
        humanAttestationRef: text(1, 500), occurredAt: isoTime, factRefs: list(text(1, 500)),
      });
      // 🔒 **정제 요약 저장** (`PLAN_50` Phase 3). 본문 텍스트가 여기로 지나가는 유일한
      //    자리다. 길이만 거칠게 막고 PII 판정은 **서버 도메인**이 한다 — 브라우저 규칙을
      //    믿으면 그것을 우회한 요청이 그대로 통과한다.
      // 🔒 **확인 카드의 결정** (`PLAN_61` P6.13). 셋(확인·거절·철회)이 같은 모양이라
      //    kind 를 나누지 않는다 — 무엇을 하는지는 **경로**가 말한다. 나누면 같은 검증을
      //    세 벌 유지해야 하고, 한 벌만 낡으면 그 한 경로만 조용히 넓어진다.
      case 'standard-decision': return shape(value, {
        storeId: uuid,
        templateId: uuid,
        templateVersion: integer(1, 100000),
        itemId: text(1, 100),
      });
      // 🔒 **정본은 `PromotionDecisionBody`** (`api/eval_promotion.py`) — `decision` 은
      //    두 값뿐이고 `reason` 은 1..500 이다. 거절 사유가 특히 중요하다: *왜 아직
      //    아닌가* 가 다음 판단의 재료이고, 비워 두면 같은 제안이 그대로 다시 올라온다.
      case 'promotion-decision': return shape(value, {
        decision: literal('approve', 'reject'),
        reason: text(1, 500),
      });
      case 'redacted-summary': return shape(value, {
        storeId: uuid,
        purpose: literal('incident_summary', 'customer_case_body'),
        body: text(1, 2000),
        idempotencyKey: text(8, 200),
      });
      // 🔒 **직원 사고 접수** (`F4`). `redactedSummaryRef` 는 위 호출이 돌려준 참조여야
      //    한다 — 형태를 여기서도 건다. 백엔드도 같은 패턴을 걸지만, 잘못된 참조가 BFF 를
      //    지나가면 dangling 사고가 우리 손으로 만들어진다.
      case 'incident-intake': return shape(value, {
        storeId: uuid,
        // 🔒 정본은 `src/domain/entities/incident.py::IncidentType` 다. 처음에 그럴듯한
        //    6종(`safety`·`equipment`…)을 **지어냈고 전부 틀렸다** — 설계서가 아니라
        //    코드가 어휘의 정본이다(`SPEC_화면_배선` §5 절차 1과 같은 교훈).
        incidentType: literal(
          'payment_system_outage', 'critical_staff_absence', 'agent_connector_failure',
          'facility_issue_reported', 'safety_or_medical', 'privacy_or_security',
        ),
        sourceRef: opaque,
        redactedSummaryRef: text(1, 500, /^redacted:[A-Za-z0-9._:/-]{1,480}$/),
        startedAt: isoTime,
        nextCheckAt: isoTime,
      }, {
        currentDanger: literal(true, false),
        majorOperationalImpact: literal(true, false),
      });
      case 'incident-fact': return shape(value, {
        ...expectedVersion, factCode: text(1, 100, /^[A-Za-z0-9_.-]+$/), valueRef: opaque, sourceRef: opaque,
        observedAt: isoTime, status: literal('known', 'reported', 'unknown', 'disputed'), confidence: number(0, 1),
      });
      case 'incident-acknowledge': return shape(value, { ...expectedVersion, occurredAt: isoTime, nextCheckAt: isoTime });
      case 'incident-takeover': return shape(value, {
        ...expectedVersion, occurredAt: isoTime, nextCheckAt: isoTime, reasonRef: opaque,
      });
      case 'incident-step': return shape(value, {
        ...expectedVersion, occurredAt: isoTime, nextCheckAt: isoTime, evidenceRefs: list(opaque, 1, 50),
      });
      case 'incident-closure': return shape(value, {
        ...expectedVersion, resolutionCode: literal('restored', 'contained', 'false_alarm', 'human_handoff'), occurredAt: isoTime,
        evidenceRefs: list(opaque, 1, 50), residualRiskRef: opaque,
      });
      case 'incident-reopen': return shape(value, {
        ...expectedVersion, occurredAt: isoTime, nextCheckAt: isoTime, evidenceRef: opaque,
      });
      // 🔴 발송안 앞의 두 문은 **BFF 조차 없었다**(PLAN_54 C7 Phase 7). 발송안은
      //    캠페인 초안을 요구하고, 캠페인 초안은 고객 세그먼트를 요구한다 —
      //    사슬의 앞 두 칸이 비어 있어서 마지막 칸은 부를 수가 없었다.
      case 'customer-segment': return shape(value, {
        storeId: uuid, name: text(1, 300), minVisits: integer(0, 1000),
        frequencyCap: integer(1, 100),
      }, { purpose: text(1, 100) });
      case 'campaign-draft': return shape(value, {
        storeId: uuid, segmentId: uuid, name: text(1, 300), templateId: text(1, 300),
        message: text(1, 4000), frequencyCap: integer(1, 100),
        // 🔒 **심사 통과 주장은 브라우저에서 받지 않는다.** 친구톡 템플릿 심사는 사람이
        //    하는 외부 절차라, 화면이 `true` 를 실을 수 있으면 심사받지 않은 문구가
        //    승인된 것처럼 기록된다.
        templateApproved: literal(false),
        idempotencyKey: text(8, 200),
      });
      case 'campaign-plan': return shape(value, {
        campaign_id: uuid, expected_version: integer(0), template_version: text(1, 300),
        message_body: text(1, 4000), offer, scheduled_at: isoTime, expected_cost_krw: integer(0),
        status: literal('preview', 'adopted', 'held'), idempotency_key: text(8, 200),
      });
      // P71-F040b — 단위가 섞인 재고를 점주가 확인한다. 🔒 확인할 구성의 지문과 문장
      //    코드만 받는다. 누가 확인하는지는 본문이 아니라 세션이 정한다.
      case 'campaign-inventory-unit-acknowledgement': return shape(value, {
        unit_fingerprint: text(64, 64, /^[0-9a-f]{64}$/),
        statement: literal('mixed_unit_inventory_reference_only'),
      });
      case 'campaign-manual-result': return shape(value, {
        plan_version_id: uuid, performed_at: isoTime, observation_start: isoDate, observation_end: isoDate,
        sends: integer(0), deliveries: integer(0), opt_outs: integer(0), complaints: integer(0),
        observed_sales_krw: integer(0), measurement_design: literal('manual_observation', 'comparable_baseline', 'holdout'),
        evidence_refs: list(opaque, 1, 100), limitations: list(text(1, 500), 1, 50), idempotency_key: text(8, 200),
      }, { redemptions: integer(0) });
      // 🔒 **`expectedVersion` 공용 상수를 쓰지 않는다.** 그것은 `integer(1)` 인데
      //    재고 정책의 첫 등록은 `0` 이다(`current_version = 0 if none`). 공용을 쓰면
      //    **아무도 첫 정책을 만들 수 없고**, 증상은 "입력을 확인해 주세요" 한 줄이다.
      case 'inventory-policy': return shape(value, {
        storeId: uuid, expectedVersion: integer(0), unit: text(1, 30),
        targetCoverDays: integer(0, 365), safetyStockUnits: integer(0, 1_000_000),
        leadTimeDays: integer(0, 365), packSize: integer(1, 1_000_000),
        minOrderQty: integer(0, 1_000_000), supplierId: text(1, 200),
        idempotencyKey: text(8, 200),
      }, { freshnessMaxHours: integer(1, 8760) });
      case 'order-recommendation': return shape(value, {
        storeId: uuid, sku: text(1, 200), name: text(1, 300),
        onHandUnits: integer(0, 10_000_000),
        // 🔒 하루 0.5개씩 나가는 품목이 있다 — 정수로 좁히면 그 품목이 발주에서 빠진다.
        dailyUsageUnits: number(0, 1_000_000), unitCostKrw: integer(0, 1_000_000_000),
        leadTimeDays: integer(0, 365), targetCoverDays: integer(0, 365),
        asOf: isoDate, idempotencyKey: text(8, 200),
      });
      case 'inventory-snapshot': return shape(value, {
        storeId: uuid, observedAt: isoTime,
        // 🔒 `POS` 같은 값을 받지 않는다 — 백엔드 `Literal` 이 둘뿐이고, 손으로 넣은
        //    수치를 자동 수집으로 기록하면 그 뒤의 모든 판단이 근거를 잘못 안다.
        sourceMode: literal('USER_INPUT', 'CSV'), sourceWatermark: text(1, 500),
        lines: list(inventoryLine, 1, 500), idempotencyKey: text(8, 200),
      }, {
        snapshotBasis: literal('physical_count', 'explicit', 'unknown'),
        expectedLedgerRevision: integer(0), includedMovementIds: list(uuid, 0, 1000),
      });
      case 'inventory-movement': return shape(value, {
        storeId: uuid, sku: text(1, 200), unit: text(1, 30),
        quantity: candidate => {
          if (typeof candidate !== 'number' && typeof candidate !== 'string') return false;
          const raw = String(candidate);
          return stockQuantity(raw.startsWith('-') ? raw.slice(1) : raw) && Number(raw) !== 0;
        },
        kind: literal('receipt', 'sale', 'waste', 'adjustment'), occurredAt: isoTime,
        sourceRef: text(1, 500), idempotencyKey: text(1, 200),
      });
      case 'stock-reservation': return shape(value, {
        storeId: uuid, sku: text(1, 200), unit: text(1, 30),
        quantity: candidate => stockQuantity(candidate) && Number(candidate) > 0,
        expiresAt: isoTime, sourceRef: text(1, 500), idempotencyKey: text(1, 200),
      });
      case 'stock-reservation-event': return shape(value, {
        kind: literal('consume', 'release'),
        quantity: candidate => stockQuantityWithPrecision((value as JsonRecord).kind === 'release' ? 12 : 9)(candidate) && Number(candidate) > 0,
        unit: text(1, 30), occurredAt: isoTime, sourceRef: text(1, 500), idempotencyKey: text(1, 200),
      });
      case 'inventory-demand': return shape(value, {
        storeId: uuid, sku: text(1, 200), unit: text(1, 30),
        quantity: candidate => (typeof candidate === 'string' || typeof candidate === 'number') && demandAmount(String(candidate)) !== null,
        neededFrom: isoTime, neededUntil: isoTime, sourceRef: text(1, 200),
      }, {
        allowedSurplus: candidate => (typeof candidate === 'string' || typeof candidate === 'number') && demandAmount(String(candidate), 9, true) !== null,
        substitutions: list(item => shape(item, { sku: text(1, 200), unit: text(1, 30),
          equivalentUnits: candidate => (typeof candidate === 'string' || typeof candidate === 'number') && demandAmount(String(candidate)) !== null }), 0, 20),
      }) && Date.parse((value as JsonRecord).neededUntil as string) >= Date.parse((value as JsonRecord).neededFrom as string);
      case 'inventory-order-allocation': return shape(value, {
        proposalId: uuid, proposalVersion: integer(1, 2_147_483_647), sku: text(1, 200), availableAt: isoTime,
      });
      case 'inventory-received-stock': return shape(value, {
        sourceReceiptId: uuid, quantity: candidate => stockQuantity(candidate) && Number(candidate) > 0,
        unit: text(1, 30), idempotencyKey: text(1, 200),
      });
      case 'inventory-supplier-event': return shape(value, {
        kind: literal('accepted', 'cancelled', 'declined', 'not_placed'), occurredAt: isoTime,
        sourceRef: text(1, 500), idempotencyKey: text(1, 200),
      }, {
        quantity: candidate => (typeof candidate === 'string' || typeof candidate === 'number') && demandAmount(String(candidate), 21) !== null,
        unit: text(1, 30),
      }) && Object.hasOwn(value as JsonRecord, 'quantity') === Object.hasOwn(value as JsonRecord, 'unit');
      case 'inventory-delivery-promise': return shape(value, {
        expectedArrival: candidate => candidate === null || isoTime(candidate),
        occurredAt: isoTime, sourceRef: text(1, 500), idempotencyKey: text(1, 200),
      });
      case 'inventory-pending-reallocation': return shape(value, {
        targetDemandId: uuid,
        expectedPendingQuantity: candidate => typeof candidate === 'string' && demandAmount(candidate, 21) !== null,
        unit: text(1, 30), sourceRef: text(1, 500), idempotencyKey: text(1, 200),
      }, {
        transferQuantity: candidate => candidate === null || (typeof candidate === 'string' && demandAmount(candidate, 21) !== null),
      });
      case 'forecast-actuals': return shape(value, {
        sourceRef: text(1, 500), idempotencyKey: text(1, 200),
        actuals: list(item => shape(item, { day: isoDate, units: integer(0, 1_000_000_000) }), 1, 366),
      });
    }
  })();
  return valid ? value as JsonRecord : null;
}

export type ManagerCaseCommand =
  | 'acknowledge'
  | 'assign'
  | 'reopen'
  | 'manual-result'
  | 'revise-plan'
  | 'resume-monitoring'
  | 'stop'
  | 'takeover';

function validCaseMutationBase(value: JsonRecord): boolean {
  return Number.isInteger(value.expected_case_version)
    && Number(value.expected_case_version) >= 1
    && text(8, 200)(value.idempotency_key)
    && text(1, 500)(value.actor_intent)
    && isoTime(value.client_observed_at);
}

/** Strict per-command body validation. Browser claims never provide actor or scope. */
export function managerCaseCommandMutation(
  command: ManagerCaseCommand,
  value: unknown,
): JsonRecord | null {
  if (!record(value) || !validCaseMutationBase(value)) return null;
  const common: Readonly<Record<string, Check>> = {
    expected_case_version: integer(1),
    idempotency_key: text(8, 200),
    actor_intent: text(1, 500),
    client_observed_at: isoTime,
  };
  const valid = (() => {
    switch (command) {
      case 'acknowledge':
      case 'stop':
      case 'takeover':
        return shape(value, common);
      case 'assign':
        return shape(value, { ...common, assignee_ref: text(1, 200) });
      case 'reopen':
        return shape(value, {
          ...common,
          reopen_signal: literal('new_evidence', 'human_dispute', 'provider_follow_up'),
          evidence_ref: text(1, 500),
        });
      case 'manual-result':
        return shape(value, {
          ...common,
          result: literal('performed', 'not_performed', 'unknown'),
          human_attestation_ref: text(1, 500, /^attestation:[A-Za-z0-9._:/-]+$/),
          evidence_refs: (candidate) => Array.isArray(candidate)
            && candidate.length <= 50
            && candidate.every(text(1, 500))
            && new Set(candidate).size === candidate.length,
        });
      case 'revise-plan':
        return shape(value, {
          ...common,
          superseded_plan_ref: text(1, 500, PLAN_REF),
          replacement_plan_ref: text(1, 500, PLAN_REF),
          evidence_refs: (candidate) => Array.isArray(candidate)
            && candidate.length <= 50
            && candidate.every(text(1, 500))
            && new Set(candidate).size === candidate.length,
        });
      case 'resume-monitoring':
        return shape(value, {
          ...common,
          monitoring_ref: text(1, 500, MONITORING_REF),
          next_check_at: isoTime,
          evidence_refs: (candidate) => Array.isArray(candidate)
            && candidate.length <= 50
            && candidate.every(text(1, 500))
            && new Set(candidate).size === candidate.length,
        });
    }
  })();
  return valid ? value : null;
}

export function delegationPolicyActivationMutation(value: unknown): JsonRecord | null {
  return shape(value, {
    target_version: integer(1),
    expected_version: integer(1),
    idempotency_key: text(8, 200),
  }, { store_id: uuid }) ? value : null;
}

export function managerTimeoutMs(raw: string | undefined): number {
  const parsed = Number(raw ?? '5000');
  return Number.isInteger(parsed) && parsed >= 1000 && parsed <= 15_000 ? parsed : 5000;
}

/**
 * 상류를 부르는 메서드.
 *
 * 🔴 **`PATCH` 는 PLAN_54 C5 Phase 6 에서 열었다.** 그전까지 `'GET' | 'POST'` 뿐이라,
 *    백엔드의 비-POST 쓰기 7개(`put 5 · patch 1 · delete 1`)는 BFF 를 통과할 방법이
 *    아예 없었다. 업무 지시 상태 변경이 그중 하나다.
 *
 * 🔒 **필요한 것만 연다.** `PUT`·`DELETE` 는 소비자가 생길 때 같은 자리에서 연다 —
 *    미리 열어 두면 그것을 쓰는 라우트가 없는 채로 표면만 넓어진다.
 */
type ManagerMethod = 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';

async function proxyManager(
  input: ManagerProxyInput,
  method: ManagerMethod,
  body?: unknown,
): Promise<NextResponse> {
  const base = managerApiBase(input.apiUrl);
  if (!base || !input.accessToken) {
    return managerError(
      503,
      'manager_upstream_not_configured',
      '운영 API 연결이 준비되지 않았습니다.',
      true,
      '잠시 후 다시 시도해 주세요.',
    );
  }
  const target = new URL(`${base}${input.path}`);
  const storeId = managerStoreId(input.searchParams ?? new URLSearchParams());
  if (storeId === null) {
    return managerError(
      400,
      'invalid_store_scope',
      '매장 범위가 올바르지 않습니다.',
      false,
      '허용된 매장을 다시 선택해 주세요.',
    );
  }
  if (storeId) target.searchParams.set('storeId', storeId);
  for (const [key, value] of Object.entries(input.query ?? {})) {
    target.searchParams.set(key, value);
  }

  // 🔒 `method === 'POST'` 였다. 메서드가 늘 때 이 줄을 같이 안 고치면 **본문이 조용히
  //    사라진다** — 상류는 빈 본문을 422 로 돌려주고, 화면에는 원인이 안 보이는 일반
  //    오류만 뜬다. 그래서 "쓰기인가" 로 묻는다.
  const encodedBody = method === 'GET' ? undefined : JSON.stringify(body);
  if (encodedBody && Buffer.byteLength(encodedBody, 'utf8') > MAX_REQUEST_BYTES) {
    return managerError(
      400,
      'manager_request_too_large',
      '요청 범위가 너무 큽니다.',
      false,
      '입력 내용을 줄여 다시 시도해 주세요.',
    );
  }

  let upstream: Response;
  try {
    upstream = await (input.fetchImpl ?? fetch)(target, {
      method,
      headers: {
        authorization: `Bearer ${input.accessToken}`,
        ...(encodedBody ? { 'content-type': 'application/json' } : {}),
        ...(input.idempotencyKey ? { 'idempotency-key': input.idempotencyKey } : {}),
      },
      body: encodedBody,
      cache: 'no-store',
      signal: AbortSignal.any([
        input.requestSignal,
        AbortSignal.timeout(input.timeoutMs ?? 5000),
      ]),
    });
  } catch (error) {
    const timedOut = error instanceof DOMException && error.name === 'TimeoutError';
    return managerError(
      timedOut ? 504 : 502,
      timedOut ? 'manager_upstream_timeout' : 'manager_upstream_unavailable',
      timedOut ? '응답 시간이 초과되었습니다.' : '운영 API에 연결할 수 없습니다.',
      true,
      '안전하게 다시 조회해 주세요.',
    );
  }

  const trace = upstream.headers.get('x-trace-ref');
  const traceRef = trace && TRACE_REF.test(trace) ? trace : null;
  if (!upstream.ok) {
    const status = SAFE_UPSTREAM_STATUS.has(upstream.status) ? upstream.status : 502;
    const payload =
      status === 503 || input.upstreamDetails ? await readUpstreamError(upstream) : undefined;
    const gate = status === 503 ? upstreamGateFlagOf(payload) : undefined;
    if (gate !== undefined) return featureGateError(gate, traceRef);
    return managerError(
      status,
      `manager_upstream_${status}`,
      '요청을 처리하지 못했습니다.',
      [429, 503].includes(status),
      UPSTREAM_SAFE_ACTION[status] ?? '잠시 후 다시 조회해 주세요.',
      traceRef,
      allowlistedDetail(payload, input.upstreamDetails),
    );
  }
  const contentType = upstream.headers.get('content-type') ?? '';
  const contentLength = Number(upstream.headers.get('content-length') ?? '0');
  if (!contentType.includes('application/json') || contentLength > MAX_RESPONSE_BYTES) {
    return managerError(
      502,
      'manager_upstream_invalid_response',
      '운영 API 응답 형식이 올바르지 않습니다.',
      true,
      '잠시 후 다시 조회해 주세요.',
      traceRef,
    );
  }
  const text = await upstream.text();
  if (Buffer.byteLength(text, 'utf8') > MAX_RESPONSE_BYTES) {
    return managerError(
      502,
      'manager_upstream_response_too_large',
      '운영 API 응답이 허용 범위를 넘었습니다.',
      true,
      '조회 범위를 줄여 다시 시도해 주세요.',
      traceRef,
    );
  }
  try {
    return NextResponse.json(JSON.parse(text), {
      status: upstream.status,
      headers: { 'cache-control': 'no-store' },
    });
  } catch {
    return managerError(
      502,
      'manager_upstream_invalid_json',
      '운영 API 응답을 읽을 수 없습니다.',
      true,
      '잠시 후 다시 조회해 주세요.',
      traceRef,
    );
  }
}

export async function proxyManagerGet(input: ManagerProxyInput): Promise<NextResponse> {
  return proxyManager(input, 'GET');
}

export async function proxyManagerJson(
  input: ManagerJsonProxyInput,
): Promise<NextResponse> {
  return proxyManager(input, 'POST', input.body);
}

/**
 * PLAN_54 C6 Phase 3 — 직원 근무 가능 입력. C8 Phase 3 에서 재고 정책이 두 번째
 * 소비자가 됐다(그전까지 백엔드의 유일한 `PUT` 이었다).
 *
 * 🔒 `PUT` 인 이유는 그 제출이 **전체 교체**이기 때문이다(`expected_version` CAS +
 *    새 버전 행). 부분 갱신처럼 보이는 `PATCH` 로 감싸면 화면이 "한 칸만 고치면 되겠지"
 *    로 읽고, 빠진 칸이 조용히 지워진다.
 */
export async function proxyManagerPut(
  input: ManagerJsonProxyInput,
): Promise<NextResponse> {
  return proxyManager(input, 'PUT', input.body);
}

/** PLAN_54 C5 Phase 6 — 업무 지시 상태 변경. 백엔드의 유일한 `PATCH` 다. */
export async function proxyManagerPatch(
  input: ManagerJsonProxyInput,
): Promise<NextResponse> {
  return proxyManager(input, 'PATCH', input.body);
}

export async function proxyManagerDelete(input: ManagerProxyInput): Promise<NextResponse> {
  return proxyManager(input, 'DELETE');
}
