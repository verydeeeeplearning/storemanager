import type { components } from './api/generated';
import { managerReturnContext } from './manager-return-context';

// enum 필드는 생성 계약(components)을 직접 참조한다 — 백엔드 enum 변경 시 tsc가 즉시
// 표류를 드러낸다(contract-parity.test.ts의 양방향 할당 호환 단언과 한 쌍).
export type ManagerFreshness = components['schemas']['FreshnessDTO'];
export type ManagerCaseNotification = components['schemas']['CaseNotificationDTO'];

export type ManagerBriefingItem = {
  id: string;
  case_id: string;
  case_version: number;
  feature_id: 'F01' | 'F02' | 'F03' | 'F04' | 'F05' | 'F06' | 'F07' | 'F08' | 'F09' | 'F10';
  primary_capability_id: string;
  confidence: number;
  confidence_basis: string;
  store: { id: string; name: string } | null;
  severity: 'normal' | 'info' | 'attention' | 'urgent' | 'critical';
  user_attention: 'none' | 'digest' | 'decision' | 'immediate';
  state: string;
  title: string;
  one_line_impact: string;
  agent_work_summary: string;
  next_user_action?: components['schemas']['NextUserActionDTO'] | null;
  freshness: ManagerFreshness;
  delivery_evidence_level: components['schemas']['DeliveryEvidenceLevel'];
  data_source_mode: components['schemas']['DataSourceMode'];
  effect_capability: components['schemas']['EffectCapability'];
  execution_status: components['schemas']['ExecutionStatus'];
  status_basis: components['schemas']['StatusBasis'];
  retry_state: components['schemas']['RetryState'];
  evidence_count: number;
  approval_id?: string | null;
  /*
    🔴 **다섯 개가 더 빠져 있었다** (PLAN_56 Phase 6). 타입을 좁히는 것은 파싱이 아니라
       **버리는 것**이다 — 백엔드가 보내도 화면은 그 값이 있는 줄조차 모른다.
       `cancel_outcome` 이 없으면 *"취소 요청했는데 이미 나갔다"* 를 말할 수 없고,
       `next_check_at` 이 없으면 *"언제 다시 보나"* 에 답할 수 없다.
  */
  cancel_outcome?: components['schemas']['CancelOutcome'] | null;
  contributing_capability_refs?: string[];
  execution_next_check_at?: string | null;
  next_check_state?: components['schemas']['NextCheckState'];
  next_check_at?: string | null;
  last_receipt_at?: string | null;
  /*
    🔴 **계약에 있는데 타입에 없었다** (PLAN_56 Phase 6). 백엔드는 `due_at` 을 계속
       보내는데 이 타입이 그것을 빼고 있어서, *"오늘 안에 정해야 하는 일"* 을 화면이
       구조적으로 말할 수 없었다 — `/today` 의 주석이 *"기한 열은 만들지 않는다,
       필드가 없다"* 라고 적어 둔 것이 이 누락 때문이다.
  */
  due_at?: string | null;
  /** P71-F014: 카드에 오른 에이전트 알림의 전달 단계. 알림이 없으면 `null`. */
  agent_note_delivery_stage?: components['schemas']['DeliveryStage'] | null;
  notification?: ManagerCaseNotification | null;
  updated_at: string;
};

/**
 * 매니저 없이 보낸 마감 알림의 읽기 전용 카드 (PLAN_70 6.9).
 *
 * 🔒 Case 가 없다. `case_id`·`case_version`·실행 버튼이 타입에 없으므로 Case 상세나 쓰기
 *    경로로 보낼 수 없다. 갈 수 있는 곳은 `read_target` 의 공고 상세 하나다.
 */
export type ManagerDeadlineNotice = components['schemas']['DeadlineNoticeItemDTO'];

export type ManagerBriefing = {
  as_of: string;
  tenant_id: string;
  store_scope: string[];
  source_freshness: 'fresh' | 'stale' | 'updating' | 'unavailable';
  decision_items: ManagerBriefingItem[];
  in_progress_items: ManagerBriefingItem[];
  deadline_notices: ManagerDeadlineNotice[];
  // 🔒 여기는 오래 `Record<string, unknown>` 이었다 — 그래서 `contract-parity.test.ts` 의
  // 양방향 할당 호환 다리가 **자루 안을 못 봤고**, 웹이 읽는 `auto_closed_count` 를 백엔드가
  // 한 번도 만들지 않는데도 tsc 가 조용했다(PLAN_53 F1). 생성 계약을 직접 참조하면 그 다리가
  // 필드 단위로 일한다 — 백엔드에 없는 필드를 읽으면 **컴파일이 막는다.**
  normal_summary: components['schemas']['NormalSummaryDTO'];
  connection_warnings: string[];
  next_refresh_at: string;
};

export type ManagerCaseSummary = {
  case_id: string;
  store_id: string | null;
  feature_id: `F${string}`;
  primary_capability_id: string;
  kind: 'task' | 'decision' | 'approval' | 'exception';
  title: string;
  lifecycle: string;
  severity: string;
  user_attention: string;
  confidence: number;
  execution_status: string;
  status_basis: string;
  retry_state: string;
  cancel_outcome: string;
  available_actions: string[];
  evidence_count: number;
  version: number;
  updated_at: string;
  freshness?: ManagerFreshness;
};

export type ManagerCaseDetail = {
  case: ManagerCaseSummary;
  summary: string;
  goal: string;
  reviewed_goal?: components['schemas']['CaseDetailDTO']['reviewed_goal'];
  conversation_context?: components['schemas']['CaseDetailDTO']['conversation_context'];
  task_interaction_available?: components['schemas']['CaseDetailDTO']['task_interaction_available'];
  operational_result?: components['schemas']['CaseDetailDTO']['operational_result'];
  notification?: ManagerCaseNotification | null;
  state: string;
  state_reason: string;
  plan_steps: Record<string, unknown>[];
  canonical_facts: Record<string, unknown>[];
  evidence: Record<string, unknown>[];
  policy_snapshot_summary: Record<string, unknown>;
  approvals: Record<string, unknown>[];
  execution_receipts: Record<string, unknown>[];
  execution_status: string;
  retry_state: string;
  status_basis: string;
  timeline_cursor: string | null;
  available_actions: string[];
  privacy_notice: string | null;
  completion_status: string;
  forbidden_claims: string[];
  limitations: string[];
  /** PLAN68 K05: 다음 확인 시각과 재개 약속 원장의 관계, 그리고 그 약속의 ID. */
  execution_next_check_at?: string | null;
  next_check_state?: components['schemas']['NextCheckState'];
  next_check_commitment_id?: string | null;
  next_check_display?: components['schemas']['NextCheckDisplay'];
  stop_progress?: components['schemas']['CaseStopProgressDTO'];
  due_at?: string | null;
  waiting_for?: components['schemas']['CaseWaitingForDTO'] | null;
  reassessment_pending?: boolean;
};

export type ManagerCaseEvent = {
  event_id: string;
  event_type: string;
  actor_type: string;
  actor_ref: string;
  source_type: string;
  source_ref: string;
  occurred_at: string;
  payload_ref: string;
  payload_hash: string;
  evidence_refs: string[];
  redaction_profile: string;
};

export type ManagerCaseEvents = {
  items: ManagerCaseEvent[];
  next_cursor: string | null;
};

export type ManagerCaseBundle = {
  detail: ManagerCaseDetail;
  events: ManagerCaseEvents;
};

function record(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function item(value: unknown): value is ManagerBriefingItem {
  if (!record(value)) return false;
  // 계약 DataSourceMode에는 'FIXTURE'가 있지만 production 표면 가드는 **의도적으로 거부**한다
  // — fixture-shaped 데이터가 실 briefing에 섞이면 정직한 비가용으로 떨어뜨린다
  // (manager-types.test.ts "rejects fixture-shaped production data"가 이 정책을 고정).
  const sourceModes = ['LIVE', 'USER_INPUT', 'CSV', 'MANUAL_ATTESTATION', 'MIXED'];
  // 최소 spot-check 가드 — 전체 계약 형태는 타입 차원(components 참조 +
  // contract-parity.test.ts)이 강제하고, 런타임은 렌더 필수 필드만 확인한다.
  return typeof value.id === 'string'
    && typeof value.case_id === 'string'
    && /^F(?:0[1-9]|10)$/.test(String(value.feature_id))
    && typeof value.primary_capability_id === 'string'
    && typeof value.title === 'string'
    && typeof value.execution_status === 'string'
    && sourceModes.includes(String(value.data_source_mode))
    && (value.notification == null || isCaseNotification(value.notification));
}

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

function deadlineNotice(value: unknown): value is ManagerDeadlineNotice {
  if (!record(value) || !record(value.read_target) || !record(value.store)) return false;
  return typeof value.id === 'string'
    && value.case_id == null
    && value.case_version == null
    && value.next_user_action == null
    && typeof value.title === 'string'
    && typeof value.one_line_impact === 'string'
    && typeof value.deadline === 'string'
    && typeof value.days_left === 'number'
    && typeof value.store.name === 'string'
    && value.read_target.kind === 'grant_opportunity'
    && UUID.test(String(value.read_target.opportunity_id))
    && UUID.test(String(value.read_target.store_id));
}

export function isManagerBriefing(value: unknown): value is ManagerBriefing {
  if (!record(value)) return false;
  const freshness = value.source_freshness;
  return typeof value.as_of === 'string'
    && typeof value.tenant_id === 'string'
    && Array.isArray(value.store_scope)
    && value.store_scope.every((entry) => typeof entry === 'string')
    && ['fresh', 'stale', 'updating', 'unavailable'].includes(String(freshness))
    && Array.isArray(value.decision_items)
    && value.decision_items.every(item)
    && Array.isArray(value.in_progress_items)
    && value.in_progress_items.every(item)
    && Array.isArray(value.deadline_notices)
    && value.deadline_notices.every(deadlineNotice)
    && record(value.normal_summary)
    && Array.isArray(value.connection_warnings)
    && value.connection_warnings.every((entry) => typeof entry === 'string')
    && typeof value.next_refresh_at === 'string';
}

function stringList(value: unknown): value is string[] {
  return Array.isArray(value) && value.every((entry) => typeof entry === 'string');
}

function recordList(value: unknown): value is Record<string, unknown>[] {
  return Array.isArray(value) && value.every(record);
}

export function isManagerCaseSummary(value: unknown): value is ManagerCaseSummary {
  return record(value)
    && typeof value.case_id === 'string'
    && (value.store_id === null || typeof value.store_id === 'string')
    && /^F(?:0[1-9]|10)$/.test(String(value.feature_id))
    && typeof value.primary_capability_id === 'string'
    && ['task', 'decision', 'approval', 'exception'].includes(String(value.kind))
    && typeof value.title === 'string'
    && typeof value.lifecycle === 'string'
    && typeof value.execution_status === 'string'
    && typeof value.status_basis === 'string'
    && stringList(value.available_actions)
    && Number.isInteger(value.version)
    && Number(value.version) >= 1
    && typeof value.updated_at === 'string';
}

function isCaseNotification(value: unknown): value is ManagerCaseNotification {
  if (!record(value) || Object.keys(value).sort().join(',') !== 'delivery_stage,reason,retry_at,status') return false;
  if (value.status === 'suppressed') {
    return value.delivery_stage === null
      && ['cooldown', 'repeat_limit', 'pending_outcome', 'legacy_outcome', 'publication_failed', 'opt_out'].includes(String(value.reason))
      && (value.retry_at === null || (typeof value.retry_at === 'string'
        && /(?:Z|[+-]\d{2}:\d{2})$/.test(value.retry_at) && Number.isFinite(Date.parse(value.retry_at))));
  }
  return ['prepared', 'app_published', 'provider_accepted', 'reached', 'read', 'unknown'].includes(String(value.status))
    && value.delivery_stage === value.status && value.reason === null && value.retry_at === null;
}

function isOperationalResult(value: unknown): boolean {
  return record(value)
    && Object.keys(value).sort().join(',') === 'body,created_at,result_ref'
    && typeof value.result_ref === 'string'
    && /^manager-operational-output:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(value.result_ref)
    && typeof value.body === 'string' && value.body.trim().length > 0
    && new TextEncoder().encode(value.body).length <= 8000
    && typeof value.created_at === 'string' && /(?:Z|[+-]\d{2}:\d{2})$/.test(value.created_at)
    && Number.isFinite(Date.parse(value.created_at));
}

export function isManagerCaseDetail(value: unknown): value is ManagerCaseDetail {
  return record(value)
    && isManagerCaseSummary(value.case)
    && typeof value.summary === 'string'
    && typeof value.goal === 'string'
    && (value.conversation_context == null || managerReturnContext(value.conversation_context) !== null)
    && (value.task_interaction_available === undefined || typeof value.task_interaction_available === 'boolean')
    && (value.operational_result === undefined || value.operational_result === null || isOperationalResult(value.operational_result))
    && (value.notification == null || isCaseNotification(value.notification))
    && typeof value.state === 'string'
    && typeof value.state_reason === 'string'
    && recordList(value.plan_steps)
    && recordList(value.canonical_facts)
    && recordList(value.evidence)
    && record(value.policy_snapshot_summary)
    && recordList(value.approvals)
    && recordList(value.execution_receipts)
    && typeof value.execution_status === 'string'
    && typeof value.retry_state === 'string'
    && typeof value.status_basis === 'string'
    && (value.timeline_cursor === null || typeof value.timeline_cursor === 'string')
    && stringList(value.available_actions)
    && (value.privacy_notice === null || typeof value.privacy_notice === 'string')
    && typeof value.completion_status === 'string'
    && stringList(value.forbidden_claims)
    && stringList(value.limitations);
}

export function isManagerCaseEvents(value: unknown): value is ManagerCaseEvents {
  return record(value)
    && Array.isArray(value.items)
    && value.items.every((entry) => record(entry)
      && typeof entry.event_id === 'string'
      && typeof entry.event_type === 'string'
      && typeof entry.actor_type === 'string'
      && typeof entry.actor_ref === 'string'
      && typeof entry.source_type === 'string'
      && typeof entry.source_ref === 'string'
      && typeof entry.occurred_at === 'string'
      && typeof entry.payload_ref === 'string'
      && /^[0-9a-f]{64}$/.test(String(entry.payload_hash))
      && stringList(entry.evidence_refs)
      && typeof entry.redaction_profile === 'string')
    && (value.next_cursor === null || typeof value.next_cursor === 'string');
}

/**
 * 🔴 **화면이 못 읽던 필드가 있었다** (PLAN_56 Phase 4). 이력에서 *"누가 만들고 누가
 *    승인했나"* 를 그리려 해도 타입에 `created_by`·`approved_by`·`supersedes_version` 이
 *    없어 **손이 닿지 않았다** — 백엔드는 계속 보내고 있었다.
 * 🔒 타입을 좁히는 것은 파싱이 아니라 **버리는 것**이다(`[[parser-discards-what-backend-sends]]`).
 */
export type DelegationPolicyVersion = {
  policy_id: string;
  created_by: string;
  approved_by: string;
  supersedes_version: number | null;
  scope_kind: 'TENANT' | 'STORE' | 'FEATURE' | 'STORE_FEATURE';
  store_id: string | null;
  feature_id: `F${string}` | null;
  version: number;
  goal: string;
  thresholds: Record<string, number>;
  digest_schedule: string[];
  escalation_chain: string[];
  allowed_a0_actions: string[];
  a1_bundle_limits: Record<string, number>;
  forbidden_actions: string[];
  retention_days: number | null;
  canonical_hash: string;
  effective_from: string;
  expires_at: string | null;
};

/**
 * 🔴 **일곱 필드가 통째로 빠져 있었다** — `thresholds`·`a1_bundle_limits`·
 *    `digest_schedule`·`escalation_chain`·`retention_days`·`delegation_policy_ref`·
 *    `delegation_policy_hash`. 백엔드는 17필드를 보내는데 이 타입이 10필드였다.
 *
 * ⚠️ **`contract-coverage` 는 이것을 못 봤다.** 그 센서는 화면 소스에 `.thresholds` 같은
 *    접근 모양이 있는지만 보는데, 화면은 그것을 *저장 payload 를 되돌려 보낼 때* 읽고
 *    있었다(`latest?.thresholds ?? {}`). **읽되 그리지 않는** 상태가 그 센서의 사각지대다 —
 *    그 사각지대를 `e2e/demo/tests/04-policies.spec.ts` 가 실 데이터로 덮는다.
 */
export type EffectiveDelegationPolicy = {
  store_id: string | null;
  feature_id: `F${string}`;
  goal: string;
  thresholds: Record<string, number>;
  digest_schedule: string[];
  escalation_chain: string[];
  allowed_a0_actions: string[];
  a1_bundle_limits: Record<string, number>;
  forbidden_actions: string[];
  retention_days: number | null;
  policy_refs: string[];
  delegation_policy_ref: string;
  delegation_policy_version: number;
  delegation_policy_hash: string;
  compiled_authorization_digest: string;
  revocation_epoch: number;
  compiled_diff: Record<string, unknown>;
};

export type DelegationPolicyList = {
  as_of: string;
  store_id: string | null;
  feature_ids: `F${string}`[];
  versions: DelegationPolicyVersion[];
  effective: EffectiveDelegationPolicy[];
};

export function isDelegationPolicyList(value: unknown): value is DelegationPolicyList {
  if (!record(value) || !Array.isArray(value.versions) || !Array.isArray(value.effective)) {
    return false;
  }
  const feature = (candidate: unknown) => /^F(?:0[1-9]|10)$/.test(String(candidate));
  return typeof value.as_of === 'string'
    && (value.store_id === null || typeof value.store_id === 'string')
    && Array.isArray(value.feature_ids)
    && value.feature_ids.every(feature)
    && value.versions.every((candidate) => record(candidate)
      && typeof candidate.policy_id === 'string'
      && ['TENANT', 'STORE', 'FEATURE', 'STORE_FEATURE'].includes(String(candidate.scope_kind))
      && Number.isInteger(candidate.version)
      && typeof candidate.goal === 'string'
      && /^[0-9a-f]{64}$/.test(String(candidate.canonical_hash)))
    && value.effective.every((candidate) => record(candidate)
      && feature(candidate.feature_id)
      && Number.isInteger(candidate.delegation_policy_version)
      && /^sha256:[0-9a-f]{64}$/.test(String(candidate.compiled_authorization_digest))
      && Number.isInteger(candidate.revocation_epoch)
      && record(candidate.compiled_diff));
}
