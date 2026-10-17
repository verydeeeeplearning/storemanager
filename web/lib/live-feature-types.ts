import {
  PAYROLL_ACTION_LABEL,
  PAYROLL_BLOCKER_LABEL,
  PAYROLL_REVIEW_STATUS_LABEL,
  PAYROLL_WARNING_LABEL,
  payrollLabel,
} from './payroll-labels';
import { displayDateTime, displayTime } from './display-date';
import { completionNote as taskCompletionNote, taskStatusLabel } from './staff-tasks';
import { locationFreshnessView } from './location-freshness';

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

/** 완료 기록 한 줄 (P71-F022). 문장 규칙은 `staff-tasks.ts` 의 `completionNote` 가 정본이다. */
function completionNote(item: Record<string, unknown>, done: boolean): string {
  if (!done) return '';
  const note = taskCompletionNote({
    completedBy: string(item.completed_by),
    completedAt: string(item.completed_at),
    assigneeId: string(item.assignee_id),
  });
  return note ? ` · ${note}` : '';
}

export type LiveSurfaceKey =
  | 'labor' | 'monitoring' | 'forecast' | 'franchise' | 'social' | 'location' | 'staff';

/**
 * `LiveFeatureSurface` 가 **스스로 조회할 수 있는** 화면 — `LiveSurfaceKey` 의 진부분집합.
 *
 * 🔒 **두 집합이 다른 것은 결함이 아니다.** `staff` 는 `StaffToday` 가 직접
 *    `parseLiveFeature` 를 부른다 — 파서는 있지만 범용 조회 화면이 맡지 않는다.
 *    (`store-onboarding` 도 같은 모양이었으나 2026-10-07 PLAN_70 GS-1 에서 걷어냈다.
 *    `/onboarding` 은 `onboarding-status.ts` 의 `parseOnboardingStatus` 를 쓴다.) 처음엔 이 차이를 표류로 읽었는데, **소비자를 확인하니 의도였다**
 *    (`[[grep-shaped-conclusions]]`: 두 목록이 다르다는 사실만으로는 어느 쪽이 틀렸는지
 *    말할 수 없다).
 *
 * ⚠️ 2026-10-07 (PLAN_70 Phase 2 GS-3): 12개 중 `schedule`·`margin`·`grants`·`orders`·`reviews`·
 *    `campaigns` 여섯은 새 셸에 같은 일을 하는 화면이 있어 걷어냈다(`/ops/schedule`·`/store/margin`·
 *    `/store/grants`·`/store/inventory`·`/store/inquiries`·`/store/campaigns`). 여섯이 남았다.
 *
 * 🔴 그전까지 이 12개가 `[surface]/page.tsx` 안에 **손으로 적힌 배열**로만 있었다. 목록이
 *    둘이면 다음 화면을 더할 때 한쪽만 고쳐지고 둘 다 맞아 보인다 — 이제 여기가 정본이고
 *    `endpoint()` 의 매핑이 타입으로 전수성을 강제한다.
 */
export const LIVE_FEATURE_FETCHABLE = [
  'labor', 'monitoring', 'forecast', 'franchise', 'social', 'location',
] as const satisfies readonly LiveSurfaceKey[];

export type LiveFetchableSurface = (typeof LIVE_FEATURE_FETCHABLE)[number];

export type LiveMetric = { label: string; value: string; tone?: 'good' | 'warn' | 'risk' };
/**
 * `taskStatus` 는 staff 표면에서만 채운다. `status` 는 우리말 라벨이라 버튼 판단에 쓰지 않는다
 * (P71-F022).
 */
export type LiveCard = {
  id: string; title: string; body: string; status: string; meta?: string; taskStatus?: string;
};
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

function count(value: unknown, unit: string): string {
  return typeof value === 'number' && Number.isFinite(value)
    ? `${new Intl.NumberFormat('ko-KR').format(value)}${unit}`
    : '정보 없음';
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

const MONITOR_METRIC_LABEL: Record<string, string> = {
  fulfillment_rate: '이행률',
  sales_krw: '매출',
  claims: '이의 건수',
};

function monitorPeriodLabel(period: unknown): string {
  if (!record(period)) return '자료 없음';
  const start = string(period.start);
  const end = string(period.end);
  if (!start || !end) return '자료 없음';
  return start === end ? start : `${start} ~ ${end}`;
}

export function parseLiveFeature(surface: LiveSurfaceKey, value: unknown): LiveFeatureView | null {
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
    let staleCount = 0;
    let undatedCount = 0;
    for (const item of items) {
      const id = string(item.id);
      const address = string(item.address);
      const payload = record(item.payload) ? item.payload : null;
      // 🔒 주소만 있고 근거가 없으면 브리프가 아니다.
      if (!id || !address || !payload) return null;
      if (item.external_effect !== false) return null;
      // 🔒 이 목록은 시나리오가 아니라 **입지 브리프**(입력한 자료의 합산)다. 매출·영업이익은
      //    시나리오 응답에만 있으므로 여기서 읽지 않는다.
      const freshness = locationFreshnessView(item);
      if (freshness.tone === 'stale') staleCount += 1;
      if (freshness.tone === 'undated' || freshness.tone === 'unknown') undatedCount += 1;
      const limitation = string(payload.limitation);
      cards.push({
        id, title: address,
        status: freshness.status,
        body: `경쟁 점포 ${count(payload.competitor_count, '곳')} · 일 유동인구 ${count(payload.footfall_per_day, '명')}`
          + ` · 가구 ${count(payload.households, '가구')} · 월 평균 임대료 ${krw(payload.avg_rent_krw)}`,
        meta: [
          freshness.asOfLine,
          freshness.sourcesLine ? `출처 ${freshness.sourcesLine}` : '출처 없음',
          limitation,
        ].filter((part): part is string => Boolean(part)).join(' · '),
      });
    }
    const warnings = ['입지 브리프는 비교용 추정입니다. 계약·중개는 이 화면에서 실행되지 않습니다.'];
    if (staleCount > 0) {
      warnings.push(`오래된 자료 ${staleCount}건이 있습니다. 현재 상권과 다를 수 있으므로 자료를 새로 확인해 주세요.`);
    }
    if (undatedCount > 0) {
      warnings.push(`기준일을 알 수 없는 자료 ${undatedCount}건이 있습니다. 언제 조사한 값인지 확인하기 전에는 현재 값으로 읽지 마세요.`);
    }
    return {
      metrics: [
        { label: '브리프', value: String(cards.length) },
        { label: '오래된 자료', value: String(staleCount), tone: staleCount > 0 ? 'warn' : 'good' },
        { label: '기준일 없음', value: String(undatedCount), tone: undatedCount > 0 ? 'warn' : 'good' },
      ],
      cards,
      sourceMode: 'SERVER_PROJECTION',
      deliveryEvidence: 'LOCAL_INTEGRATED',
      effectCapability: 'READ_ONLY_SURFACE',
      stale: false,
      warnings,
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
    let disputed = 0;
    let withoutData = 0;
    for (const item of cells) {
      const storeId = string(item.store_id);
      // 🔒 매장을 식별하지 못하는 셀은 그리지 않는다 — 어느 매장 숫자인지 모르는 카드가 된다.
      if (!storeId) return null;
      const meta = `자율성 ${string(snapshot.autonomy_level) ?? 'unknown'}`;
      // 🔒 서버가 `comparable: false` 로 보낸 매장은 그 기간에 자료가 없거나 일부만 있다.
      //    0%·0원·'정상' 으로 그리면 "문제없다"로 읽힌다. 옛 응답에는 이 필드가 없으므로
      //    `false` 일 때만 비교 불가로 읽는다.
      if (item.comparable === false) {
        withoutData += 1;
        const missing = stringList(item.missing_metrics).map((metric) => MONITOR_METRIC_LABEL[metric] ?? metric);
        const known: string[] = [];
        if (finite(item.fulfillment_rate) !== null) known.push(`이행률 ${percent(item.fulfillment_rate)}`);
        if (finite(item.sales_krw) !== null) known.push(`매출 ${krw(item.sales_krw)}`);
        if (finite(item.claims) !== null) known.push(`이의 ${finite(item.claims)}건`);
        const absent = `없는 자료: ${missing.length > 0 ? missing.join(', ') : '확인 불가'}`;
        cards.push({
          id: storeId,
          title: storeId,
          status: string(item.data_state) === 'partial' ? '일부 자료 없음' : '자료 없음',
          body: known.length > 0 ? `${known.join(' · ')} · ${absent}` : absent,
          meta,
        });
        continue;
      }
      const claims = finite(item.claims) ?? 0;
      if (claims > 0) disputed += 1;
      cards.push({
        id: storeId,
        title: storeId,
        status: claims > 0 ? `이의 ${claims}건` : '정상',
        body: `건강도 ${percent(item.health_score)} · 이행률 ${percent(item.fulfillment_rate)} · 매출 ${krw(item.sales_krw)}`,
        meta,
      });
    }
    // 기간 필드가 있는 응답은 모든 매장을 한 기간으로 비교한 결과다. 옛 응답은 기존 표시를 지킨다.
    const fixedPeriod = 'period' in snapshot;
    const totalMetric: LiveMetric = !fixedPeriod
      ? { label: '오늘 매출', value: krw(snapshot.total_sales_krw) }
      : {
          label: '기간 매출',
          value: finite(snapshot.total_sales_krw) === null && withoutData === cards.length
            ? '비교할 매장 없음'
            : krw(snapshot.total_sales_krw),
        };
    return {
      metrics: [
        { label: '매장', value: String(cards.length) },
        ...(fixedPeriod ? [{ label: '기준 기간', value: monitorPeriodLabel(snapshot.period) }] : []),
        totalMetric,
        ...(fixedPeriod
          ? [{ label: '자료 없음 매장', value: String(withoutData), tone: withoutData > 0 ? 'warn' as const : 'good' as const }]
          : []),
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
        body: `마감 ${seoulDueLabel(string(item.due_at))}${completionNote(item, done)}`,
        meta: businessDate,
        taskStatus: status,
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

  return null;
}
