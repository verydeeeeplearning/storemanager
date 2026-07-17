import 'server-only';

import { cookies } from 'next/headers';
import { isE2EMockEnabled } from '@/lib/e2e-mock';
import {
  isManagerBriefing,
  type ManagerBriefing,
  type ManagerBriefingItem,
} from '@/lib/manager-types';

/**
 * E2E 전용 manager briefing upstream mock (SSOT §5 server-side mock 정책).
 * `GET /v1/manager/briefings/today`는 서버측 fetch라 브라우저 route 인터셉트가 불가능하므로,
 * E2E_MOCK=1일 때 seed branch cookie(`storeos_e2e_branch`)가 `briefing:*` 갈래면
 * 고정 fixture를 반환한다. production에서는 isE2EMockEnabled() 가드로 항상 비활성.
 *
 * fixture는 렌더 전 isManagerBriefing 타입가드를 실제로 통과시켜 검증한다 —
 * 가드를 못 넘는 fixture는 실앱과 동일하게 정직한 비가용(null)로 떨어진다.
 */

const TENANT_ID = '11111111-1111-1111-1111-111111111111';
const STORE_SEONGSU = '11111111-1111-1111-1111-111111111111';
const STORE_YEONNAM = '22222222-2222-2222-2222-222222222222';

const FRESHNESS = {
  source_mode: 'LIVE',
  observed_at: '2026-07-16T08:50:00+09:00',
  stale_after: '2026-07-16T21:00:00+09:00',
  is_stale: false,
  completeness_ratio: 1,
  missing_fields: [],
} satisfies ManagerBriefingItem['freshness'];

const DECISION_APPROVAL_ITEM: ManagerBriefingItem = {
  id: 'briefing-item:decision:margin-order',
  case_id: 'cccccccc-cccc-4ccc-8ccc-cccccccccccc',
  feature_id: 'F05',
  primary_capability_id: 'MON-02',
  severity: 'attention',
  user_attention: 'decision',
  state: 'awaiting_approval',
  title: '성수점 우유 발주 단가 조정 승인',
  one_line_impact: '이번 주 마진이 1.2%p 낮아질 수 있어 발주 단가 조정이 필요합니다.',
  agent_work_summary: 'Agent가 원가 상승을 감지하고 대체 발주안을 준비했습니다',
  next_user_action: {
    kind: 'APPROVE',
    label: '승인 검토',
    inaction_behavior: '오늘 18:00까지 결정하지 않으면 기존 발주안이 유지됩니다.',
  },
  freshness: FRESHNESS,
  delivery_evidence_level: 'recorded',
  data_source_mode: 'LIVE',
  effect_capability: 'proposal_only',
  execution_status: 'NOT_EXECUTED',
  status_basis: '실행 기록 없음 · 승인 대기',
  retry_state: 'none',
  evidence_count: 3,
  approval_id: 'approval:aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa',
  updated_at: '2026-07-16T08:55:00+09:00',
};

const IN_PROGRESS_ITEM: ManagerBriefingItem = {
  id: 'briefing-item:progress:customer-draft',
  case_id: 'dddddddd-dddd-4ddd-8ddd-dddddddddddd',
  feature_id: 'F08',
  primary_capability_id: 'GRO-01',
  severity: 'info',
  user_attention: 'digest',
  state: 'executing',
  title: '연남점 고객 문의 답변 초안 작성 중',
  one_line_impact: '고객 문의 1건에 대한 답변 초안을 준비하고 있습니다.',
  agent_work_summary: 'Agent가 문의 내용을 분류하고 초안을 작성하는 중입니다',
  next_user_action: null,
  freshness: FRESHNESS,
  delivery_evidence_level: 'recorded',
  data_source_mode: 'LIVE',
  effect_capability: 'proposal_only',
  execution_status: 'IN_PROGRESS',
  status_basis: '초안 생성 진행 기록',
  retry_state: 'none',
  evidence_count: 1,
  approval_id: null,
  updated_at: '2026-07-16T08:40:00+09:00',
};

/** 같은 case의 run event + outbox event가 카드 분리 없이 근거 건수로 합산된 단일 카드. */
const RUN_OUTBOX_FOLDED_ITEM: ManagerBriefingItem = {
  id: 'briefing-item:progress:order-dispatch',
  case_id: 'eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee',
  feature_id: 'F07',
  primary_capability_id: 'EXE-02',
  severity: 'info',
  user_attention: 'digest',
  state: 'executing',
  title: '잠실점 소모품 발주 접수 확인 진행',
  one_line_impact: '발주 접수 결과를 확인하는 중이며 점주 결정은 필요하지 않습니다.',
  agent_work_summary: 'Agent가 발주 실행 기록과 발송 대기 기록을 하나의 사안으로 관리합니다',
  next_user_action: null,
  freshness: FRESHNESS,
  delivery_evidence_level: 'recorded',
  data_source_mode: 'LIVE',
  effect_capability: 'monitor_only',
  execution_status: 'IN_PROGRESS',
  status_basis: '실행 영수증과 발송 대기 기록을 합산했습니다',
  retry_state: 'none',
  evidence_count: 2,
  approval_id: null,
  updated_at: '2026-07-16T08:45:00+09:00',
};

function base(storeScope: string[]): Omit<ManagerBriefing, 'decision_items' | 'in_progress_items' | 'normal_summary'> {
  return {
    as_of: '2026-07-16T09:00:00+09:00',
    tenant_id: TENANT_ID,
    store_scope: storeScope,
    source_freshness: 'fresh',
    connection_warnings: [],
    next_refresh_at: '2026-07-16T09:30:00+09:00',
  };
}

const FIXTURES: Record<string, () => ManagerBriefing> = {
  'briefing:approval-pending': () => ({
    ...base([STORE_SEONGSU]),
    decision_items: [DECISION_APPROVAL_ITEM],
    in_progress_items: [IN_PROGRESS_ITEM],
    normal_summary: { store_count: 1, metric_count: 12 },
  }),
  'briefing:run-outbox-same-case': () => ({
    ...base([STORE_SEONGSU, STORE_YEONNAM]),
    decision_items: [],
    in_progress_items: [RUN_OUTBOX_FOLDED_ITEM],
    normal_summary: { store_count: 2, metric_count: 14 },
  }),
  'briefing:normal-folded': () => ({
    ...base([STORE_SEONGSU, STORE_YEONNAM]),
    decision_items: [],
    in_progress_items: [],
    normal_summary: { store_count: 2, metric_count: 20 },
  }),
};

/**
 * @returns `undefined` = mock 미적용(실경로 계속), `ManagerBriefing` = 고정 fixture,
 *          `null` = 정직한 비가용(`briefing:unavailable` 포함 미정의 briefing 갈래).
 */
export async function e2eManagerBriefing(): Promise<ManagerBriefing | null | undefined> {
  if (!isE2EMockEnabled()) return undefined;
  const branch = (await cookies()).get('storeos_e2e_branch')?.value;
  if (!branch?.startsWith('briefing:')) return undefined;
  const fixture = FIXTURES[branch]?.();
  if (!fixture) return null;
  return isManagerBriefing(fixture) ? fixture : null;
}
