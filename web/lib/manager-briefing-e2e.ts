import 'server-only';

import { cookies } from 'next/headers';
import { shouldServeFixture } from '@/lib/e2e-mock';
import {
  isManagerBriefing,
  type ManagerBriefing,
  type ManagerBriefingItem,
} from '@/lib/manager-types';
import { normalSummary } from '@/lib/normal-summary';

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
  case_version: 1,
  feature_id: 'F05',
  primary_capability_id: 'MON-02',
  confidence: 0.92,
  confidence_basis: 'POS 원가 관측 3건 일치',
  store: { id: STORE_SEONGSU, name: '성수점' },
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
    approval_contract: 'A1',
    required_role: 'owner',
    risk_tier: 'R2',
  },
  freshness: FRESHNESS,
  delivery_evidence_level: 'LOCAL_INTEGRATED',
  data_source_mode: 'LIVE',
  effect_capability: 'PROPOSAL_ONLY',
  execution_status: 'not_executed',
  status_basis: 'APPROVAL',
  retry_state: 'NONE',
  evidence_count: 3,
  approval_id: 'approval:aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa',
  updated_at: '2026-07-16T08:55:00+09:00',
};

const IN_PROGRESS_ITEM: ManagerBriefingItem = {
  id: 'briefing-item:progress:customer-draft',
  case_id: 'dddddddd-dddd-4ddd-8ddd-dddddddddddd',
  case_version: 1,
  feature_id: 'F08',
  primary_capability_id: 'GRO-01',
  confidence: 0.85,
  confidence_basis: '문의 분류 결과 단일 매칭',
  store: { id: STORE_YEONNAM, name: '연남점' },
  severity: 'info',
  user_attention: 'digest',
  state: 'executing',
  title: '연남점 고객 문의 답변 초안 작성 중',
  one_line_impact: '고객 문의 1건에 대한 답변 초안을 준비하고 있습니다.',
  agent_work_summary: 'Agent가 문의 내용을 분류하고 초안을 작성하는 중입니다',
  next_user_action: null,
  freshness: FRESHNESS,
  delivery_evidence_level: 'LOCAL_INTEGRATED',
  data_source_mode: 'LIVE',
  effect_capability: 'PROPOSAL_ONLY',
  execution_status: 'not_executed',
  status_basis: 'INTERNAL_STATE',
  retry_state: 'NONE',
  evidence_count: 1,
  approval_id: null,
  updated_at: '2026-07-16T08:40:00+09:00',
};

/** 같은 case의 run event + outbox event가 카드 분리 없이 근거 건수로 합산된 단일 카드. */
const RUN_OUTBOX_FOLDED_ITEM: ManagerBriefingItem = {
  id: 'briefing-item:progress:order-dispatch',
  case_id: 'eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee',
  case_version: 1,
  feature_id: 'F07',
  primary_capability_id: 'EXE-02',
  confidence: 0.88,
  confidence_basis: '실행 영수증·발송 대기 기록 합산',
  store: null,
  severity: 'info',
  user_attention: 'digest',
  state: 'executing',
  title: '잠실점 소모품 발주 접수 확인 진행',
  one_line_impact: '발주 접수 결과를 확인하는 중이며 점주 결정은 필요하지 않습니다.',
  agent_work_summary: 'Agent가 발주 실행 기록과 발송 대기 기록을 하나의 사안으로 관리합니다',
  next_user_action: null,
  freshness: FRESHNESS,
  delivery_evidence_level: 'LOCAL_INTEGRATED',
  data_source_mode: 'LIVE',
  effect_capability: 'READ_ONLY',
  execution_status: 'dispatched_unconfirmed',
  status_basis: 'OUTBOX',
  retry_state: 'NONE',
  evidence_count: 2,
  approval_id: null,
  updated_at: '2026-07-16T08:45:00+09:00',
};

function base(storeScope: string[]): Omit<ManagerBriefing, 'decision_items' | 'in_progress_items' | 'normal_summary'> {
  return {
    deadline_notices: [],
    as_of: '2026-07-16T09:00:00+09:00',
    tenant_id: TENANT_ID,
    store_scope: storeScope,
    source_freshness: 'fresh',
    connection_warnings: [],
    next_refresh_at: '2026-07-16T09:30:00+09:00',
  };
}

/**
 * F09 안전 사고 — 🔒 **긴급 인터럽트**의 E2E 대상 (PLAN_49 M4 · `42` §3).
 *
 * `in_progress_items` 에 둔 것은 의도다: 사고는 Agent 가 처리 중이어도 긴급이다.
 * 여기에 두면 "결정 칸만 긴급일 수 있다"는 잘못된 구현이 E2E 에서 드러난다.
 */
const URGENT_INCIDENT_ITEM: ManagerBriefingItem = {
  ...IN_PROGRESS_ITEM,
  id: 'briefing-item:urgent:kitchen-incident',
  case_id: 'dddddddd-dddd-4ddd-8ddd-dddddddddddd',
  feature_id: 'F09',
  severity: 'critical',
  user_attention: 'immediate',
  title: '주방 안전 사고 접수',
  one_line_impact: '심각도 확인이 필요합니다.',
};

const FIXTURES: Record<string, () => ManagerBriefing> = {
  'briefing:approval-pending': () => ({
    ...base([STORE_SEONGSU]),
    decision_items: [DECISION_APPROVAL_ITEM],
    in_progress_items: [IN_PROGRESS_ITEM],
    normal_summary: normalSummary({ store_count: 1, metric_count: 12 }),
  }),
  'briefing:urgent-incident': () => ({
    ...base([STORE_SEONGSU]),
    decision_items: [DECISION_APPROVAL_ITEM],
    in_progress_items: [URGENT_INCIDENT_ITEM],
    // L4 자동 종결 투명 노출 — 서버가 값을 주는 경우.
    normal_summary: normalSummary({ store_count: 1, metric_count: 12, auto_closed_count: 5 }),
  }),
  // 🔒 **저하된 상류** — 서버가 `auto_closed_count` 를 주지 않는 경우.
  //    백엔드 계약(`NormalSummaryDTO`)은 이 필드를 **필수**로 선언하므로 정상 서버는
  //    이 본문을 보내지 않는다. 그러나 저하된 BFF·구버전 서버·프록시 오류는 여전히
  //    보낼 수 있고, 그때 화면이 "0건" 이라고 말하면 그건 *모른다는 사실*이 아니라
  //    **없었다는 주장**이 된다(L4 투명성의 정반대). 캐스트는 타입 검사를 끄는 것이
  //    아니라 **타입이 도달하지 못하는 실제 경로를 일부러 재현**하는 것이다.
  'briefing:auto-closed-unknown': () => ({
    ...base([STORE_SEONGSU]),
    decision_items: [DECISION_APPROVAL_ITEM],
    in_progress_items: [],
    normal_summary: (() => {
      const { auto_closed_count: _omitted, ...rest } = normalSummary({
        store_count: 1,
        metric_count: 12,
      });
      return rest as ReturnType<typeof normalSummary>;
    })(),
  }),
  'briefing:run-outbox-same-case': () => ({
    ...base([STORE_SEONGSU, STORE_YEONNAM]),
    decision_items: [],
    in_progress_items: [RUN_OUTBOX_FOLDED_ITEM],
    normal_summary: normalSummary({ store_count: 2, metric_count: 14 }),
  }),
  'briefing:normal-folded': () => ({
    ...base([STORE_SEONGSU, STORE_YEONNAM]),
    decision_items: [],
    in_progress_items: [],
    // 🔴 `suppressed_nonurgent_decision_count` 를 실어 보내는 첫 fixture 다
    //    (PLAN_54 C1 Phase 1). 백엔드는 이 값을 오래전부터 계산했는데 렌더하는 코드가
    //    web 전체에 0건이었고, 그래서 **"볼 것을 줄여 준다"는 이 제품의 주장이 화면에
    //    한 번도 나온 적이 없었다.** 이제 E2E 가 그것을 본다.
    normal_summary: normalSummary({
      store_count: 2,
      metric_count: 20,
      suppressed_nonurgent_decision_count: 3,
    }),
  }),
};

/**
 * @returns `undefined` = mock 미적용(실경로 계속), `ManagerBriefing` = 고정 fixture,
 *          `null` = 정직한 비가용(`briefing:unavailable` 포함 미정의 briefing 갈래).
 */
export async function e2eManagerBriefing(): Promise<ManagerBriefing | null | undefined> {
  // 🔒 **상류가 붙어 있으면 fixture 를 내보내지 않는다** (PLAN_53 Phase 3).
  //    `isE2EMockEnabled()` + 쿠키 직접 읽기로는 그 판단이 빠진다 — 그 조합이 F3 을
  //    만들었다(이 화면은 fixture 신원, 옆 라우트는 실 권한 → 403).
  const branch = (await cookies()).get('storeos_e2e_branch')?.value;
  if (!shouldServeFixture(branch)) return undefined;
  if (!branch?.startsWith('briefing:')) return undefined;
  const fixture = FIXTURES[branch]?.();
  if (!fixture) return null;
  return isManagerBriefing(fixture) ? fixture : null;
}
