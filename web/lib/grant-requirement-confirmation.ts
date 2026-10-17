/**
 * 공고 **요건 확인** - 점주가 원문을 읽고 결과를 기록한다 (PLAN_71 P71-F030 후보 3).
 *
 * ## 무엇이 있었나
 *
 * 후보 1 이후 공고에서 자격 요건을 읽지 못한 공고는 '확인 필요'이고 서류 준비가 막힌다. 지금
 * 수집되는 공고는 전부 그렇다. 공고 본문에서 요건을 자동으로 읽는 단계가 생기기 전에, 점주가
 * 원문을 직접 읽고 '충족 / 충족하지 못함 / 해당 없음' 을 기록하는 문을 둔다.
 *
 * ## 🔒 이 화면이 하지 않는 일
 *
 * **판정을 대신하지 않는다.** 결과는 점주가 고르고, 화면은 그 선택을 공고 개정 번호와 함께 기록하게
 * 할 뿐이다. 공고가 개정되면 이전 확인은 쓰이지 않으므로 화면이 다시 확인을 요청한다.
 * 확인했다는 사실을 '자격이 확정됐다' 로 말하지 않는다 - 접수 결과는 기관이 정한다.
 */

import { grantRequirementOutcomeLabel, storeFactLabel } from '@/lib/feature-vocab';
import { displayDateTime } from '@/lib/display-date';
import type { WriteEnvelope } from '@/lib/write-action';

/**
 * 🔴 이 쓰기의 응답은 `GrantOpportunityFeatureEnvelopeDTO` 라서 결과가 `data` 에 있다.
 *    `{item}` 으로 읽으면 201 을 실패로 읽는다(준비실과 같은 계열의 함정).
 *    근거는 `test/harness/test_write_envelope_parity.py` 가 고정한다.
 */
export const REQUIREMENT_CONFIRM_ENVELOPE: WriteEnvelope = 'data';

/** 백엔드가 열어 주는 동작 이름. 🔒 봉투의 `available_actions` 에 있을 때만 버튼을 만든다. */
export const CONFIRM_ACTION = 'confirm_grant_requirements';

export const REQUIREMENT_OUTCOMES = ['met', 'not_met', 'not_applicable'] as const;
export type RequirementOutcome = (typeof REQUIREMENT_OUTCOMES)[number];

/** 점주에게 보이는 선택지 설명. 결과 이름은 어휘 표(`GRANT_REQUIREMENT_OUTCOME_LABEL`)가 소유한다. */
export const REQUIREMENT_OUTCOME_HINT: Readonly<Record<RequirementOutcome, string>> = {
  met: '공고 원문에 요건이 있고, 이 매장은 그 요건을 충족합니다.',
  not_met: '공고 원문에 요건이 있고, 이 매장은 그 요건을 충족하지 못합니다.',
  not_applicable: '공고 원문에 해당 요건 제한이 없습니다.',
};

/** 현재 매장·공고에 기록된 가장 나중 확인. */
export type RecordedConfirmation = {
  readonly outcome: RequirementOutcome;
  /** 이 확인이 지금 공고 개정에 쓰이는가. `false` 면 공고가 개정되어 쓰이지 않는다. */
  readonly applies: boolean;
  readonly revision: number;
  readonly confirmedAt: string | null;
  readonly coveredAxes: readonly string[];
};

export type RequirementConfirmContext = {
  readonly opportunityId: string;
  /** 64자 해시. 화면에 그리지 않지만 기록 본문이 요구한다(어느 개정을 보고 확인했는지). */
  readonly sourceVersion: string;
  readonly revision: number;
  /** 봉투가 이 동작을 열어 주었는가. 🔒 역할과 공고 상태를 화면이 짐작하지 않는다. */
  readonly canConfirm: boolean;
  readonly current: RecordedConfirmation | null;
};

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function isOutcome(value: unknown): value is RequirementOutcome {
  return typeof value === 'string' && (REQUIREMENT_OUTCOMES as readonly string[]).includes(value);
}

/**
 * 계약의 `requirement_confirmation` 을 읽는다.
 *
 * 🔒 모양이 틀리면 `null` 이다 - 없는 확인을 지어내지 않는다. 이 값이 `null` 이면 화면은
 *    '확인한 기록 없음' 이라고 말하므로, 읽다 만 값으로 '확인됨' 을 말하는 것보다 안전하다.
 */
export function parseRecordedConfirmation(value: unknown): RecordedConfirmation | null {
  const data = record(value);
  if (!data || !isOutcome(data.outcome)) return null;
  const revision = data.opportunity_revision;
  if (typeof revision !== 'number' || !Number.isInteger(revision) || revision < 1) return null;
  const axes = Array.isArray(data.covered_axes)
    ? data.covered_axes.filter((axis): axis is string => typeof axis === 'string')
    : [];
  return {
    outcome: data.outcome,
    applies: data.applies_to_current_revision === true,
    revision,
    confirmedAt: typeof data.confirmed_at === 'string' ? data.confirmed_at : null,
    coveredAxes: axes,
  };
}

export function confirmPath(opportunityId: string): string {
  return `/api/grants/${encodeURIComponent(opportunityId)}/requirement-confirmations`;
}

export function confirmIssues(context: RequirementConfirmContext): string[] {
  const issues: string[] = [];
  if (!context.canConfirm) issues.push('지금은 요건 확인을 기록할 수 없습니다.');
  if (!/^[0-9a-f]{64}$/.test(context.sourceVersion)) issues.push('공고 판 번호를 읽지 못했습니다.');
  return issues;
}

export function confirmBody(
  context: RequirementConfirmContext,
  input: { storeId: string; outcome: RequirementOutcome; idempotencyKey: string },
): Record<string, unknown> {
  return {
    store_id: input.storeId,
    expected_source_version: context.sourceVersion,
    outcome: input.outcome,
    idempotency_key: input.idempotencyKey,
  };
}

/**
 * 상세 화면의 '요건 확인' 사실 한 줄.
 *
 * 🔒 쓰이지 않는 확인은 **쓰이지 않는다고** 말한다. 이전 개정의 확인을 현재 공고의 확인처럼
 *    보여 주면, 점주는 개정된 원문을 다시 읽지 않는다.
 */
export function confirmationSummary(
  context: { readonly revision: number },
  recorded: RecordedConfirmation | null,
): string {
  if (!recorded) return '기록 없음 - 공고 원문을 읽고 직접 확인해 주세요';
  const label = grantRequirementOutcomeLabel(recorded.outcome);
  const when = recorded.confirmedAt ? displayDateTime(recorded.confirmedAt) : null;
  const where = `공고 개정 ${recorded.revision}${when ? ` · ${when}` : ''}`;
  return recorded.applies
    ? `점주가 원문으로 확인: ${label} (${where})`
    : `이전 개정의 확인은 지금 공고에 쓰지 않습니다: ${label} (${where}). `
      + `공고가 개정 ${context.revision} 로 바뀌었으니 원문을 다시 확인해 주세요`;
}

/** 확인이 덮은 조건 이름들. 점주가 무엇을 확인한 것인지 보이게 한다. */
export function coveredAxesLabel(axes: readonly string[]): string {
  return axes.map(storeFactLabel).join(' · ');
}
