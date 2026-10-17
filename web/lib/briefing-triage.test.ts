import { describe, expect, it } from 'vitest';

import { autoClosedCount, briefingSections, isUrgent, triage } from '@/lib/briefing-triage';
import type { ManagerBriefing, ManagerBriefingItem } from '@/lib/manager-types';
import { normalSummary, type NormalSummary } from '@/lib/normal-summary';

/**
 * 긴급 인터럽트 판정 (PLAN_49 M4 · `42` §3).
 *
 * 🔒 이 파일이 지키는 것
 *
 * - **긴급이 묻히지 않는다.** 진행 중 항목에서도 걷어낸다 — 사고는 Agent 가 처리 중이어도
 *   긴급이다.
 * - **자동 종결을 0 으로 떨어뜨리지 않는다.** 모르는 것과 없는 것은 다르다. 0 은
 *   "자동 종결이 없었다"는 **주장**이고, 그 주장은 L4 투명 노출을 무력화한다.
 */

function item(overrides: Partial<ManagerBriefingItem> = {}): ManagerBriefingItem {
  return {
    id: overrides.id ?? 'item-1',
    case_id: 'case-1',
    case_version: 1,
    feature_id: 'F03',
    primary_capability_id: 'PEO-01',
    confidence: 0.9,
    confidence_basis: '',
    store: { id: 's1', name: '성수점' },
    severity: 'attention',
    user_attention: 'decision',
    state: 'awaiting_approval',
    title: '근무표 확정',
    one_line_impact: '',
    agent_work_summary: '',
    freshness: {} as ManagerBriefingItem['freshness'],
    delivery_evidence_level: 'LOCAL_INTEGRATED' as ManagerBriefingItem['delivery_evidence_level'],
    data_source_mode: 'LIVE' as ManagerBriefingItem['data_source_mode'],
    effect_capability: 'READ_ONLY_SURFACE' as ManagerBriefingItem['effect_capability'],
    execution_status: 'not_executed' as ManagerBriefingItem['execution_status'],
    status_basis: 'APPROVAL' as ManagerBriefingItem['status_basis'],
    retry_state: 'none' as ManagerBriefingItem['retry_state'],
    evidence_count: 1,
    updated_at: '2026-08-16T00:00:00+09:00',
    ...overrides,
  };
}

function briefingOf(
  decision: ManagerBriefingItem[],
  inProgress: ManagerBriefingItem[] = [],
  summary: Partial<NormalSummary> = {},
): ManagerBriefing {
  return {
    as_of: '2026-08-16T09:00:00+09:00',
    tenant_id: 't1',
    store_scope: ['s1'],
    source_freshness: 'fresh',
    decision_items: decision,
    in_progress_items: inProgress,
    deadline_notices: [],
    normal_summary: normalSummary(summary),
    connection_warnings: [],
    next_refresh_at: '2026-08-16T10:00:00+09:00',
  };
}

describe('briefingSections', () => {
  it('moves human takeover into decisions and keeps unexecuted work out of automatic progress', () => {
    const takeover = item({ id: 'failed', execution_status: 'failed_takeover', retry_state: 'MANUAL_REQUIRED', user_attention: 'immediate' });
    const queued = item({ id: 'queued', execution_status: 'approved_queued', user_attention: 'none' });
    const notExecuted = item({ id: 'waiting', execution_status: 'not_executed', user_attention: 'digest' });
    const projected = briefingSections(briefingOf([], [takeover, queued, notExecuted]));
    expect(projected.decisions.map((row) => row.id)).toEqual(['failed']);
    expect(projected.inProgress.map((row) => row.id)).toEqual(['queued']);
    expect(projected.waiting.map((row) => row.id)).toEqual(['waiting']);
  });
  it('counts an automatic retry only when it is actually scheduled', () => {
    const scheduled = item({ id: 'retry', execution_status: 'failed_retryable', retry_state: 'SCHEDULED', user_attention: 'digest' });
    const unscheduled = item({ id: 'unknown', execution_status: 'failed_retryable', retry_state: 'NONE', user_attention: 'digest' });
    expect(briefingSections(briefingOf([], [scheduled, unscheduled])).inProgress.map((row) => row.id)).toEqual(['retry']);
  });
  it('keeps one row when the same item is returned in both sections', () => {
    const shared = item({ id: 'same' });
    const result = briefingSections(briefingOf([shared], [shared]));
    expect(result.decisions).toHaveLength(1);
    expect(result.waiting).toHaveLength(0);
  });
});

describe('isUrgent', () => {
  it('🔒 공허한 통과 방지 — 평범한 항목은 긴급이 아니다', () => {
    expect(isUrgent(item())).toBe(false);
  });

  it.each(['urgent', 'critical'] as const)('심각도 %s 는 긴급이다', (severity) => {
    expect(isUrgent(item({ severity }))).toBe(true);
  });

  it('즉시 개입 요구는 심각도와 무관하게 긴급이다', () => {
    expect(isUrgent(item({ severity: 'normal', user_attention: 'immediate' }))).toBe(true);
  });
});

describe('triage', () => {
  it('브리핑이 없으면 전부 빈 목록이다', () => {
    expect(triage(null)).toEqual({
      urgent: [],
      awaitingApproval: [],
      decisions: [],
      inProgress: [],
    });
  });

  it('🔒 진행 중 항목에서도 긴급을 걷어낸다 — 사고는 처리 중에도 긴급이다', () => {
    const incident = item({ id: 'incident', feature_id: 'F09', severity: 'critical' });
    const result = triage(briefingOf([], [incident, item({ id: 'routine' })]));

    expect(result.urgent.map((i) => i.id)).toEqual(['incident']);
    // 배너로 올라간 항목은 아래 목록에서 중복되지 않는다.
    expect(result.inProgress.map((i) => i.id)).toEqual(['routine']);
  });

  it('승인 대기와 결정 카드를 가른다', () => {
    const approve = item({
      id: 'approve',
      next_user_action: { kind: 'APPROVE', label: '승인 검토' } as never,
    });
    const decide = item({ id: 'decide' });
    const result = triage(briefingOf([approve, decide]));

    expect(result.awaitingApproval.map((i) => i.id)).toEqual(['approve']);
    expect(result.decisions.map((i) => i.id)).toEqual(['decide']);
  });

  it('🔒 긴급은 승인/결정 칸에서 중복되지 않는다', () => {
    const urgentApprove = item({
      id: 'urgent-approve',
      severity: 'critical',
      next_user_action: { kind: 'APPROVE', label: '승인 검토' } as never,
    });
    const result = triage(briefingOf([urgentApprove]));

    expect(result.urgent).toHaveLength(1);
    expect(result.awaitingApproval).toHaveLength(0);
    expect(result.decisions).toHaveLength(0);
  });

  it('🔒 공허한 통과 방지 — 긴급이 없으면 배너 대상도 없다', () => {
    const result = triage(briefingOf([item(), item({ id: 'two' })]));
    expect(result.urgent).toEqual([]);
    expect(result.decisions).toHaveLength(2);
  });
});

describe('autoClosedCount', () => {
  it('서버가 준 값을 그대로 쓴다', () => {
    expect(autoClosedCount(briefingOf([], [], { auto_closed_count: 5 }))).toBe(5);
    expect(autoClosedCount(briefingOf([], [], { auto_closed_count: 0 }))).toBe(0);
  });

  it('🔒 모르면 null 이다 — 0 은 "없었다"는 주장이 된다', () => {
    // 🔒 **타입이 막아 주는 것과 런타임에 올 수 있는 것은 다르다.** 백엔드 계약은
    //    `auto_closed_count: number` 를 **필수**로 선언하므로(PLAN_53 Phase 2) 아래 두
    //    모양은 tsc 를 통과하지 못한다 — 그래서 캐스트한다. 그러나 저하된 BFF·구버전
    //    서버·프록시 오류는 **여전히 이 본문을 실제로 보낼 수 있고**, 그때 화면이 0 을
    //    말하면 "자동 종결이 없었다" 는 거짓 주장이 된다. 캐스트는 검사를 끄는 것이
    //    아니라 *타입이 도달하지 못하는 경로를 일부러 밟는 것*이다.
    const malformed = { auto_closed_count: 'many' } as unknown as Partial<NormalSummary>;
    const absent = {} as Partial<NormalSummary>;

    expect(autoClosedCount(briefingOf([], [], malformed))).toBeNull();
    expect(
      autoClosedCount({
        ...briefingOf([]),
        normal_summary: absent as NormalSummary,
      }),
    ).toBeNull();
    expect(autoClosedCount(null)).toBeNull();
  });
});
