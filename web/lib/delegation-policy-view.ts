/**
 * 자동 처리 권한 — **기능 10종 매트릭스와 상세** (PLAN_56 Phase 4).
 *
 * ## 🔴 화면이 백엔드보다 얇았다
 *
 * `EffectiveDelegationPolicy` 타입이 **10필드**였다. 백엔드는 17을 보낸다. 빠진 일곱 중
 * 넷(`thresholds`·`a1_bundle_limits`·`digest_schedule`·`retention_days`)은 점주가
 * *"어디까지 맘대로 하나"* 를 판단하는 데 가장 필요한 값이다. 타입을 좁혀 둔 것이
 * 파싱처럼 보였지만 실제로는 **버리는 것**이었다(`[[parser-discards-what-backend-sends]]`).
 *
 * ## 🔒 빈칸을 통과로 읽지 않는다
 *
 * 이 모듈의 단 하나의 안전 규칙이다. `effective` 에 없는 기능은 *"제한 없음"* 이 아니라
 * **"미설정"** 이다. 반대로 읽으면 화면이 정확히 정반대를 말한다.
 */

import { displayDate, displayDateTime } from './display-date';
import {
  delegationScopeLabel,
  digestScheduleLabel,
  escalationRoleLabel,
  policyActionLabel,
  policyLimitLabel,
  policyLimitValue,
} from '@/lib/feature-vocab';
import { featureLabel } from '@/lib/entitlements';
import { policyRefLabel } from '@/lib/policy-identity';
import type {
  DelegationPolicyList,
  DelegationPolicyVersion,
  EffectiveDelegationPolicy,
} from '@/lib/manager-types';

/**
 * 🔒 목록은 **여기서 소유**한다. 화면이 자기 배열을 또 적으면 기능이 늘 때 한쪽만 는다.
 *    `DelegationPolicySurface` 의 `<select>` 도 이 상수를 쓴다.
 */
export const POLICY_FEATURES = [
  'F01', 'F02', 'F03', 'F04', 'F05', 'F06', 'F07', 'F08', 'F09', 'F10',
] as const;

export type PolicyFeatureId = (typeof POLICY_FEATURES)[number];

/** `unset` 은 `approval` 과 **다르다** — 하나는 정해진 것이 없고 하나는 정해서 막은 것이다. */
export type PolicyAutonomy = 'auto' | 'approval' | 'unset';

export type PolicyLimit = { key: string; label: string; value: string };

export type PolicyMatrixRow = {
  featureId: PolicyFeatureId;
  label: string;
  autonomy: PolicyAutonomy;
  autonomyLabel: string;
  allowed: readonly string[];
  forbidden: readonly string[];
  limits: readonly PolicyLimit[];
  digest: readonly string[];
  escalation: readonly string[];
  retentionDays: number | null;
  /** 이 기능 **전용** 정책이 따로 있나 (없으면 테넌트 기본값을 물려받은 것이다). */
  own: boolean;
  version: number;
};

export type PolicyHistoryEntry = {
  version: number;
  goal: string;
  at: string;
  scope: string;
  approval: string;
  supersedes: string;
  expires: string;
  hash: string;
};

/**
 * 기능 10종을 **항상 열 줄**로.
 *
 * 🔒 응답이 한 기능만 담고 있어도 열 줄이다. 목록을 응답 길이에 맞추면 *"안 온 기능"* 이
 *    화면에서 **사라지고**, 사라진 것은 아무 말도 하지 않는다.
 */
export function policyMatrix(list: DelegationPolicyList): PolicyMatrixRow[] {
  return POLICY_FEATURES.map((featureId) => {
    const policy = list.effective.find((item) => item.feature_id === featureId);
    const own = list.versions.some(
      (item) => item.scope_kind === 'FEATURE' && item.feature_id === featureId,
    );
    return policy ? row(featureId, policy, own) : missing(featureId);
  });
}

/** 매트릭스의 한 줄 — 상세 화면도 **같은 줄**을 쓴다(두 벌이 되면 언젠가 어긋난다). */
export function policyRow(
  list: DelegationPolicyList,
  featureId: PolicyFeatureId,
): PolicyMatrixRow | null {
  return policyMatrix(list).find((item) => item.featureId === featureId) ?? null;
}

/**
 * 변경 이력 — **누가·언제·무엇이 달라졌나**.
 *
 * 🔴 `created_by`·`approved_by` 는 actor UUID 다. 그대로 그리면 마진 화면에서 막 고친
 *    결함(`원가 근거 — menu_cost:c93d3fef-…`)을 여기서 되풀이한다.
 * 🥇 대신 **만든 사람과 승인한 사람이 같은가**를 말한다. 그것이 이 화면에서 실제로 뜻이
 *    있는 통제다 — 자기가 만들어 자기가 승인한 정책인지 아닌지.
 */
export function policyHistory(
  list: DelegationPolicyList,
  featureId: PolicyFeatureId,
): PolicyHistoryEntry[] {
  return list.versions
    .filter((item) => item.scope_kind === 'FEATURE' && item.feature_id === featureId)
    .slice()
    // 🔒 최신이 위다. 이력은 *"마지막에 무엇이 바뀌었나"* 를 먼저 묻는 자리다.
    .sort((left, right) => right.version - left.version)
    .map(historyEntry);
}

function historyEntry(item: DelegationPolicyVersion): PolicyHistoryEntry {
  return {
    version: item.version,
    goal: item.goal,
    at: displayDateTime(item.effective_from) ?? item.effective_from,
    scope: delegationScopeLabel(item.scope_kind),
    approval:
      item.approved_by === item.created_by ? '만든 사람이 직접 승인' : '다른 사람이 승인',
    supersedes:
      item.supersedes_version === null ? '첫 정책' : `v${item.supersedes_version} 을 대체`,
    expires: item.expires_at
      ? `${displayDate(item.expires_at) ?? item.expires_at} 까지`
      : '만료 없음',
    hash: item.canonical_hash,
  };
}

/** 화면에 보이는 짧은 형태와 원문. 🔒 원문을 버리지 않는다 — 감사에서 지목할 것이 사라진다. */
export type PolicyChainLink = { text: string; full: string };

const _POLICY_REF = /^delegation-policy:([0-9a-f-]{16,}):v(\d+)$/i;

/**
 * 근거 정책 사슬 — **어느 범위에서 왔는지**까지 말한다.
 *
 * 🔴 종전에는 `위임 정책 v2 → 위임 정책 v1` 이었다(실측 2026-08-25 캡처). 두 링크가
 *    **같은 이름**이라 무엇이 전체 기본값이고 무엇이 이 기능 전용인지 알 수 없었다 —
 *    이 화면의 요점이 바로 그 상속 관계인데.
 *
 * 🔒 범위는 `versions` 에서 `policy_id` 로 되찾는다. 못 찾으면 **지어내지 않고**
 *    기존 짧은 형태로 떨어진다 — 틀린 범위를 말하는 것이 모르는 것보다 나쁘다.
 */
export function policyChain(
  list: DelegationPolicyList,
  featureId: PolicyFeatureId,
): PolicyChainLink[] {
  const policy = list.effective.find((item) => item.feature_id === featureId);
  return (policy?.policy_refs ?? []).map((ref) => {
    const match = _POLICY_REF.exec(ref.trim());
    const source = match
      ? list.versions.find((item) => item.policy_id === match[1])
      : undefined;
    if (!match || !source) return { text: policyRefLabel(ref).text, full: ref };
    return { text: `${delegationScopeLabel(source.scope_kind)} v${match[2]}`, full: ref };
  });
}

function row(
  featureId: PolicyFeatureId,
  policy: EffectiveDelegationPolicy,
  own: boolean,
): PolicyMatrixRow {
  const allowed = policy.allowed_a0_actions ?? [];
  return {
    featureId,
    label: featureLabel(featureId),
    autonomy: allowed.length > 0 ? 'auto' : 'approval',
    autonomyLabel:
      allowed.length > 0 ? `${allowed.length}가지 자동 실행` : '모두 승인 필요',
    // 🔒 표시용이다 — 되돌려 보내지 않는다. 내부 식별자만 번역되고 점주가 쓴 문장은
    //    그대로 남는다(`policyActionLabel`).
    allowed: allowed.map(policyActionLabel),
    forbidden: (policy.forbidden_actions ?? []).map(policyActionLabel),
    limits: limits(policy),
    digest: (policy.digest_schedule ?? []).map(digestScheduleLabel),
    escalation: (policy.escalation_chain ?? []).map(escalationRoleLabel),
    retentionDays: policy.retention_days,
    own,
    version: policy.delegation_policy_version,
  };
}

/**
 * 🔒 **미설정은 허용이 아니다.** 이 함수가 그 사실을 한 곳에서 만든다 — 화면마다
 *    "없으면 이렇게" 를 다시 쓰면 그중 하나는 반드시 관대한 쪽으로 틀린다.
 */
function missing(featureId: PolicyFeatureId): PolicyMatrixRow {
  return {
    featureId,
    label: featureLabel(featureId),
    autonomy: 'unset',
    autonomyLabel: '아직 정해지지 않음',
    allowed: [],
    forbidden: [],
    limits: [],
    digest: [],
    escalation: [],
    retentionDays: null,
    own: false,
    version: 0,
  };
}

/**
 * 한도와 묶음 상한을 **한 목록**으로.
 *
 * ⚠️ 두 맵을 나란히 두 목록으로 그리면 둘 다 비었을 때 빈 상자가 둘이 된다. 점주에게
 *    이 둘은 같은 질문의 답이다 — *"얼마까지 스스로 하나"*.
 * 🔒 키 정렬은 **고정**이다. `Object.entries` 순서에 맡기면 저장할 때마다 줄 순서가
 *    바뀌어 이력 비교가 눈으로 안 된다.
 */
function limits(policy: EffectiveDelegationPolicy): PolicyLimit[] {
  return [...Object.entries(policy.thresholds ?? {}), ...Object.entries(policy.a1_bundle_limits ?? {})]
    .sort(([left], [right]) => left.localeCompare(right))
    .map(([key, value]) => ({
      key,
      label: policyLimitLabel(key),
      value: policyLimitValue(key, value),
    }));
}
