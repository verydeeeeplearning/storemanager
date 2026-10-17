/**
 * 컴포넌트 테스트용 `ManagerBriefing` 빌더 (PLAN_54 x4).
 *
 * 🔒 **`manager-briefing-e2e.ts` 를 쓰지 않는 이유.** 그 파일은 `server-only` 라
 *    jsdom 갈래에서 import 하는 순간 죽는다. 그리고 그 fixture 는 E2E 서사를 위한
 *    구체적인 데이터라, 렌더 단위 테스트가 그것을 붙잡으면 서사가 바뀔 때 함께 깨진다.
 *
 * ⚠️ **여기 기본값은 "이 값이 옳다" 가 아니라 "이 테스트가 이 값을 보지 않는다" 는 뜻이다.**
 *    검증하는 값은 반드시 `overrides` 로 명시한다 — `normal-summary.ts` 가 같은 규칙을 쓴다.
 */

import type { ManagerBriefing, ManagerBriefingItem } from '@/lib/manager-types';
import { normalSummary } from '@/lib/normal-summary';

const FRESHNESS: ManagerBriefingItem['freshness'] = {
  source_mode: 'LIVE',
  observed_at: '2026-08-21T08:50:00+09:00',
  stale_after: '2026-08-21T21:00:00+09:00',
  is_stale: false,
  completeness_ratio: 1,
  missing_fields: [],
};

export function briefingItem(overrides: Partial<ManagerBriefingItem> = {}): ManagerBriefingItem {
  return {
    id: 'item-1',
    case_id: 'cccccccc-cccc-4ccc-8ccc-cccccccccccc',
    case_version: 1,
    feature_id: 'F05',
    primary_capability_id: 'MON-02',
    confidence: 0.9,
    confidence_basis: '관측 3건 일치',
    store: { id: 's1', name: '칠곡점' },
    severity: 'attention',
    user_attention: 'decision',
    state: 'detected',
    title: '항목 제목',
    one_line_impact: '',
    agent_work_summary: '',
    next_user_action: null,
    freshness: FRESHNESS,
    delivery_evidence_level: 'LOCAL_INTEGRATED',
    data_source_mode: 'LIVE',
    effect_capability: 'PROPOSAL_ONLY',
    execution_status: 'not_executed',
    status_basis: 'INTERNAL_STATE',
    retry_state: 'NONE',
    evidence_count: 2,
    updated_at: '2026-08-21T09:00:00+09:00',
    ...overrides,
  };
}

export function briefingFixture(overrides: Partial<ManagerBriefing> = {}): ManagerBriefing {
  return {
    as_of: '2026-08-21T09:00:00+09:00',
    tenant_id: '11111111-1111-1111-1111-111111111111',
    store_scope: ['s1', 's2', 's3'],
    source_freshness: 'fresh',
    decision_items: [],
    in_progress_items: [],
    deadline_notices: [],
    normal_summary: normalSummary(),
    connection_warnings: [],
    next_refresh_at: '2026-08-21T10:00:00+09:00',
    ...overrides,
  };
}
