import {
  PAYROLL_ACTION_LABEL,
  PAYROLL_BLOCKER_LABEL,
  PAYROLL_REVIEW_STATUS_LABEL,
  PAYROLL_WARNING_LABEL,
  payrollLabel,
} from './payroll-labels';
import { displayDateTime } from './display-date';
import { taskStatusLabel } from './staff-tasks';

/**
 * 마감 한 줄 — **서울 시각으로** 읽는다.
 *
 * 🔒 오프셋을 붙여 두지 않으면 `…T14:59:00Z` 가 그대로 보이고, 직원은 그것을 오후 2시 59분
 *    으로 읽는다. 실제로는 서울 23:59 다 — 9시간짜리 오해이고, **하루 중 어느 때 봐도
 *    똑같이 틀리므로** 눈으로는 영영 안 잡힌다.
 */
function seoulDueLabel(value: string | null): string {
  if (!value) return '미정';
  // 🔒 못 읽는 값을 조용히 '미정' 으로 덮지 않는다 — 원문을 보여야 원인을 찾는다.
  return displayDateTime(value) ?? value;
}

export type LiveSurfaceKey =
  | 'schedule' | 'labor' | 'margin' | 'grants' | 'orders' | 'reviews' | 'campaigns'
  | 'monitoring' | 'forecast' | 'franchise' | 'social' | 'location' | 'staff'
  | 'store-onboarding';

/**
 * `LiveFeatureSurface` 가 **스스로 조회할 수 있는** 화면 — `LiveSurfaceKey` 의 진부분집합.
 *
 * 🔒 **두 집합이 다른 것은 결함이 아니다.** `staff` 는 `StaffToday`, `store-onboarding` 은
 *    자기 컴포넌트가 직접 `parseLiveFeature` 를 부른다 — 파서는 있지만 범용 조회 화면이
 *    맡지 않는다. 처음엔 이 차이를 표류로 읽었는데, **소비자를 확인하니 의도였다**
 *    (`[[grep-shaped-conclusions]]`: 두 목록이 다르다는 사실만으로는 어느 쪽이 틀렸는지
 *    말할 수 없다).
 *
 * 🔴 그전까지 이 12개가 `[surface]/page.tsx` 안에 **손으로 적힌 배열**로만 있었다. 목록이
 *    둘이면 다음 화면을 더할 때 한쪽만 고쳐지고 둘 다 맞아 보인다 — 이제 여기가 정본이고
 *    `endpoint()` 의 매핑이 타입으로 전수성을 강제한다.
 */
export const LIVE_FEATURE_FETCHABLE = [
  'schedule', 'labor', 'margin', 'grants', 'orders', 'reviews', 'campaigns',
  'monitoring', 'forecast', 'franchise', 'social', 'location',
] as const satisfies readonly LiveSurfaceKey[];

export type LiveFetchableSurface = (typeof LIVE_FEATURE_FETCHABLE)[number];

export type LiveMetric = { label: string; value: string; tone?: 'good' | 'warn' | 'risk' };
export type LiveCard = { id: string; title: string; body: string; status: string; meta?: string };
export type LiveFeatureView = {
  metrics: LiveMetric[];
  cards: LiveCard[];
  sourceMode: string;
  deliveryEvidence: string;
  effectCapability: string;
  executionStatus?: string;
  statusBasis?: string;
  stale: boolean;
  warnings: string[];
};

export type DossierView = {
  caseId: string;
  state: string;
  version: number;
  sourceChanged: boolean;
  deadlinePassed: boolean;
  questions: { field: string; answered: boolean; reasonRef: string }[];
  artifacts: { version: number; contentRef: string; citations: number; conflicts: number }[];
  manualSubmission: boolean;
  submissionCapability: 'USER_MANUAL_ONLY';
  externalEffectCount: 0;
};

function record(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function array(value: unknown): Record<string, unknown>[] | null {
  return Array.isArray(value) && value.every(record) ? value : null;
}

function string(value: unknown): string | null {
  return typeof value === 'string' ? value : null;
}

function finite(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}

function prototypeData(value: unknown): boolean {
  if (Array.isArray(value)) return value.some(prototypeData);
  if (!record(value)) return false;
  if (value.static_prototype === true || value.fixture === true || value.mock === true) return true;
  return Object.values(value).some(prototypeData);
}

function common(value: unknown): {
  root: Record<string, unknown>;
  data: Record<string, unknown>;
  sourceMode: string;
  delivery: string;
  effect: string;
  stale: boolean;
} | null {
  if (!record(value) || !record(value.data) || prototypeData(value)) return null;
  const evidence = array(value.source_evidence) ?? [];
  const stale = evidence.some((item) => record(item.freshness) && item.freshness.is_stale === true);
  return {
    root: value,
    data: value.data,
    sourceMode: string(value.data_source_mode) ?? 'unavailable',
    delivery: string(value.delivery_evidence_level) ?? 'unavailable',
    effect: string(value.effect_capability) ?? 'unavailable',
    stale,
  };
}

function krw(value: unknown): string {
  return typeof value === 'number' && Number.isFinite(value)
    ? `${new Intl.NumberFormat('ko-KR').format(value)}원`
    : '금액 비공개';
}

function percent(value: unknown): string {
  return typeof value === 'number' && Number.isFinite(value) ? `${(value * 100).toFixed(1)}%` : '계산 불가';
}

function stringList(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((item): item is string => typeof item === 'string') : [];
}

export function parseLiveFeature(surface: LiveSurfaceKey, value: unknown): LiveFeatureView | null {
  if (surface === 'store-onboarding') {
    // 🔒 `/v1/onboarding/status` 는 표준 FeatureEnvelope 가 아니다 — 자체 형태라 자체 분기다.
    if (!record(value) || prototypeData(value)) return null;
    const workspace = string(value.workspaceState);
    const deadline = string(value.ddayAt);
    const remaining = finite(value.daysRemaining);
    const billing = record(value.billing) ? value.billing : null;
    const stores = array(value.stores);
    // 🔒 하나라도 없으면 **아무것도 그리지 않는다.** 부분 렌더링은 "결제 필요"를
    //    숨긴 채 진행 중처럼 보이게 만들 수 있다.
    if (!workspace || !deadline || remaining === null || !billing || !stores) return null;
    const billingState = string(billing.state);
    if (!billingState) return null;

    const cards: LiveCard[] = [];
    for (const item of stores) {
      const id = string(item.id); const name = string(item.name);
      const mapState = string(item.mapState); const state = string(item.onboardingState);
      if (!id || !name || !mapState || !state) return null;
      cards.push({
        id, title: name, status: state,
        body: string(item.address) ?? '주소 미입력',
        meta: `지도 ${mapState}`,
      });
    }

    const paid = billingState === 'PAYMENT_ACTIVE';
    return {
      metrics: [
        { label: '유예 남은 일수', value: String(remaining),
          tone: remaining <= 1 ? 'risk' : remaining <= 3 ? 'warn' : 'good' },
        // 서버가 준 절대시각을 그대로 보여준다 — 여기서 다시 세지 않는다.
        { label: 'D-day', value: deadline },
        { label: '결제', value: billingState, tone: paid ? 'good' : 'warn' },
        { label: '등록 매장', value: String(cards.length) },
      ],
      cards, sourceMode: 'SERVER_PROJECTION', deliveryEvidence: 'LOCAL_INTEGRATED',
      effectCapability: 'READ_ONLY_SURFACE', executionStatus: workspace, stale: false,
      warnings: paid
        ? []
        : ['결제 등록 전까지 기능 5+ 는 잠깁니다. 유예가 끝나도 데이터는 삭제하지 않습니다.'],
    };
  }

  if (surface === 'reviews') {
    if (!record(value) || prototypeData(value)) return null;
    const items = array(value.items);
    if (!items) return null;
    const cards: LiveCard[] = [];
    for (const item of items) {
      const id = string(item.caseId); const type = string(item.caseType); const state = string(item.state);
      if (!id || !type || !state || typeof item.version !== 'number' || item.connectorState === undefined) return null;
      cards.push({
        id, title: type, status: state,
        body: `심각도 ${string(item.severity) ?? 'unknown'} · 상호작용 ${finite(item.interactionCount) ?? 0} · 초안 ${finite(item.draftCount) ?? 0}`,
        meta: `connector ${String(item.connectorState)} · version ${item.version}`,
      });
    }
    return {
      metrics: [{ label: '열린 케이스', value: String(cards.length), tone: cards.length ? 'warn' : 'good' }],
      cards, sourceMode: 'SERVER_PROJECTION', deliveryEvidence: 'LOCAL_INTEGRATED',
      effectCapability: 'READ_ONLY_SURFACE', stale: false,
      warnings: ['게시·환불·교환은 자동 실행하지 않습니다. 수동 게시 attestation은 provider receipt가 아닙니다.'],
    };
  }

  if (surface === 'social') {
    if (!record(value) || prototypeData(value)) return null;
    const items = array(value.items);
    if (!items) return null;
    const cards: LiveCard[] = [];
    let scheduled = 0;
    for (const item of items) {
      const id = string(item.id);
      const channel = string(item.channel);
      const caption = string(item.caption);
      if (!id || !channel || !caption) return null;
      // 🔒 이 둘이 참이면 우리가 모르는 외부 발행이 일어났다는 뜻이다 — 조용히 그리지 않는다.
      if (item.external_effect !== false || item.execution_performed !== false) return null;
      const status = string(item.status) ?? 'unknown';
      if (status === 'scheduled') scheduled += 1;
      const tags = Array.isArray(item.hashtags)
        ? item.hashtags.filter((tag): tag is string => typeof tag === 'string')
        : [];
      cards.push({
        id, title: caption, status,
        body: `${channel} · 예약 ${string(item.scheduled_at) ?? '미정'} · 게시 ${string(item.published_at) ?? '없음'}`,
        meta: tags.join(' ') || `추천 시간 ${finite(item.suggested_hour) ?? '미정'}시`,
      });
    }
    return {
      metrics: [
        { label: '초안', value: String(cards.length - scheduled) },
        { label: '예약', value: String(scheduled), tone: 'good' },
      ],
      cards,
      sourceMode: 'SERVER_PROJECTION',
      deliveryEvidence: 'LOCAL_INTEGRATED',
      // 초안·예약까지만 한다. 실제 게시는 사용자가 각 채널에서 한다.
      effectCapability: 'PROPOSAL_ONLY',
      stale: false,
      warnings: ['초안과 예약만 관리합니다. SNS 실제 게시는 이 화면에서 실행되지 않습니다.'],
    };
  }

  if (surface === 'location') {
    if (!record(value) || prototypeData(value)) return null;
    const items = array(value.items);
    if (!items) return null;
    const cards: LiveCard[] = [];
    for (const item of items) {
      const id = string(item.id);
      const address = string(item.address);
      const payload = record(item.payload) ? item.payload : null;
      // 🔒 주소만 있고 근거가 없으면 브리프가 아니다.
      if (!id || !address || !payload) return null;
      if (item.external_effect !== false) return null;
      const assumptions = stringList(payload.assumptions);
      cards.push({
        id, title: address,
        status: string(payload.scenario_label) ?? '시나리오',
        body: `예상 월매출 ${krw(payload.monthly_sales_krw)} · 임대료 ${krw(payload.monthly_rent_krw)}`
          + ` · 영업이익 ${krw(payload.operating_margin_krw)}`,
        meta: assumptions.join(' · ') || `작성 ${string(item.created_at) ?? '시점 미상'}`,
      });
    }
    return {
      metrics: [{ label: '브리프', value: String(cards.length) }],
      cards,
      sourceMode: 'SERVER_PROJECTION',
      deliveryEvidence: 'LOCAL_INTEGRATED',
      effectCapability: 'READ_ONLY_SURFACE',
      stale: false,
      warnings: ['입지 브리프는 비교용 추정입니다. 계약·중개는 이 화면에서 실행되지 않습니다.'],
    };
  }

  if (surface === 'franchise') {
    // `franchise_roadmaps` 행 그대로 — stages/checklist 가 jsonb 배열이다.
    if (!record(value) || prototypeData(value)) return null;
    const items = array(value.items);
    if (!items) return null;
    const cards: LiveCard[] = [];
    let unmetTotal = 0;
    for (const item of items) {
      const id = string(item.id);
      const stages = array(item.stages);
      const checklist = array(item.checklist);
      // 🔒 체크리스트가 없으면 "무엇이 남았는가"를 말할 수 없다 — 단계 이름만 그리지 않는다.
      if (!id || !stages || !checklist) return null;
      const unmet = checklist.filter((entry) => entry.passed !== true);
      unmetTotal += unmet.length;
      const unmetLabels = unmet.map((entry) => string(entry.label) ?? string(entry.metric) ?? '이름 미상');
      cards.push({
        id,
        title: string(stages[0]?.name) ?? '단계 미상',
        status: unmet.length === 0 ? '준비됨' : `미충족 ${unmet.length}`,
        // 🔒 EXE-03의 값은 "몇 단계인가"가 아니라 "무엇이 아직 안 됐는가"다.
        body: unmetLabels.length ? `남은 항목 — ${unmetLabels.join(' · ')}` : '체크리스트 전 항목 충족',
        meta: `단계 ${stages.length} · 상태 ${string(item.status) ?? 'unknown'} · 근거 ${string(item.source_location_ref) ?? '없음'}`,
      });
    }
    return {
      metrics: [
        { label: '로드맵', value: String(cards.length) },
        { label: '미충족', value: String(unmetTotal), tone: unmetTotal > 0 ? 'warn' : 'good' },
      ],
      cards,
      sourceMode: 'SERVER_PROJECTION',
      deliveryEvidence: 'LOCAL_INTEGRATED',
      effectCapability: 'READ_ONLY_SURFACE',
      stale: false,
      warnings: ['로드맵은 준비 상태 점검용입니다. 가맹 계약·모집은 이 화면에서 실행되지 않습니다.'],
    };
  }

  if (surface === 'forecast') {
    // `/v1/ops/demand-forecasts` 는 `forecasts` 행을 그대로 돌려준다(`SELECT *`).
    // 판단 근거(신뢰도·저하 사유)는 평평한 컬럼이 아니라 `payload` jsonb 안에 있다(0018).
    if (!record(value) || prototypeData(value)) return null;
    const items = array(value.items);
    if (!items) return null;
    const cards: LiveCard[] = [];
    let degradedCount = 0;
    for (const item of items) {
      const id = string(item.id);
      const payload = record(item.payload) ? item.payload : null;
      // 🔒 payload 가 없으면 판단 근거가 통째로 없다 — 숫자만 그리지 않는다.
      if (!id || !payload) return null;
      const degraded = payload.degraded === true;
      if (degraded) degradedCount += 1;
      const reason = string(payload.reason);
      cards.push({
        id,
        title: `${string(item.horizon) ?? '기간 미상'} 수요 예측`,
        // 🔒 INT-02는 "품질이 충분할 때만 예측한다"가 전제다. 저하를 숨기면 그 전제가 깨진다.
        status: degraded ? `품질 미달${reason ? ` · ${reason}` : ''}` : '정상',
        body: `예상 ${finite(payload.expected_units) ?? '계산 불가'} · 피크 ${finite(payload.peak_units) ?? '계산 불가'}`
          + ` · 인력 ${finite(payload.staffing_headcount) ?? '계산 불가'} · 발주 ${finite(payload.order_units) ?? '계산 불가'}`,
        meta: `신뢰도 ${percent(payload.confidence)} · 출처 ${string(item.data_source) ?? string(payload.source) ?? 'unknown'}`,
      });
    }
    return {
      metrics: [
        { label: '예측', value: String(cards.length) },
        { label: '품질 미달', value: String(degradedCount), tone: degradedCount > 0 ? 'warn' : 'good' },
      ],
      cards,
      sourceMode: 'SERVER_PROJECTION',
      deliveryEvidence: 'LOCAL_INTEGRATED',
      effectCapability: 'READ_ONLY_SURFACE',
      // 이 표면의 신선도는 `payload.degraded`가 말한다 — 별도 freshness 신호는 없다.
      stale: degradedCount > 0,
      warnings: ['예측은 참고용입니다. 발주·근무 배정은 각 화면의 승인 경로를 지납니다.'],
    };
  }

  if (surface === 'monitoring') {
    // `/v1/ops/monitor` 는 다른 live 표면과 봉투가 다르다 — `{status, snapshot}` 이라
    // `common()`(= `{data, data_source_mode, ...}`)을 타지 않는다. reviews·orders와 같은 부류.
    if (!record(value) || prototypeData(value)) return null;
    const snapshot = record(value.snapshot) ? value.snapshot : null;
    if (!snapshot) return null;
    const cells = array(snapshot.cells);
    if (!cells) return null;
    const cards: LiveCard[] = [];
    for (const item of cells) {
      const storeId = string(item.store_id);
      // 🔒 매장을 식별하지 못하는 셀은 그리지 않는다 — 어느 매장 숫자인지 모르는 카드가 된다.
      if (!storeId) return null;
      const claims = finite(item.claims) ?? 0;
      cards.push({
        id: storeId,
        title: storeId,
        status: claims > 0 ? `이의 ${claims}건` : '정상',
        body: `건강도 ${percent(item.health_score)} · 이행률 ${percent(item.fulfillment_rate)} · 매출 ${krw(item.sales_krw)}`,
        meta: `자율성 ${string(snapshot.autonomy_level) ?? 'unknown'}`,
      });
    }
    const disputed = cards.filter((item) => item.status !== '정상').length;
    return {
      metrics: [
        { label: '매장', value: String(cards.length) },
        { label: '오늘 매출', value: krw(snapshot.total_sales_krw) },
        { label: '이의 제기', value: String(disputed), tone: disputed > 0 ? 'warn' : 'good' },
      ],
      cards,
      // 서버가 계산한 읽기 전용 스냅샷이다(GET 전용, 외부효과 없음). reviews와 같은 근거로 명시한다.
      sourceMode: 'SERVER_PROJECTION',
      deliveryEvidence: 'LOCAL_INTEGRATED',
      effectCapability: 'READ_ONLY_SURFACE',
      // ⚠️ 이 응답에는 신선도 신호가 없다. 없는 것을 있는 척하지 않고 false 로 둔다 —
      //    소스 신선도는 `watch_source_health`(0073) 축이고 이 표면이 읽는 값이 아니다.
      stale: false,
      warnings: ['매장 지표는 조회 전용입니다. 이 화면에서 실행되는 것은 없습니다.'],
    };
  }

  if (surface === 'orders') {
    if (!record(value) || prototypeData(value)) return null;
    const items = array(value.items);
    if (!items || (value.snapshot !== null && !record(value.snapshot))) return null;
    const cards: LiveCard[] = [];
    for (const item of items) {
      const sku = string(item.sku); const status = string(item.status);
      if (!sku || !status || typeof item.quantity !== 'number') return null;
      cards.push({
        id: sku, title: sku, status,
        body: `현재 ${item.quantity}${string(item.unit) ?? ''} · 추천 ${finite(item.recommended_quantity) ?? '계산 불가'} · ${krw(item.expected_cost_krw)}`,
        meta: stringList(item.warnings).join(' · ') || `정책 v${finite(item.policy_version) ?? '없음'}`,
      });
    }
    const stale = cards.some((item) => item.meta?.includes('inventory_stale')) ?? false;
    return {
      metrics: [
        { label: '재고 항목', value: String(cards.length) },
        { label: '차단', value: String(cards.filter((item) => item.status === 'blocked').length), tone: 'warn' },
      ],
      cards, sourceMode: string(value.data_source_mode) ?? 'unavailable',
      deliveryEvidence: string(value.delivery_evidence_level) ?? 'unavailable',
      effectCapability: string(value.effect_capability) ?? 'unavailable', stale,
      warnings: ['추천·내보내기·수동 주문 기록만 제공합니다. supplier 주문은 실행하지 않습니다.'],
    };
  }

  const parsed = common(value);
  if (!parsed) return null;
  const { data } = parsed;
  const view = (metrics: LiveMetric[], cards: LiveCard[], warnings: string[]): LiveFeatureView => ({
    metrics, cards, sourceMode: parsed.sourceMode, deliveryEvidence: parsed.delivery,
    effectCapability: parsed.effect, stale: parsed.stale, warnings,
    executionStatus: string(data.execution_status) ?? undefined,
    statusBasis: string(data.status_basis) ?? undefined,
  });

  if (surface === 'staff') {
    // `/v1/operations/daily-status` 는 표준 `FeatureEnvelopeDTO` 다 — common()/view() 그대로 탄다.
    // 계약 정본은 모바일 파서(`archive/mobile/lib/daily-operations.ts:125`)가 이미 고정하고 있다.
    const tasks = array(data.tasks);
    const businessDate = string(data.business_date);
    // 🔒 날짜 없는 체크리스트는 의미가 없다 — 어느 날 것인지 모르면 이행률이 거짓이 된다.
    if (!tasks || !businessDate) return null;
    const cards: LiveCard[] = [];
    let left = 0;
    let missingEvidence = 0;
    for (const item of tasks) {
      const id = string(item.id);
      const title = string(item.title);
      if (!id || !title) return null;
      const status = string(item.status) ?? 'unknown';
      const done = status === 'done';
      if (!done) left += 1;
      // 🔒 증빙 없는 완료를 완료로 그리면 사진 체크의 의미가 사라진다.
      const noEvidence = done && string(item.evidence_ref) === null;
      if (noEvidence) missingEvidence += 1;
      // 🔴 **직원이 읽는 화면이다.** 여기 원문을 그대로 흘리면 두 가지가 깨진다
      //    (2026-08-24 실측 — 업무 지시에 마감이 붙기 시작하면서 처음 눈에 보였다):
      //    ① `2026-08-24T14:59:00Z` 는 서울 24일 **23:59** 인데 직원은 오후 2시 59분으로
      //       읽는다. 9시간짜리 오해다.
      //    ② `todo` 는 우리 코드지 사용자의 말이 아니다.
      const label = taskStatusLabel(status);
      cards.push({
        id, title,
        status: noEvidence ? `${label} · 증빙 없음` : label,
        body: `마감 ${seoulDueLabel(string(item.due_at))}`,
        meta: businessDate,
      });
    }
    return view(
      [
        { label: '남은 업무', value: String(left), tone: left > 0 ? 'warn' : 'good' },
        { label: '증빙 없는 완료', value: String(missingEvidence), tone: missingEvidence > 0 ? 'warn' : 'good' },
        { label: '수동 점검', value: String((array(data.manual_checks) ?? []).length) },
      ],
      cards,
      ['이 화면은 오늘 업무와 증빙 상태만 보여줍니다. 근태 정정·급여는 각 화면의 승인 경로를 지납니다.'],
    );
  }

  if (surface === 'schedule') {
    if (data.external_effect_count !== 0 || data.static_prototype !== false) return null;
    const drafts = array(data.current_drafts); const shifts = array(data.confirmed_shifts); const cycles = array(data.cycles);
    if (!drafts || !shifts || !cycles) return null;
    const cards = [
      ...drafts.map((item): LiveCard => ({
        id: String(item.id), title: `근무표 초안 v${String(item.version)}`,
        body: `배치 ${Array.isArray(item.assignments) ? item.assignments.length : 0} · 미충족 ${Array.isArray(item.uncovered_slots) ? item.uncovered_slots.length : 0} · 법정 위반 ${Array.isArray(item.hard_violations) ? item.hard_violations.length : 0}건`,
        status: String(item.execution_status ?? 'approval_required'),
        meta: `입력 ${String(item.source_mode ?? 'unknown')} · 외부 실행 ${String(item.external_effect_count ?? 'unknown')}`,
      })),
      ...shifts.map((item): LiveCard => ({
        id: String(item.id), title: `확정 shift · ${String(item.staff_id)}`,
        body: `${String(item.start_at)} → ${String(item.end_at)}`,
        status: String(item.status), meta: '서버 확정 기록',
      })),
    ];
    return view([
      { label: '계획 cycle', value: String(cycles.length) },
      { label: '검토 초안', value: String(drafts.length), tone: drafts.length ? 'warn' : 'good' },
      { label: '확정 shift', value: String(shifts.length) },
    ], cards, ['초안은 A1 검토 대상이며 확정·직원 연락을 이 화면에서 자동 실행하지 않습니다.']);
  }

  if (surface === 'labor') {
    if (data.external_effect !== false || data.payment_or_filing_performed !== false) return null;
    const drafts = array(data.drafts); const blockers = stringList(data.blockers);
    // 🔒 상태의 우리말은 상류가 `completion_language` 로 준다 — 화면이 번역표를 하나 더
    //    들면 우리말이 두 곳에서 따로 자란다. 없으면 **아무것도 그리지 않는다**: 급여
    //    화면에서 상태를 모른 채 초안만 보이면 그게 확정본인지 알 길이 없다.
    const state = string(data.completion_language);
    if (!drafts || !state) return null;
    const cards = drafts.map((item): LiveCard => {
      // 🔒 `gross` 키가 **없는 것**이 검수 전 상태다(상류가 통째로 뺀다). 값이 null 로
      //    실려 오는 경우까지 같은 문장으로 접는다 — 둘 다 "금액을 말할 수 없다" 다.
      const hidden = item.gross === undefined || item.gross === null;
      const warnings = stringList(item.warnings)
        .map((code) => payrollLabel(PAYROLL_WARNING_LABEL, code));
      return {
        id: String(item.id), title: `급여 검토 초안 · ${String(item.staff_id)}`,
        body: hidden
          ? '독립 전문가 검수 전이라 금액을 공개하지 않습니다'
          : `총액 ${krw(item.gross)} · 실수령 참고 ${krw(item.net)}`,
        status: payrollLabel(PAYROLL_REVIEW_STATUS_LABEL, String(item.review_status)),
        meta: warnings.join(' · ') || '결정론 계산 검토 초안',
      };
    });
    /**
     * 이 달 인건비 **총액** (진단 A12 · S11).
     *
     * 🔴 카드는 직원별 금액을 이미 그리는데 *"다 합치면 얼마인가"* 에는 아무도 답하지
     *    않았다. 그것이 점주가 이 화면에 오는 이유이고, 지표 줄이 세던 것은 **개수**뿐이었다.
     *
     * 🔒 **한 명이라도 가려져 있으면 합계를 내지 않는다.** 보이는 것만 더한 수는 총액이
     *    아니라 부분합인데 화면에서는 똑같이 생겼다 — 그리고 그 차이는 사장님이 자금을
     *    잡을 때 드러난다. 검수 게이트가 금액을 가리는 이유(`amounts_exposable`)를
     *    합계가 우회하면 게이트를 우회하는 것과 같다.
     */
    const grossValues = drafts.map((item) => item.gross);
    const allExposed = grossValues.every(
      (value) => typeof value === 'number' && Number.isFinite(value),
    );
    const total = allExposed
      ? krw((grossValues as number[]).reduce((sum, value) => sum + value, 0))
      : '검수 전 비공개';
    return view([
      { label: '상태', value: state },
      // ⚠️ 초안이 0건일 때는 `0원` 이 아니라 **아직 계산하지 않음**이다. 둘을 같은
      //    문자열로 말하면 "인건비가 0원인 달"과 "아직 안 돌린 달"이 구별되지 않는다.
      { label: '인건비 총액', value: drafts.length === 0 ? '아직 계산 전' : total },
      { label: '검토 초안', value: String(drafts.length) },
      { label: '차단 사유', value: String(blockers.length), tone: blockers.length ? 'warn' : 'good' },
    ], cards, [
      ...blockers.map((code) => payrollLabel(PAYROLL_BLOCKER_LABEL, code)),
      // 🔴 상류는 "무엇을 하면 열리는지" 를 `available_actions` 로 계속 보내 왔는데 화면이
      //    한 번도 읽지 않았다. 막혔다는 말만 있고 푸는 방법이 없으면 기다리는 것 말고
      //    할 수 있는 일이 없다.
      ...stringList(parsed.root.available_actions)
        .map((code) => payrollLabel(PAYROLL_ACTION_LABEL, code)),
      '지급·신고·법률 확정은 수행하지 않습니다.',
    ]);
  }

  if (surface === 'margin') {
    if (data.external_effect_count !== 0) return null;
    const lines = array(data.lines); if (!lines) return null;
    const cards: LiveCard[] = [];
    for (const item of lines) {
      if (!string(item.menu_id) || !string(item.name) || !string(item.zone)) return null;
      cards.push({
        id: String(item.menu_id), title: String(item.name), status: String(item.zone),
        body: `판매 ${String(item.units_sold)} · 직접 원재료비 ${krw(item.direct_ingredient_cost_krw)} · 마진 ${krw(item.direct_cost_margin_krw)}`,
        meta: `상품 직접원가 마진율 ${percent(item.direct_cost_margin_rate)} · ${String(item.cost_basis_kind)}`,
      });
    }
    return view([
      { label: String(data.metric_label), value: krw(data.total_direct_cost_margin_krw) },
      { label: '직접원가 마진율', value: percent(data.direct_cost_margin_rate) },
      { label: '입력 완전성', value: percent(data.input_completeness_ratio), tone: parsed.stale ? 'warn' : 'good' },
    ], cards, [...stringList(data.accuracy_warnings), ...stringList(data.forbidden_claims)]);
  }

  if (surface === 'grants') {
    if (data.external_effect_count !== 0 || data.preparation_boundary !== 'draft_only_no_external_submission') return null;
    const items = array(data.items); if (!items) return null;
    const cards: LiveCard[] = [];
    for (const item of items) {
      const id = string(item.opportunity_id); const title = string(item.title); const status = string(item.eligibility_status);
      if (!id || !title || !status || typeof item.draft_allowed !== 'boolean') return null;
      cards.push({
        id, title, status: item.is_stale === true ? `${status} · stale` : status,
        body: `마감 ${String(item.deadline ?? '미확인')} · 신뢰도 ${percent(item.confidence)} · 준비 ${item.draft_allowed ? '가능' : '차단'}`,
        meta: [...stringList(item.unknown_rules), ...stringList(item.draft_block_reasons)].join(' · ') || String(item.source),
      });
    }
    return view([
      { label: '매칭', value: String(cards.length) },
      { label: '마감 임박', value: String(items.filter((item) => item.urgent === true).length), tone: 'warn' },
      { label: '준비 가능', value: String(items.filter((item) => item.draft_allowed === true).length) },
    ], cards, [...stringList(data.missing_profile_facts), ...stringList(data.forbidden_claims), '외부 포털 제출 기능은 제공하지 않습니다.']);
  }

  if (surface === 'campaigns') {
    if (data.external_effect_count !== 0 || data.causal_claim_allowed !== false) return null;
    const outcome = string(data.outcome); const id = string(data.id); if (!outcome || !id) return null;
    const reasons = stringList(data.reasons); const limitations = stringList(data.limitations);
    const stale = parsed.stale || (record(data.source_freshness) && Object.values(data.source_freshness).some((item) => record(item) && item.is_stale === true));
    return {
      ...view([
        { label: '기회 판정', value: outcome, tone: outcome === 'do_not_campaign' ? 'risk' : outcome === 'recommend_campaign' ? 'good' : 'warn' },
        { label: '신뢰도', value: percent(data.confidence) },
        { label: '외부 실행', value: '0' },
      ], [{ id, title: outcome, status: 'preview only', body: reasons.join(' · ') || '판정 근거 없음', meta: `후보 시간 ${String(data.candidate_window)}` }], [...limitations, '수동 관찰은 인과 효과 또는 provider receipt가 아닙니다.']),
      stale,
    };
  }

  return null;
}

export function parseDossier(value: unknown): DossierView | null {
  const parsed = common(value); if (!parsed) return null;
  const data = parsed.data;
  const questions = array(data.questions); const artifacts = array(data.artifacts);
  if (
    !string(data.case_id) || !string(data.state) || !Number.isInteger(data.version)
    || typeof data.source_changed !== 'boolean' || typeof data.deadline_passed !== 'boolean'
    || !questions || !artifacts || data.submission_capability !== 'USER_MANUAL_ONLY'
    || data.external_effect_count !== 0
  ) return null;
  return {
    caseId: String(data.case_id), state: String(data.state), version: Number(data.version),
    sourceChanged: data.source_changed, deadlinePassed: data.deadline_passed,
    questions: questions.map((item) => ({ field: String(item.field), answered: item.answered === true, reasonRef: String(item.reason_ref) })),
    artifacts: artifacts.map((item) => ({
      version: Number(item.version), contentRef: String(item.content_ref),
      citations: Array.isArray(item.citations) ? item.citations.length : 0,
      conflicts: Array.isArray(item.conflict_refs) ? item.conflict_refs.length : 0,
    })),
    manualSubmission: record(data.manual_submission), submissionCapability: 'USER_MANUAL_ONLY', externalEffectCount: 0,
  };
}
