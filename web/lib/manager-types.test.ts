import { describe, expect, it } from 'vitest';

import {
  isDelegationPolicyList,
  isManagerBriefing,
  isManagerCaseDetail,
  isManagerCaseEvents,
} from './manager-types';

function briefing(dataSourceMode: string) {
  return {
    as_of: '2026-07-14T08:00:00+09:00',
    tenant_id: 'tenant-a',
    store_scope: [],
    source_freshness: 'fresh',
    decision_items: [
      {
        id: 'item-1',
        case_id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
        feature_id: 'F01',
        primary_capability_id: 'int01',
        title: '확인할 일',
        execution_status: 'approval_required',
        data_source_mode: dataSourceMode,
      },
    ],
    in_progress_items: [],
    deadline_notices: [],
    normal_summary: {},
    connection_warnings: [],
    next_refresh_at: '2026-07-14T08:05:00+09:00',
  };
}

describe('manager response guard', () => {
  it('accepts live server projections and rejects fixture-shaped production data', () => {
    expect(isManagerBriefing(briefing('LIVE'))).toBe(true);
    expect(isManagerBriefing(briefing('FIXTURE'))).toBe(false);
    expect(isManagerBriefing(briefing('UNKNOWN'))).toBe(false);
  });

  it('requires compiled policy digest, diff, and revocation epoch', () => {
    const policy = {
      as_of: '2026-07-14T08:00:00+09:00', store_id: null, feature_ids: ['F01'],
      versions: [], effective: [{
        feature_id: 'F01', delegation_policy_version: 1,
        compiled_authorization_digest: `sha256:${'a'.repeat(64)}`,
        revocation_epoch: 0, compiled_diff: {},
      }],
    };
    expect(isDelegationPolicyList(policy)).toBe(true);
    expect(isDelegationPolicyList({ ...policy, effective: [{ ...policy.effective[0], compiled_diff: null }] }))
      .toBe(false);
  });

  it('accepts only typed case detail and redacted event projections', () => {
    const summary = {
      case_id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', store_id: null,
      feature_id: 'F01', primary_capability_id: 'int01', kind: 'task', title: '오픈 점검',
      lifecycle: 'detected', severity: 'attention', user_attention: 'decision', confidence: 0.8,
      execution_status: 'not_executed', status_basis: 'INTERNAL_STATE', retry_state: 'none',
      cancel_outcome: 'not_requested', available_actions: ['acknowledge'], evidence_count: 0,
      version: 1, updated_at: '2026-07-14T08:00:00+09:00',
    };
    const detail = {
      case: summary, summary: '점검 필요', goal: '오픈 준비', state: 'detected',
      state_reason: '체크 누락', plan_steps: [], canonical_facts: [], evidence: [],
      policy_snapshot_summary: {}, approvals: [], execution_receipts: [],
      execution_status: 'not_executed', retry_state: 'none', status_basis: 'INTERNAL_STATE',
      timeline_cursor: null, available_actions: ['acknowledge'], privacy_notice: null,
      completion_status: 'not_satisfied', forbidden_claims: [], limitations: [],
    };
    const events = {
      items: [{
        event_id: 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb', event_type: 'case.opened',
        actor_type: 'system', actor_ref: 'runtime', source_type: 'signal', source_ref: 'signal:1',
        occurred_at: '2026-07-14T08:00:00+09:00', payload_ref: 'payload:redacted',
        payload_hash: 'a'.repeat(64), evidence_refs: [], redaction_profile: 'manager_default',
      }], next_cursor: null,
    };
    expect(isManagerCaseDetail(detail)).toBe(true);
    expect(isManagerCaseEvents(events)).toBe(true);
    expect(isManagerCaseDetail({ ...detail, execution_receipts: 'provider-secret' })).toBe(false);
    expect(isManagerCaseEvents({ ...events, items: [{ ...events.items[0], payload_hash: 'raw' }] }))
      .toBe(false);
  });
});
