/**
 * 기능 5+ 상세 화면의 **정규화 뷰** (PLAN_49 M4).
 *
 * 여섯 기능의 응답 봉투가 서로 다르다(2026-08-17 실측): `{data:{…}}` · `{items:[…]}` ·
 * `{status,…,items}`. 화면마다 각자 풀면 여섯 벌의 방어 코드가 생기고, 그중 하나는 반드시
 * "없음"과 "못 읽음"을 섞는다. 그래서 **하나의 모양**으로 모은다.
 *
 * 🔴 **셋을 절대 섞지 않는다** — 처방이 다르기 때문이다:
 *
 * | 상태 | 뜻 | 사용자가 할 일 |
 * |---|---|---|
 * | `ready` | 계산·조회됨 | 읽는다 |
 * | `insufficient` | 백엔드가 **근거 부족으로 판단을 거부**함 | **무엇이 없는지** 채운다 |
 * | `empty` | 근거는 충분한데 대상이 0건 | 기다린다 |
 *
 * 🔒 `insufficient` 를 `empty` 로 접으면 *"아직 아무것도 없네"* 로 읽히고, 점주는 영원히
 *    기다린다 — 실제로는 **입력을 채워야** 열린다. 반대로 `empty` 를 `insufficient` 로
 *    접으면 멀쩡한 상태를 결함으로 오해한다.
 *
 * 🔒 **F05 는 숫자가 없을 때 0 을 그리지 않는다.** 백엔드가 `calculation_status:'blocked'` 로
 *    거부한 마진을 화면이 `0원` 으로 그리면, 그건 계산 실패가 아니라 **틀린 계산**이 된다.
 */

import { displayDate, displayDateTime } from './display-date';
import { inventorySupplyTimingLines } from './inventory-supply-timing';
import { REFERENCE_ONLY_TEXT, mixedUnitSummary, type MixedUnits } from '@/lib/campaign-plan';
import { EFFECT_LABEL } from '@/lib/case-labels';
import type {
  MarginAnalysisContext,
  MarginContribution,
  MarginLine,
  MarginVariableCostParts,
} from '@/lib/margin-analysis';
import {
  audienceExclusionLabel,
  campaignLimitationLabel,
  campaignOutcomeHeadline,
  campaignReasonLabel,
  excludedCostLabel,
  formulaInputLabel,
  grantBlockReasonLabel,
  grantEligibilityLabel,
  inventoryWarningLabel,
  marginFieldLabel,
  marginWarningLabel,
  campaignWindowLabel,
  marginZoneLabel,
  roundingReasonLabel,
  storeFactLabel,
  totalsScopeLabel,
} from '@/lib/feature-vocab';

export type FeatureStatus = 'ready' | 'insufficient' | 'empty';

/**
 * 항목 배지의 **뜻**. 색이 아니라 의미를 싣는다.
 *
 * 🔴 **배지가 전부 초록 "완료" 였다** (2026-08-21 실측). `FeatureViewPanel` 이 모든 행에
 *    `state-badge--done` 을 박아, "요건 미충족"·"판단 불가"·"발송 금지 시간대" 까지
 *    **초록으로** 떴다. 글자는 맞는데 색이 정반대를 말하니, 훑어보는 사람은 색을 믿는다.
 *
 * 🔒 화면 컴포넌트가 문구를 보고 색을 추측하지 않는다 — 문구는 바뀌지만 뜻은 파서가 안다.
 */
export type ItemTone = 'done' | 'blocked' | 'waiting' | 'neutral';

export type FeatureViewItem = {
  /**
   * React 키이자 상세로 가는 길의 재료.
   *
   * 🔴 예전에는 **제목을 키로** 쓸 수밖에 없었다. F08·F09 목록은 제목이
   *    종류 라벨(*"문의"*)이라, 같은 종류 두 건이 오면 **키가 중복**된다.
   */
  id: string;
  title: string;
  detail: string;
  tone: ItemTone;
  /** 제목만으로 구별되지 않는 행을 가르는 보조선(접수 시각 등). */
  meta?: string;
  /** 있으면 행 전체가 상세로 가는 링크가 된다. */
  href?: string;
  /**
   * 행 아래에 붙는 **근거 줄** (PLAN_54 C8 Phase 2).
   *
   * 🔴 숫자를 내는 화면은 *"왜 그 숫자인가"* 를 같이 실어야 한다. 이 제품은 발주를
   *    대신 넣지 않고 **제안**만 하므로, 근거가 없으면 점주는 그 숫자를 받아들일지
   *    판단할 방법이 없다 — 근거 없는 제안은 명령과 구별되지 않는다.
   */
  lines?: readonly { readonly label: string; readonly value: string }[];
  /**
   * 표의 **수치 열** (PLAN_55 Phase C6).
   *
   * 🔴 **종전에는 `detail` 한 문자열에 뭉쳐 있었다** — 마진은 `정상 · 302,400원 · 68.6%`
   *    였고, 그러면 매출도 마진율도 **세로로 비교되지 않는다.** 12개 메뉴 중 어느 것이
   *    나쁜지 눈으로 못 고르는 것이 마진 화면을 여는 이유를 무력화한다.
   *    조립 지점에서는 셋이 이미 **따로 있는 변수**였다 — 합치는 쪽이 손해였다.
   *
   * 🔒 **목록 안에서 라벨이 일정해야 열이 된다.** 항목마다 다른 라벨을 실으면 열이
   *    성립하지 않는다 — 그때 화면은 열을 만들지 않고 `detail` 배지로 떨어진다.
   */
  metrics?: readonly { readonly label: string; readonly value: string }[];
  /**
   * **레포 밖으로** 나가는 출처 링크 (PLAN_54 C9 Phase 3).
   *
   * 🔴 `href` 와 다르다. `href` 는 우리 화면의 상세로 가는 길이고, 이것은 점주가
   *    **직접 접수하러 가야 하는 곳**이다. 지원사업 목록은 *"접수는 직접 하셔야
   *    합니다"* 라고 말하면서 **어디로 가야 하는지는 말하지 않고 있었다** — 그 문장은
   *    갈 곳이 없으면 안내가 아니라 떠넘기기다.
   */
  sourceLink?: { readonly label: string; readonly href: string };
};

/**
 * F10 발송안을 열지 말지 정하는 재료 (PLAN_54 C7 Phase 7).
 *
 * 🔒 사람 말과 따로 싣는다 — 백엔드는 `recommend_campaign` 기회에서만 발송안을 받고,
 *    그 판단을 헤드라인 문구로 하면 문구를 다듬는 순간 문이 열리거나 닫힌다.
 */
export type CampaignPlanContext = {
  readonly opportunityId: string | null;
  readonly recommended: boolean;
  /**
   * 재고 단위가 섞여 점주 확인이 필요한 기회에만 있다 (P71-F040b).
   * 🔒 정책 단위와 어긋난 줄이 있거나 구성 지문이 없는 기회에는 싣지 않는다 — 그런
   *    기회는 확인으로 열 수 없다.
   */
  readonly mixedUnits?: MixedUnits;
};

/**
 * F07 발주 정책 폼에 필요한 재료 (PLAN_54 C8 Phase 4).
 *
 * 🔴 **`policyVersion` 을 화면이 지어내면 두 번째 저장부터 전부 409 다.** 서버는
 *    `current_version != expected_version` 이면 충돌로 보고, BFF 는 그것을
 *    *"다른 사람이 먼저 바꿨습니다"* 로 접는다 — 아무도 안 바꿨는데.
 * 🔒 `unit` 도 같이 싣는다. 정책 단위가 재고 단위와 다르면 서버가 환산을 거부하고
 *    (`unit_conversion_unavailable`) 그 품목은 정책이 있는데도 판단 불가가 된다.
 */
export type InventoryEntryContext = {
  readonly ledgerRevision?: number;
  readonly items: readonly {
    readonly sku: string;
    readonly unit: string;
    /** 지금 저장된 정책의 버전. **없으면 `0`** — 그것이 첫 등록의 `expectedVersion` 이다. */
    readonly policyVersion: number;
  }[];
};

/**
 * 화면 위쪽의 라벨·값 한 줄.
 *
 * 🔴 **정본 W-MARGIN 은 매출·원가·마진을 타일로 먼저 보여 준다.** 우리는 그 넷을
 *    본문 문단으로 줄줄이 늘어놓아 **훑어지지 않았다** — 점주가 화면을 열고 3초 안에
 *    읽는 것이 정확히 그 넷인데, 그것이 *"제외된 비용"* 설명과 같은 무게로 놓여 있었다.
 *
 * 🔒 **무엇이 지표인지는 파서가 안다.** 같은 배열에 *"다른 매장 2곳의 중앙값 67.3%보다
 *    4.2%p 낮습니다"* 같은 문장이 섞여 있어서, 화면이 길이나 정규식으로 추측하면 언젠가
 *    문장이 타일에 들어가 줄바꿈으로 무너진다. 그 무너짐은 jsdom 유닛이 못 잡는다.
 */
export type FeatureViewNote = {
  label: string;
  value: string;
  /** 지표 타일로 그린다. **짧은 값(금액·비율·개수)에만** 붙인다. */
  tile?: boolean;
};

export type FeatureView = {
  status: FeatureStatus;
  /** 한 줄 요약 — 상태를 사람 말로. */
  headline: string;
  /** `insufficient` 일 때 **무엇이 없는지**. 비어 있으면 안 된다. */
  reasons: string[];
  /** 이 숫자가 무엇인지 오해하지 않게 하는 정의·범위 설명. */
  notes: FeatureViewNote[];
  items: FeatureViewItem[];
  /** F10 에만 있다. 다른 화면은 `undefined`. */
  plan?: CampaignPlanContext;
  /** F07 에만 있다 (PLAN_54 C8 Phase 4). */
  inventory?: InventoryEntryContext;
  /**
   * F05 에만 있다 (PLAN_56 Phase 2).
   *
   * 🔴 줄마다 오는 13필드 중 **4개만** 읽고 있었다. 나머지 여덟(판매량·판매가·단가·
   *    매출·재료비·원가근거·원가참조·매출참조)이 화면 앞까지 와서 버려져, *"원가도
   *    쪼갤 수 있잖아"* 에 답할 재료가 **이미 있는데** 없어 보였다.
   */
  margin?: MarginAnalysisContext;
};

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function strings(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((item): item is string => typeof item === 'string') : [];
}

function nonEmpty(value: unknown): string | null {
  return typeof value === 'string' && value !== '' ? value : null;
}

function won(value: unknown): string | null {
  return typeof value === 'number' ? `${Math.round(value).toLocaleString('ko-KR')}원` : null;
}

/**
 * 메뉴 줄의 뜻 → 배지 색.
 *
 * 🔒 **적자를 초록으로 그리지 않는다.** 종전에는 모든 줄이 `state-badge--done` 이라
 *    적자 메뉴가 정상 메뉴와 **같은 색**이었다 — 목록을 훑는 사람은 색을 믿는다.
 */
function marginLineTone(zone: string | null, hasAmount: boolean): ItemTone {
  if (!hasAmount) return 'blocked';
  if (zone === 'loss') return 'blocked';
  if (zone === 'thin') return 'waiting';
  if (zone === 'healthy') return 'done';
  // 모르는 구역은 초록으로 넘기지 않는다 — 검증되지 않은 값을 "정상"으로 말하게 된다.
  return 'neutral';
}

/** F05 마진 — 데모 `W-MARGIN`. M2 Exit *"마진 열람 완주"* 가 도달하는 화면이다. */
/** 백엔드 줄 -> 해석 층이 쓰는 숫자. 하나라도 숫자가 아니면 그 줄은 뺀다. */
function marginAnalysisLine(value: unknown): MarginLine | null {
  const row = record(value);
  if (!row || typeof row.name !== 'string') return null;
  const nums = {
    unitsSold: row.units_sold,
    sellPrice: row.sell_price_krw,
    unitCost: row.direct_ingredient_cost_per_unit_krw,
    sales: row.sales_krw,
    ingredientCost: row.direct_ingredient_cost_krw,
    margin: row.direct_cost_margin_krw,
    rate: row.direct_cost_margin_rate,
  };
  /*
    🔒 **한 필드라도 없으면 그 줄을 해석에 넣지 않는다.** 0 으로 채우면 도넛에
       "재료비 0원" 짜리 조각이 생기고, 사분면에서는 그 메뉴가 원점에 눌러앉는다 —
       둘 다 **없는 사실을 그린 그림**이다. 표에는 그대로 남는다(그쪽은 "금액 없음"
       이라고 말할 수 있다).
  */
  if (Object.values(nums).some((num) => typeof num !== 'number' || !Number.isFinite(num))) {
    return null;
  }
  const zone = row.zone;
  if (zone !== 'loss' && zone !== 'thin' && zone !== 'healthy') return null;
  return {
    id: typeof row.menu_id === 'string' ? row.menu_id : row.name,
    name: row.name,
    zone,
    costBasis: typeof row.cost_basis_kind === 'string' ? row.cost_basis_kind : 'unknown',
    costRef: typeof row.cost_input_ref === 'string' ? row.cost_input_ref : '',
    salesRefs: strings(row.sales_input_refs),
    /*
      🔴 **이 넷은 위 여덟과 다른 규칙을 쓴다.** 없으면 `null` 이고, 그래도 줄은
         살아 남는다 — 마진은 재료비만으로도 옳은 숫자이기 때문이다. 여기를 `nums`
         에 넣었다면 변동비를 안 넣은 매장의 표가 통째로 사라졌을 것이다.
    */
    variableCost: nullableNum(row.variable_cost_krw),
    variableCostBreakdown: variableCostParts(row.variable_cost_breakdown),
    contribution: nullableNum(row.contribution_margin_krw),
    contributionRate: nullableNum(row.contribution_margin_rate),
    ...(nums as { [K in keyof typeof nums]: number }),
  };
}

/** 🔒 숫자가 아니면 `null`. 0 으로 접지 않는다 — 0 은 *"쟀더니 0"* 이라는 뜻이다. */
function nullableNum(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}

/** ⚠️ 세 항목이 다 숫자여야 조각을 그린다 — 하나만 없어도 합이 안 맞는 그림이 된다. */
function variableCostParts(value: unknown): MarginVariableCostParts | null {
  const row = record(value);
  if (!row) return null;
  const packaging = nullableNum(row.packaging_krw);
  const supplies = nullableNum(row.supplies_krw);
  const other = nullableNum(row.other_krw);
  if (packaging === null || supplies === null || other === null) return null;
  return { packaging, supplies, other };
}

/**
 * 공헌이익 구획. 🔴 **백엔드가 안 보냈으면 `null`** — 웹이 대신 계산하지 않는다.
 *
 * 🔒 같은 이름의 숫자가 화면마다 달라지는 것을 막는 규칙이다(PLAN_56 §2.1).
 */
function marginContribution(value: unknown): MarginContribution | null {
  const row = record(value);
  if (!row) return null;
  const total = nullableNum(row.total_contribution_margin_krw);
  const variableCost = nullableNum(row.total_variable_cost_krw);
  const covered = nullableNum(row.covered_menu_count);
  const totalMenus = nullableNum(row.total_menu_count);
  if (total === null || variableCost === null || covered === null || totalMenus === null) {
    return null;
  }
  return {
    total,
    rate: nullableNum(row.contribution_margin_rate),
    variableCost,
    coveredMenuCount: covered,
    totalMenuCount: totalMenus,
    breakEven: marginBreakEven(row.break_even),
  };
}

/** 🔒 고정비를 안 적었으면 `null` — 0원으로 그리면 *"이미 흑자"* 라는 거짓이 된다. */
function marginBreakEven(value: unknown): MarginContribution['breakEven'] {
  const row = record(value);
  if (!row) return null;
  const monthlyFixedCost = nullableNum(row.monthly_fixed_cost_krw);
  const monthlySales = nullableNum(row.monthly_break_even_sales_krw);
  if (monthlyFixedCost === null || monthlySales === null) return null;
  return {
    monthlyFixedCost,
    monthlySales,
    dailySales: nullableNum(row.daily_break_even_sales_krw),
    operatingDays: nullableNum(row.operating_days_per_month),
  };
}

/** 🔒 계산이 막힌 상태에서는 부르지 않는다 - 근거 없는 그림이 된다. */
function marginContext(
  data: Record<string, unknown>,
  lines: unknown[],
  baseline: Record<string, unknown> | null,
): MarginAnalysisContext {
  const num = (value: unknown): number | null =>
    typeof value === 'number' && Number.isFinite(value) ? value : null;
  const peerRate = baseline ? num(baseline.direct_cost_margin_rate) : null;
  const peerDelta = baseline ? num(baseline.delta_pp) : null;
  const peerCount = baseline ? num(baseline.store_count) : null;
  return {
    lines: lines.flatMap((line) => marginAnalysisLine(line) ?? []),
    totals: {
      sales: num(data.total_sales_krw),
      ingredientCost: num(data.total_direct_ingredient_cost_krw),
      margin: num(data.total_direct_cost_margin_krw),
      rate: num(data.direct_cost_margin_rate),
    },
    peer:
      peerRate !== null && peerDelta !== null && peerCount !== null
        ? { rate: peerRate, deltaPp: peerDelta, storeCount: peerCount }
        : null,
    contribution: marginContribution(data.contribution),
  };
}

/**
 * 개수는 통화가 아니다 — `원` 을 붙이면 판매량이 금액으로 읽힌다.
 *
 * ⚠️ 이름이 `count` 가 아니다. 이 파일에는 이미 `count(value, unit)` 가 있고,
 *    같은 이름을 또 선언하면 **모듈이 통째로 로드에 실패**한다(실측: 75건이 0건이 됐다).
 *    게다가 여러 파일을 한 번에 돌리면 그 0 이 합계에 안 보인다.
 */
function units(value: unknown): string {
  return typeof value === 'number' && Number.isFinite(value)
    ? `${value.toLocaleString('ko-KR')}개`
    : '—';
}

export function parseMarginView(payload: unknown): FeatureView | null {
  const data = record(record(payload)?.data);
  if (!data) return null;

  const notes: FeatureViewNote[] = [];
  if (typeof data.metric_label === 'string') notes.push({ label: '지표', value: data.metric_label });
  // 🔒 **뺀 비용을 반드시 보여준다.** 인건비·임대료가 빠진 값을 "마진"으로만 읽으면
  //    점주는 실제보다 남는다고 오해한다.
  const excluded = strings(data.excluded_costs);
  if (excluded.length > 0) {
    notes.push({ label: '제외된 비용', value: excluded.map(excludedCostLabel).join(' · ') });
  }

  // 🔴 **`'calculated'` 는 백엔드가 한 번도 내보내지 않는 값이었다** (2026-08-21 실측).
  //    계약은 `complete | partial | blocked`(`finance.py:119`) 인데 여기서 `'calculated'`
  //    와 비교하고 있었다 — 즉 `blocked` 가 **항상 참**이라, 매출·원가를 아무리 넣어도
  //    이 화면은 영원히 *"아직 마진을 계산할 수 없습니다"* 였다.
  //    하필 이 화면이 "가입 → 등록 → 마진 열람 완주"의 종착지다.
  //
  // 🔒 **틀린 값이 조용히 통과하지 않게** 렌더 가능한 상태를 허용목록으로 적는다.
  //    `!== 'blocked'` 로 쓰면 계약에 새 상태가 생겼을 때 그것이 자동으로 "렌더 가능"이
  //    되어, 검증되지 않은 숫자를 화면에 올린다. 모르는 값은 막는 쪽이 맞다.
  const RENDERABLE = ['complete', 'partial'];
  const blocked = !RENDERABLE.includes(String(data.calculation_status));
  if (blocked) {
    return {
      status: 'insufficient',
      headline: '아직 마진을 계산할 수 없습니다.',
      reasons: strings(data.missing_fields).map(marginFieldLabel),
      notes,
      items: [],
    };
  }

  /*
   * 🔴 **백엔드가 낸 값을 화면이 버리고 있었다** (PLAN_54 C2 Phase 1 · 진단 §4-④).
   *    계약에는 있는데 파서가 읽지 않던 것들:
   *
   *      total_sales_krw                    ← "매출 분석"이라 부르면서 **매출 금액이 없었다**
   *      total_direct_ingredient_cost_krw   ← 얼마를 써서 남긴 값인지 알 수 없었다
   *      accuracy_warnings                  ← "이 숫자 언제 것이냐"에 못 답했다
   *      input_quality_score                ← 자료가 얼마나 갖춰졌는지
   *      totals_scope                       ← 합계가 **일부만** 덮는지
   *      lines[].zone                       ← **어느 메뉴가 적자인가** (마진 화면을 여는 이유)
   *
   * 🔒 계산은 이미 끝나 있었다. 화면이 백엔드보다 얇았을 뿐이다.
   */
  const total = won(data.total_direct_cost_margin_krw);
  const rate =
    typeof data.direct_cost_margin_rate === 'number'
      ? `${(data.direct_cost_margin_rate * 100).toFixed(1)}%`
      : null;
  if (total) notes.unshift({ label: '직접원가 기준 마진', value: rate ? `${total} (${rate})` : total, tile: true });

  /*
   * 🔴 **"표준 67.3%" 가 화면에 없었다** (PLAN_54 C2 Phase 2). 브리핑 카드는
   *    *"마진이 표준 대비 4.2%p 낮습니다"* 라고 말하는데 그 표준이 이 화면에 없어서,
   *    대표가 *"표준은 어디 나오나요"* 라고 물으면 **다른 매장을 열어 눈으로 비교**하는
   *    수밖에 없었다. 백엔드가 이제 또래 중앙값을 실어 보낸다.
   *
   * 🔒 **또래가 없으면 그 줄을 그리지 않는다.** 백엔드가 `null` 을 주는 경우다 —
   *    0%p 를 그리면 "표준과 같다"는 거짓 신호가 된다. 매장이 하나뿐인 점주에게
   *    "표준 대비 0%p" 는 아무 뜻이 없다.
   */
  const baseline = record(data.peer_baseline);
  if (baseline && typeof baseline.direct_cost_margin_rate === 'number') {
    const standard = `${(baseline.direct_cost_margin_rate * 100).toFixed(1)}%`;
    const delta = typeof baseline.delta_pp === 'number' ? baseline.delta_pp : null;
    const stores = typeof baseline.store_count === 'number' ? baseline.store_count : null;
    // 🔒 **비교 대상 수를 함께 말한다.** 한 곳과 비교한 "표준"과 열한 곳과 비교한
    //    "표준"은 같은 무게가 아니다. 숨기면 둘이 구별되지 않는다.
    const scope = stores ? ` · 다른 매장 ${stores}곳 기준` : '';
    const gap =
      delta === null
        ? ''
        : delta === 0
          ? ' · 표준과 같습니다'
          : ` · ${delta > 0 ? '표준보다' : '표준 대비'} ${Math.abs(delta).toFixed(1)}%p ${
              delta > 0 ? '높습니다' : '낮습니다'
            }`;
    notes.push({ label: '표준(다른 매장 중앙값)', value: `${standard}${gap}${scope}` });
  }

  // 🔒 매출과 재료비를 **마진 바로 아래** 둔다 — 마진만 보면 그것이 매출인 줄 오해한다.
  const sales = won(data.total_sales_krw);
  if (sales) notes.splice(total ? 1 : 0, 0, { label: '매출', value: sales, tile: true });
  const ingredient = won(data.total_direct_ingredient_cost_krw);
  if (ingredient) notes.splice(sales ? 2 : 1, 0, { label: '직접 재료비', value: ingredient, tile: true });

  // 🔒 **합계의 범위를 말한다.** 입력이 빠진 줄이 있으면 합계는 그 줄을 뺀 값이다.
  //    말하지 않으면 점주는 부분 합계를 전체 매출로 읽는다.
  if (typeof data.totals_scope === 'string') {
    notes.push({ label: '합계 범위', value: totalsScopeLabel(data.totals_scope) });
  }

  // 🔒 **"이 숫자 언제 것이냐"** 에 답한다. 백엔드는 자료 충실도를 0~1 로 재는데
  //    화면이 읽지 않아, 반쯤 채워진 숫자와 다 채워진 숫자가 똑같이 보였다.
  if (typeof data.input_quality_score === 'number') {
    notes.push({
      label: '자료 충실도',
      value: `${Math.round(data.input_quality_score * 100)}%`,
    });
  }

  const warnings = strings(data.accuracy_warnings);
  if (warnings.length > 0) {
    notes.push({ label: '정확도 주의', value: warnings.map(marginWarningLabel).join(' · ') });
  }

  const lines = Array.isArray(data.lines) ? data.lines : [];
  return {
    status: lines.length === 0 ? 'empty' : 'ready',
    margin: marginContext(data, lines, baseline),
    headline: lines.length === 0 ? '계산은 됐지만 표시할 메뉴가 없습니다.' : '메뉴별 마진',
    reasons: [],
    notes,
    items: lines.flatMap((line) => {
      const row = record(line);
      // 🔴 **세 번째 어긋남.** 백엔드 line 의 메뉴 이름 필드는 `name` 이다 — `menu_name` 이
      //    아니다(실측 키: menu_id·name·units_sold·…). 그래서 헤드라인은 "메뉴별 마진"
      //    이라 말하면서 **목록은 비어 있었다.** 앞의 두 건과 달리 이건 화면이 절반만
      //    맞아서 더 눈에 안 띈다.
      if (!row || typeof row.name !== 'string') return [];
      // 🔒 매출이 같은 동명 메뉴가 있을 수 있다 — 키는 id 로 잡는다.
      const menuId = typeof row.menu_id === 'string' ? row.menu_id : row.name;
      const amount = won(row.direct_cost_margin_krw);
      // 🔴 **`zone` 을 버리고 있었다.** 점주가 이 화면을 여는 이유가 *"어느 메뉴가
      //    적자인가"* 인데, 목록이 이름과 금액만 보여줘서 적자 메뉴를 찾으려면 금액을
      //    하나씩 눈으로 훑어야 했다. 백엔드는 줄마다 판정을 이미 내고 있었다.
      const zone = typeof row.zone === 'string' ? row.zone : null;
      const lineRate =
        typeof row.direct_cost_margin_rate === 'number'
          ? `${(row.direct_cost_margin_rate * 100).toFixed(1)}%`
          : null;
      // 🔒 금액을 못 읽은 행은 **완료가 아니다.** 초록 배지로 "금액 없음" 을 그리면
      //    계산이 끝난 줄로 읽힌다.
      const detail = amount
        ? [zone ? marginZoneLabel(zone) : null, amount, lineRate].filter(Boolean).join(' · ')
        : '금액 없음';
      return [
        {
          id: menuId,
          title: row.name,
          detail,
          tone: marginLineTone(zone, Boolean(amount)),
          /*
            🔒 **합치지 않고 그대로 싣는다** (PLAN_55 Phase C6). 화면이 열로 가른다.
               `detail` 은 남긴다 — 표가 아닌 자리(요약·대화 근거)가 아직 그것을 읽는다.

            🔴 **열이 둘뿐이었다** (PLAN_56 Phase 2). 마진과 마진율만 있으면
               *"왜 이 메뉴가 나쁜가"* 에 답할 수 없다 — 적게 팔려서인지, 원가가
               높아서인지, 판매가가 낮아서인지가 전부 다른 처방이다. 백엔드는 그 셋을
               줄마다 이미 보내고 있었다.

            🔒 **라벨이 모든 줄에서 같아야 열이 된다.** 값이 없는 줄도 같은 라벨에
               `—` 를 넣는다 — 줄마다 라벨이 다르면 화면이 열을 포기하고 배지로 떨어진다.
          */
          metrics: [
            { label: '판매량', value: units(row.units_sold) },
            { label: '판매가', value: won(row.sell_price_krw) ?? '—' },
            { label: '개당 재료비', value: won(row.direct_ingredient_cost_per_unit_krw) ?? '—' },
            { label: '매출', value: won(row.sales_krw) ?? '—' },
            { label: '재료비', value: won(row.direct_ingredient_cost_krw) ?? '—' },
            { label: '마진', value: amount ?? '금액 없음' },
            { label: '마진율', value: lineRate ?? '—' },
          ],
        },
      ];
    }),
  };
}

/** F06 지원사업 매칭 — 데모 `W-GRANT`. */
/**
 * F06 지원사업 — **두 어휘를 갈라서** 싣는다 (PLAN_54 C9 Phase 2).
 *
 * 🔴 이 봉투에는 서로 다른 질문에 답하는 어휘가 **둘** 들어 있는데 화면은 하나만 읽었다:
 *
 *    ① `eligibility_status` — *"이 매장이 공고 조건에 맞는가"* (요건 판정)
 *    ② `draft_allowed` · `draft_block_reasons` — *"지금 서류 초안을 만들 수 있는가"*
 *
 *    ②가 통째로 안 보였다. 그래서 공고 정보가 오래됐거나(`source_stale_or_unversioned`)
 *    해석 신뢰도가 낮아(`confidence_below_draft_threshold`) **아무것도 준비할 수 없는**
 *    공고가 요건만 맞으면 초록 배지로 떴다. 점주는 그것을 *"지원할 수 있다"* 로 읽는다.
 *
 * 🔴 그리고 ①의 라벨이 **백엔드가 금지한 주장**이었다 — 같은 봉투의 `forbidden_claims`
 *    에 `eligibility_confirmed` 가 실려 있는데 화면은 `pass` 를 '요건 충족' 이라 적고
 *    초록 완료 배지를 달았다. 근거는 `feature-vocab.ts` 의 `GRANT_ELIGIBILITY_LABEL`.
 *
 * 🔴 `id` 가 **없는 키**를 읽고 있었다 — `row.notice_id` 는 이 계약에 존재하지 않는다
 *    (전 트리 grep 1건: 이 줄). 그래서 모든 행의 id 가 **제목으로 떨어졌다.** 제목이
 *    대체로 유일해 눈에 띄지 않았을 뿐, 상세로 가는 길의 재료가 통째로 틀려 있었다.
 */
export function parseGrantView(
  payload: unknown,
  /** 있으면 행마다 `<detailPath>/<opportunityId>` 로 가는 링크가 붙는다. */
  options: { detailPath?: string } = {},
): FeatureView | null {
  const data = record(record(payload)?.data);
  if (!data) return null;
  const missing = strings(data.missing_profile_facts);
  const items = Array.isArray(data.items) ? data.items : [];
  if (items.length === 0 && missing.length > 0) {
    return {
      status: 'insufficient',
      headline: '매장 정보가 부족해 매칭할 수 없습니다.',
      reasons: missing.map((fact) => `매장 정보가 없습니다 — ${storeFactLabel(fact)}`),
      notes: [],
      items: [],
    };
  }
  const rows: FeatureViewItem[] = [];
  for (const item of items) {
    const row = record(item);
    if (!row || typeof row.title !== 'string') continue;
    rows.push(grantItem(row, options.detailPath));
  }
  return {
    status: rows.length === 0 ? 'empty' : 'ready',
    headline: rows.length === 0 ? '지금 맞는 공고가 없습니다.' : '적합 공고',
    reasons: [],
    notes: [
      // 🔒 목록 전체에 걸리는 경계다. 행마다 반복하면 소음이 되고, 빼면 이 제품이
      //    **대신 접수하지 않는다**는 사실이 어디에도 남지 않는다.
      { label: '이 화면이 하는 일', value: grantBoundaryNote(data.preparation_boundary) },
      // 🔴 **목록이 조용히 줄어들고 있었다.** 마감된 공고는 서버가 세어서 빼고
      //    (`excluded_expired_count`) 개수까지 보내는데 화면은 그 숫자를 몰랐다.
      //    빠진 줄은 빈 자리를 남기지 않으므로, 말하지 않으면 없었던 일이 된다.
      ...(typeof data.excluded_expired_count === 'number' && data.excluded_expired_count > 0
        ? [
            {
              label: '목록에서 뺀 공고',
              value: `마감이 지난 ${data.excluded_expired_count}건은 빼고 보여 드립니다.`,
            },
          ]
        : []),
      ...(missing.length > 0
        ? [{ label: '보완하면 더 정확해집니다', value: missing.map(storeFactLabel).join(' · ') }]
        : []),
    ],
    items: rows,
  };
}

/**
 * 이 제품이 지원사업에 대해 **하지 않는 일**.
 *
 * 🔒 봉투가 스스로 말한다 — `preparation_boundary: 'draft_only_no_external_submission'`,
 *    `submission_capability: 'USER_MANUAL_ONLY'`, `external_effect_count: 0`.
 */
export const GRANT_BOUNDARY_NOTE =
  '맞는 공고를 찾아 서류 초안까지만 만듭니다. 접수는 점주가 직접 하셔야 합니다.';

/**
 * 경계 문장은 **읽어서** 낸다.
 *
 * 🔴 원래는 이 문장을 그냥 박아 두었다. 그러면 계약이 경계를 넓혔을 때(외부 제출이
 *    열렸을 때) 화면이 **옛 약속을 계속 말한다** — 우리가 확인하지 않은 사실을
 *    단언하는 자리가 된다. 값이 아는 것과 다르면 그 사실을 말한다.
 */
function grantBoundaryNote(boundary: unknown): string {
  if (boundary === 'draft_only_no_external_submission') return GRANT_BOUNDARY_NOTE;
  return `이 화면의 처리 범위를 확인하지 못했습니다 (${String(boundary ?? '값 없음')}).`;
}

/**
 * 한 공고 행 — 배지는 **요건 판정**, 아래 줄은 나머지 전부 (PLAN_54 C9 Phase 3).
 *
 * 🔴 이 봉투는 점주가 판단할 재료를 스물 몇 개 실어 보내는데 화면은 **제목과 판정
 *    두 개**만 읽고 있었다. 특히 빠진 것 셋이 결정적이다:
 *
 *    · **마감** — 백엔드가 목록을 마감 순으로 **정렬까지 해서** 보내는데 화면에 날짜가
 *      없었다. 정렬의 근거가 보이지 않으면 순서는 그냥 임의로 보인다.
 *    · **어느 조건이 안 맞나** — '조건에 맞지 않음' 만으로는 고칠 방법이 없다.
 *    · **출처 링크** — 접수는 점주가 직접 해야 하는데 갈 곳을 안 알려 줬다.
 */
function grantItem(row: Record<string, unknown>, detailPath?: string): FeatureViewItem {
  const eligibility = typeof row.eligibility_status === 'string' ? row.eligibility_status : null;
  const lines: { label: string; value: string }[] = [];

  const deadline = grantDeadlineLine(row);
  if (deadline) lines.push(deadline);

  // 🔒 **맞지 않는 조건과 확인 못 한 조건만 싣는다.** `matched_rules` 는 싣지 않는데,
  //    `pass` 가 *"공고가 그 조건을 제한하지 않음"* 까지 포함하기 때문이다 — 그것을
  //    '맞는 조건' 이라 부르면 C9 Phase 2 에서 걷어낸 거짓이 다른 자리에서 되살아난다.
  const failed = strings(row.failed_rules).map(storeFactLabel);
  if (failed.length > 0) lines.push({ label: '맞지 않는 조건', value: failed.join(' · ') });
  // 🔴 `unknown` 에는 **원인이 둘** 있다. 매장 정보가 없어서 못 본 조건과, 공고에서 그 조건을
  //    읽지 못해서 못 본 조건이다(P71-F030). 하나로 뭉치면 점주가 매장 정보를 채워도 풀리지
  //    않는 `확인 필요` 앞에서 "내가 뭘 더 입력해야 하나" 를 찾게 된다.
  const unconfirmed = grantUnconfirmedFields(row);
  const unknownRules = strings(row.unknown_rules).filter((field) => !unconfirmed.includes(field));
  if (unconfirmed.length > 0) {
    lines.push({
      label: '공고에서 확인하지 못한 조건',
      value: unconfirmed.map(storeFactLabel).join(' · '),
    });
  }
  if (unknownRules.length > 0) {
    lines.push({
      label: '매장 정보가 없어 못 본 조건',
      value: unknownRules.map(storeFactLabel).join(' · '),
    });
  }
  // 점주가 공고 원문으로 확인한 조건 - 공고에서 읽은 조건과 구별해 보여 준다(P71-F030 후보 3).
  const ownerConfirmed = grantOwnerConfirmedFields(row);
  if (ownerConfirmed.length > 0) {
    lines.push({
      label: '점주가 원문으로 확인한 조건',
      value: ownerConfirmed.map(storeFactLabel).join(' · '),
    });
  }

  if (typeof row.draft_allowed === 'boolean') {
    lines.push({
      label: '서류 초안',
      value: row.draft_allowed ? '지금 만들 수 있습니다' : '아직 만들 수 없습니다',
    });
  }
  for (const reason of grantBlockReasons(row, eligibility)) {
    lines.push({ label: '막힌 이유', value: grantBlockReasonLabel(reason) });
  }

  // 🔒 신뢰도는 **공고 해석**의 신뢰도다 — 지원 성공 가능성이 아니다. 라벨에 박는다.
  if (typeof row.confidence === 'number' && Number.isFinite(row.confidence)) {
    lines.push({ label: '공고 해석 신뢰도', value: `${Math.round(row.confidence * 100)}%` });
  }
  const observed = typeof row.observed_at === 'string' ? listMoment(row.observed_at) : undefined;
  if (observed) lines.push({ label: '마지막 확인', value: observed });
  const source = nonEmpty(row.source);
  if (source) lines.push({ label: '출처', value: source });

  // 🔒 `opportunity_id` 가 상세 엔드포인트가 받는 키다(`id::text=%s OR external_id=%s`).
  //    ⚠️ 제목으로 떨어진 경우는 **링크를 만들지 않는다** — 착지하지 못하는 링크는
  //       없는 것보다 나쁘다(누르면 404 이고, 그 404 는 화면 결함처럼 보인다).
  const key = nonEmpty(row.opportunity_id) ?? nonEmpty(row.external_id);

  return {
    sourceLink: grantSourceLink(row),
    href: detailPath && key ? `${detailPath}/${encodeURIComponent(key)}` : undefined,
    id: key ?? String(row.title),
    title: String(row.title),
    detail:
      eligibility === null
        ? '확인 필요 — 판정 값을 받지 못했습니다'
        : grantEligibilityLabel(eligibility),
    tone: GRANT_ELIGIBILITY_TONE[eligibility ?? 'unknown'] ?? 'neutral',
    lines,
  };
}

/**
 * 점주가 공고 원문으로 확인해 판정에 들어간 조건 - 규칙마다 실린 `owner_confirmed` 에서 읽는다.
 *
 * 🔒 근거 없이 채우지 않는다. `rules` 가 없거나 모양이 다르면 빈 목록이다.
 */
function grantOwnerConfirmedFields(row: Record<string, unknown>): string[] {
  if (!Array.isArray(row.rules)) return [];
  const fields: string[] = [];
  for (const rule of row.rules) {
    const entry = record(rule);
    if (entry && entry.owner_confirmed === true && typeof entry.field === 'string') {
      fields.push(entry.field);
    }
  }
  return fields;
}

/**
 * 공고에서 요건을 읽지 못한 조건 — 규칙마다 실린 `requirement_known` 에서 읽는다.
 *
 * 🔒 `rules` 가 없거나 모양이 다르면 **빈 목록**이다. 이 목록은 '원인이 공고 쪽'이라는 주장이라서,
 *    근거 없이 채우면 매장 정보 부족을 공고 탓으로 돌리게 된다. 비어도 배지는 여전히 `unknown`
 *    이므로 판정이 숨겨지지는 않는다.
 */
function grantUnconfirmedFields(row: Record<string, unknown>): string[] {
  if (!Array.isArray(row.rules)) return [];
  const fields: string[] = [];
  for (const rule of row.rules) {
    const entry = record(rule);
    if (entry && entry.requirement_known === false && typeof entry.field === 'string') {
      fields.push(entry.field);
    }
  }
  return fields;
}

/**
 * 요건 판정의 색.
 *
 * 🔒 `pass` 는 **초록 완료(`done`)가 아니다.** 아무것도 끝나지 않았고, 확인된 것도
 *    없다 — 점주가 볼 차례라는 뜻이라 `waiting` 이다. 이것을 `done` 으로 되돌리면
 *    금지된 주장(`eligibility_confirmed`)이 **색으로** 되살아난다.
 */
const GRANT_ELIGIBILITY_TONE: Record<string, ItemTone> = {
  pass: 'waiting',
  fail: 'blocked',
  unknown: 'neutral',
};

/**
 * 준비를 막는 사유 — **요건 판정과 겹치는 것은 접는다.**
 *
 * ⚠️ 백엔드는 요건 판정을 준비 차단 사유로도 다시 싣는다(`f"eligibility_{status}"`).
 *    배지가 이미 그 말을 했으므로 같은 사실을 두 줄로 반복하지 않는다. 다만 배지가
 *    말하지 **못한** 경우(판정 값이 없어 배지가 기본값으로 떨어진 경우)는 남긴다.
 */
function grantBlockReasons(row: Record<string, unknown>, eligibility: string | null): string[] {
  const folded = eligibility === null ? null : `eligibility_${eligibility}`;
  return strings(row.draft_block_reasons).filter((reason) => reason !== folded);
}

/**
 * 마감 한 줄.
 *
 * 🔒 **남은 날을 브라우저에서 다시 세지 않는다.** `days_to_deadline` 은 서버가 서울
 *    날짜로 계산해 보낸 값이다. 여기서 `new Date()` 로 다시 빼면 시계에 달린 결함이
 *    생긴다 — 이 레포가 KST 00~09시에만 틀리는 화면으로 이미 한 번 당했다.
 */
function grantDeadlineLine(
  row: Record<string, unknown>,
): { label: string; value: string } | null {
  const day = grantDay(row.deadline);
  const remaining = typeof row.days_to_deadline === 'number' ? row.days_to_deadline : null;
  if (!day && remaining === null) return null;
  const parts: string[] = [];
  if (day) parts.push(day);
  if (remaining !== null) parts.push(remaining < 0 ? '이미 지났습니다' : `${remaining}일 남음`);
  return { label: row.urgent === true ? '마감 임박' : '마감', value: parts.join(' · ') };
}

/**
 * 마감일 — **연도를 적는다**(`year: 'always'`). 다음 해 공고가 같은 목록에 섞이면
 * `8월 28일` 만으로는 구별되지 않는다.
 *
 * 🔴 위 주석은 한때 *"연도를 지운다"* 라고 적혀 있었고 코드는 연도를 적고 있었다 —
 *    설명과 대상이 갈라진 채 남아 있었다.
 */
function grantDay(value: unknown): string | null {
  return typeof value === 'string' ? displayDate(value, { year: 'always' }) : null;
}

/**
 * 공고 원문으로 가는 링크.
 *
 * 🔒 **스킴을 확인한다.** 이 값은 DB 에서 온다 — `javascript:` 가 들어오면 링크가
 *    실행 표면이 된다. 화면이 만들어 주는 링크는 `http(s)` 뿐이다.
 */
function grantSourceLink(
  row: Record<string, unknown>,
): { label: string; href: string } | undefined {
  const href = nonEmpty(row.source_url);
  if (!href || !/^https?:\/\//i.test(href)) return undefined;
  return { label: '공고 원문 보기', href };
}

/** F07 재고·발주 — 데모 `W-INV`. */
export function parseInventoryView(payload: unknown): FeatureView | null {
  const data = record(payload);
  if (!data || !Array.isArray(data.items)) return null;
  const notes: FeatureViewNote[] = [];
  // 🔒 제안 전용이라는 사실을 화면에 남긴다 — 발주가 자동 전송된다고 오해하면 안 된다.
  if (typeof data.effect_capability === 'string') {
    // 🔴 `PROPOSAL_ONLY` 가 화면에 그대로 떴다. 하필 이 값이 **"제안만 하고 실행하지
    //    않는다"** 라는 이 제품의 핵심 주장인데, 대문자 영문으로 두면 그 주장이 전달되지
    //    않는다 — 설명해야 할 것을 은어로 적어 둔 셈이다.
    notes.push({ label: '실행 범위', value: EFFECT_LABEL[data.effect_capability] ?? data.effect_capability });
  }
  if (data.snapshot === null) {
    return {
      status: 'insufficient',
      headline: '재고 스냅샷이 아직 없습니다.',
      reasons: ['POS 또는 수기 재고 입력이 필요합니다.'],
      notes,
      inventory: { items: [], ledgerRevision: typeof data.ledger_revision === 'number' ? data.ledger_revision : undefined },
      items: [],
    };
  }
  // 🔒 **언제 기준인지 먼저 말한다** (PLAN_54 C8 Phase 2). 이 화면의 차단 사유 셋 중
  //    하나가 *"기록이 오래됐다"* 인데, 기준 시각이 없으면 점주는 그 말이 며칠 전을
  //    가리키는지 알 수 없어 무엇을 고쳐야 할지 모른다.
  const observedAt = record(data.snapshot)?.observed_at;
  if (typeof observedAt === 'string') {
    const said = listMoment(observedAt);
    if (said) notes.push({ label: Number(data.source_count) > 1 ? '가장 최근 실사 시각' : '재고 기준 시각', value: said });
  }
  if (Number(data.source_count) > 1) {
    notes.push({ label: '실사 범위', value: '품목마다 마지막으로 센 시각을 따로 적용합니다.' });
  }
  return {
    status: data.items.length === 0 ? 'empty' : 'ready',
    headline: data.items.length === 0 ? '발주가 필요한 품목이 없습니다.' : '발주 후보',
    reasons: [],
    notes,
    inventory: {
      items: data.items.flatMap(inventoryEntryItem),
      ledgerRevision: typeof data.ledger_revision === 'number' ? data.ledger_revision : undefined,
    },
    items: data.items.flatMap((item) => {
      const row = record(item);
      // 🔴 `row.state` 도 없는 키다 — 실제로는 `status` 다(blocked/…). 같은 파일에서
      //    다섯 번째 어긋남이라, 원인은 오타가 아니라 **어휘를 손으로 옮겨 적은 것**이다.
      if (!row || typeof row.sku !== 'string') return [];
      const state = row.status;
      const unit = typeof row.unit === 'string' ? row.unit : '';
      return [
        {
          id: row.sku,
          title: row.sku,
          meta: stockCount(row.available_quantity ?? (Object.hasOwn(row, 'available_quantity') ? null : row.quantity), unit),
          detail: typeof state === 'string' ? (INVENTORY_STATE_LABEL[state] ?? state) : '',
          // 🔒 `blocked` 는 "**판단하지 못했다**" 이지 완료가 아니다.
          tone: state === 'proposal_ready' ? 'done' : state === 'blocked' ? 'blocked' : 'neutral',
          lines: inventoryLines(row, state, unit),
        },
      ];
    }),
  };
}

/**
 * 정책 폼이 쓸 재료 한 줄 (PLAN_54 C8 Phase 4).
 *
 * 🔒 `policy_version` 이 **없는 것**과 `0` 은 같은 뜻이다 — 아직 정책이 없다.
 *    (`inventory_status` 는 정책이 없는 품목에 이 키를 아예 싣지 않는다.)
 */
function inventoryEntryItem(item: unknown): InventoryEntryContext['items'][number][] {
  const row = record(item);
  if (!row || typeof row.sku !== 'string') return [];
  return [
    {
      sku: row.sku,
      unit: typeof row.unit === 'string' ? row.unit : '',
      policyVersion: typeof row.policy_version === 'number' ? row.policy_version : 0,
    },
  ];
}

/** 수량 + 매장이 쓰는 단위. ⚠️ 단위는 계약 어휘가 아니라 점주가 적은 자유 문자열이다. */
function count(value: number, unit: string): string {
  return `${value.toLocaleString('ko-KR')}${unit ? ` ${unit}` : ''}`;
}

function stockCount(value: unknown, unit: string): string | undefined {
  if (typeof value === 'number') return `남은 재고 ${count(value, unit)}`;
  if (typeof value === 'string' && /^\d+(?:\.\d{1,12})?$/.test(value)) {
    return `남은 재고 ${value}${unit ? ` ${unit}` : ''}`;
  }
  return undefined;
}

/**
 * 재고 한 줄의 **근거** — 막힌 이유, 그리고 제안 수량이 나온 계산 (C8 Phase 2).
 *
 * 🔴 여기 오기 전까지 이 화면은 sku 와 상태 배지 두 칸이 전부였다. 백엔드는
 *    소진일·발주 시점·제안 수량·예상 비용·계산 입력 넷·반올림 근거를 **처음부터**
 *    실어 보내고 있었고 **읽는 곳이 0장**이었다.
 *
 * 🔒 **판단이 서지 않은 항목에는 숫자를 그리지 않는다.** 기록이 오래된 항목은
 *    `blocked` 이면서 숫자를 함께 실어 온다 — 그것을 그대로 그리면 배지는 *"판단 불가"*
 *    인데 옆에 제안 수량이 뜬다. 같은 파일 위쪽에서 F05 가 내린 것과 같은 판단이다
 *    (*"백엔드가 거부한 계산을 0원으로 그리면 계산 실패가 아니라 틀린 계산이 된다"*).
 */
function inventoryLines(
  row: Record<string, unknown>,
  state: unknown,
  unit: string,
): FeatureViewItem['lines'] {
  const lines: { label: string; value: string }[] = [];
  // 🔴 **사정을 맨 앞에 둔다.** 상태 배지는 "판단 불가" 까지만 말할 수 있고,
  //    무엇을 고쳐야 하는지는 이 줄에만 있다.
  for (const warning of strings(row.warnings)) {
    lines.push({ label: state === 'proposal_ready' ? '확인할 공급' : '막힌 이유', value: inventoryWarningLabel(warning) });
  }
  if (typeof row.observed_at === 'string') {
    const observed = listMoment(row.observed_at);
    if (observed) lines.push({ label: '품목 실사 시각', value: observed });
  }
  for (const [key, label] of [['known_on_hand_quantity', '입출고 반영 재고'], ['reserved_quantity', '예약 중']] as const) {
    const value = row[key];
    if (typeof value === 'string' && /^\d+(?:\.\d{1,12})?$/.test(value)) {
      lines.push({ label, value: `${value} ${unit}`.trim() });
    }
  }
  if (state !== 'proposal_ready') return lines;

  if (typeof row.recommended_quantity === 'number') {
    lines.push({ label: '제안 수량', value: count(row.recommended_quantity, unit) });
  }
  const cost = won(row.expected_cost_krw);
  if (cost) lines.push({ label: '예상 비용', value: cost });
  const depletion = listDay(row.depletion_on);
  if (depletion) lines.push({ label: '소진 예상', value: depletion });
  const reorder = listDay(row.reorder_on);
  if (reorder) lines.push({ label: '발주 시점', value: reorder });
  if (typeof row.rounding_reason === 'string' && row.rounding_reason) {
    lines.push({ label: '수량을 올린 기준', value: roundingReasonLabel(row.rounding_reason) });
  }
  const inputs = record(row.formula_inputs);
  lines.push(...inventorySupplyTimingLines(row.supply_timing, unit));
  for (const [key, value] of Object.entries(inputs ?? {})) {
    if (key === 'confirmed_inbound' && inputs && Object.hasOwn(inputs, 'supplier_confirmed_inbound')) continue;
    // 수량 산식과 공급 구분은 0도 표시한다.
    if (typeof value === 'number' || (typeof value === 'string' && /^-?\d+(?:\.\d{1,12})?$/.test(value))) {
      const label = key === 'uncovered_without_potential_inbound' && inputs && Object.hasOwn(inputs, 'other_period_inbound_quantity')
        ? '이번 기간의 가용 재고·수락 미입고로 부족한 양' : formulaInputLabel(key);
      lines.push({ label, value: typeof value === 'number' ? count(value, unit) : `${value} ${unit}`.trim() });
    }
  }
  return lines;
}

/**
 * 날짜 한 줄 — 서울 기준.
 *
 * ⚠️ 백엔드가 보내는 것은 `2026-08-27` 같은 **날짜**다. `listMoment` 로 그리면 없는
 *    시각(09:00)이 붙는다 — 이 레포가 이미 한 번 당한 UTC/KST 어긋남의 모양이다.
 */
function listDay(iso: unknown): string | undefined {
  return (typeof iso === 'string' ? displayDate(iso) : null) ?? undefined;
}

/**
 * 재고 품목 상태 (계약값 2종).
 *
 * 🔴 여기에 **사정을 적지 않는다** (PLAN_54 C8 Phase 1). 원래는
 *    *"판단 불가 — 발주 정책 없음"* 이었는데, 정책이 있는데도 `blocked` 이 되는 길이
 *    둘 더 있다(단위 불일치 · 기록 노후). 상태 한 칸이 사정까지 말하면 나머지 둘에게
 *    거짓말을 하게 된다 — 사정은 `warnings` 가 싣고 `inventoryWarningLabel` 이 옮긴다.
 */
const INVENTORY_STATE_LABEL: Record<string, string> = {
  blocked: '판단 불가',
  proposal_ready: '발주 제안 가능',
};

/**
 * 사고·문의 종류 → 사람 말. 출처는 계약 enum(`IncidentType`·`CustomerCaseType`).
 *
 * 🔒 매핑에 없으면 **원문을 그대로** 돌려준다 — 빈칸이 되면 계약에 새 값이 생겼을 때
 *    항목이 조용히 이름 없이 뜬다. `case-labels.ts` 가 쓰는 것과 같은 규칙이다.
 */
export const LIST_KIND_LABEL: Record<string, string> = {
  // IncidentType
  payment_system_outage: '결제 시스템 장애',
  critical_staff_absence: '핵심 인력 결원',
  agent_connector_failure: '연동 실패',
  facility_issue_reported: '시설 이상',
  safety_or_medical: '안전·의료',
  privacy_or_security: '개인정보·보안',
  // CustomerCaseType
  inquiry: '고객 문의',
  review_issue: '리뷰 이슈',
};

/**
 * 사고 상태·문의 상태·중요도 → 사람 말.
 *
 * 🔴 **이 표는 계약의 절반도 안 덮고 있었다** (2026-08-21 실측, PLAN_54 x3).
 *    `IncidentState` 6개 중 3개 · `CustomerCaseState` 12개 중 2개만 번역돼 있었고,
 *    계약에 **없는 값 `mitigating` 이 지어내져** 있었다(실제 값은 `active`).
 *
 * 🔒 **증상이 앞의 어긋남들과 다르다.** 비교 리터럴이 틀리면 화면이 통째로 비어서
 *    눈에 띈다. 라벨 키가 빠지면 **그 값이 오는 항목 한 줄만** 영문으로 새고 나머지는
 *    멀쩡하다 — 그래서 아무도 못 알아챈다. 지어낸 키(`mitigating`)는 더하기만 한 게
 *    아니라 **영원히 죽은 분기**다: 그 값은 오지 않으므로 번역한 셈이 아니었다.
 *
 * 🔒 `resolved`·`reopened` 는 두 상태기계에 **같은 이름으로** 있다. 한 문구가 양쪽에서
 *    읽혀야 하므로 어느 한쪽에만 맞는 말(예: "복구됨")을 쓰지 않는다.
 *
 * 동기화는 `test/harness/test_contract_enum_label_parity.py` 가 백엔드 `StrEnum` 을
 * AST 로 읽어 **양방향으로** 강제한다(빠진 라벨 · 지어낸 키 둘 다).
 */
export const LIST_STATE_LABEL: Record<string, string> = {
  // IncidentState (6)
  reported: '접수됨',
  acknowledged: '확인함',
  active: '조치 중',
  needs_takeover: '사람이 처리해야 함',
  resolved: '종결',
  reopened: '다시 열림',
  // CustomerCaseState (12) — `resolved`·`reopened` 는 위와 공유한다.
  received: '접수됨',
  triaged: '분류됨',
  facts_requested: '사실 확인 요청됨',
  draft_ready: '답변 초안 준비됨',
  awaiting_response_approval: '답변 승인 대기',
  published_manually_attested: '사람이 직접 게시함',
  publish_provider_accepted: '게시 접수됨',
  publish_provider_delivered: '게시 전달됨',
  waiting_customer: '고객 회신 대기',
  needs_scoped_specialist_or_owner: '전문가 또는 점주가 봐야 함',
  // CaseSeverity (5) — 두 요약 DTO 는 `state` 를 항상 싣지만, 없을 때 여기로 떨어진다.
  normal: '보통',
  info: '참고',
  attention: '확인 필요',
  urgent: '긴급',
  critical: '심각',
};

/**
 * 같은 상태를 **어떤 색으로** 말할지. 키는 `LIST_STATE_LABEL` 과 정확히 같아야 한다.
 *
 * 🔒 **두 표를 따로 두는 이유.** 문구와 색은 바뀌는 이유가 다르다 — 문구는 카피가,
 *    색은 그 상태가 사람의 행동을 요구하는지가 정한다. 한 표에 묶으면 문구를 다듬다가
 *    색이 함께 바뀐다.
 *
 * ⚠️ **그 대신 갈릴 수 있다.** 새 상태에 라벨만 더하면 색은 조용히 `neutral` 로 떨어진다 —
 *    그건 "확인 필요"를 회색으로 그리는 것이라 결함이다. `feature-views.test.ts` 가 두 표의
 *    **키 집합이 같은지**를 강제한다.
 */
const LIST_STATE_TONE: Record<string, ItemTone> = {
  // IncidentState — 사람이 아직 손대야 하는가로 가른다.
  reported: 'waiting',
  acknowledged: 'waiting',
  active: 'waiting',
  needs_takeover: 'blocked',
  resolved: 'done',
  reopened: 'blocked',
  // CustomerCaseState
  received: 'waiting',
  triaged: 'waiting',
  facts_requested: 'waiting',
  draft_ready: 'waiting',
  awaiting_response_approval: 'waiting',
  published_manually_attested: 'done',
  publish_provider_accepted: 'waiting',
  publish_provider_delivered: 'done',
  waiting_customer: 'waiting',
  needs_scoped_specialist_or_owner: 'blocked',
  // CaseSeverity
  normal: 'neutral',
  info: 'neutral',
  attention: 'waiting',
  urgent: 'blocked',
  critical: 'blocked',
};

/** 🔒 센서가 대조하는 표면 — 여기서 재구성하지 않고 **위 상수를 그대로** 내보낸다. */
export const LIST_STATE_FOR_TEST = { labels: LIST_STATE_LABEL, tones: LIST_STATE_TONE } as const;

/**
 * F08·F09 처럼 `{items:[…]}` 만 오는 목록형.
 *
 * ## 🔴 목록이 읽힐 수 없었고, 들어갈 수도 없었다 (2026-08-23)
 *
 * 제목이 **종류 라벨** 하나뿐이라 문의 다섯 건은 *"문의"* 가 다섯 줄 떴다 —
 * 서로 구별할 수가 없고 React 키도 중복된다. 그리고 **들어갈 수가 없었다** —
 * 상세 라우트(`GET /v1/incidents/{id}` · `/v1/customer-cases/{id}`)와 BFF 는 둘 다
 * 있는데 그리로 가는 링크가 **0건**이어서, 점주는 무슨 일인지 볼 수 없는 목록
 * 앞에 서 있었다.
 *
 * ⚠️ **요약 DTO 에 자유 문구 제목이 없다**(`IncidentSummaryDTO` ·
 *    `CustomerCaseSummaryDTO` 실측). 그래서 제목을 지어내지 않고 실재하는 것으로
 *    구별한다 — 종류 + 접수 시각.
 */
export function parseListView(
  payload: unknown,
  labels: {
    empty: string;
    ready: string;
    /** 있으면 행마다 `<detailPath>/<id>` 로 가는 링크가 붙는다. */
    detailPath?: string;
    /**
     * 비었을 때 **한 줄 더** (리뷰 B-10 · A-24).
     *
     * 🔴 같은 "매장" 탭의 두 화면인데 빈 상태의 깊이가 달랐다 —
     *    `/store/inquiries` 는 108자에 `문의 등록` 버튼까지 있는데
     *    `/store/incidents` 는 **`접수된 사고가 없습니다.` 19자뿐**이고 그 아래 700px 가
     *    비어 있었다. 무엇이 여기 쌓이는지, 어디서 생기는지 말하지 않는다.
     * 🔒 목록이 있을 때는 **그리지 않는다** — 비었을 때만 뜻이 있는 설명이다.
     */
    emptyNotes?: readonly { readonly label: string; readonly value: string }[];
  },
): FeatureView | null {
  const data = record(payload);
  if (!data || !Array.isArray(data.items)) return null;
  const isEmpty = data.items.length === 0;
  return {
    status: isEmpty ? 'empty' : 'ready',
    headline: isEmpty ? labels.empty : labels.ready,
    reasons: [],
    notes: isEmpty ? labels.emptyNotes?.map((note) => ({ ...note })) ?? [] : [],
    items: data.items.flatMap((item) => {
      const row = record(item);
      if (!row) return [];
      // 🔴 **키가 하나도 안 맞아 항목이 전부 버려지고 있었다** (2026-08-21 실측).
      //    사고는 `incidentId`·`incidentType`, 문의는 `caseId`·`caseType` 라
      //    **카멜케이스**인데 여기서는 `title|subject|summary|id` 를 찾고 있었다.
      //    그래서 헤드라인은 "있음"으로 뜨는데 **목록은 비어** 보였다.
      const id = [row.incidentId, row.caseId, row.id].find(
        (value): value is string => typeof value === 'string' && value !== '',
      );
      const kind = [row.incidentType, row.caseType].find(
        (value): value is string => typeof value === 'string',
      );
      const title =
        (kind && (LIST_KIND_LABEL[kind] ?? kind)) ??
        [row.title, row.subject, row.summary, row.id].find(
          (value): value is string => typeof value === 'string',
        );
      if (!title) return [];
      const raw = [row.state, row.status, row.severity].find(
        (value): value is string => typeof value === 'string',
      );
      // 🔒 시각이 같은 종류 두 건을 가른다. 지어내지 않고 있는 필드만 쓴다 —
      //    사고는 `startedAt`, 문의는 `openedAt` 이다.
      const openedAt = [row.startedAt, row.openedAt, row.updatedAt].find(
        (value): value is string => typeof value === 'string' && value !== '',
      );
      return [
        {
          // ⚠️ id 가 없으면 제목으로 떨어진다 — 예전 행동이고, 그 때는 링크도 안 붙는다.
          id: id ?? title,
          title,
          detail: raw ? (LIST_STATE_LABEL[raw] ?? raw) : '',
          tone: raw ? (LIST_STATE_TONE[raw] ?? 'neutral') : 'neutral',
          meta: openedAt ? listMoment(openedAt) : undefined,
          href: id && labels.detailPath ? `${labels.detailPath}/${id}` : undefined,
        },
      ];
    }),
  };
}

/**
 * 접수 시각 — 서울 기준.
 *
 * ⚠️ 브라우저 기본 시간대로 그리면 보는 사람마다 다른 시각이 뜨고, 그것은
 *    사고·문의처럼 **시간이 근거가 되는** 화면에서 위험하다.
 */
function listMoment(iso: string): string | undefined {
  return displayDateTime(iso) ?? undefined;
}

/** F10 캠페인 기회 — 데모 `W-CAMP`. */
/**
 * 제외 인원 한 줄. 🔒 **0명은 싣지 않는다** — 전부 0인 줄을 띄우면 "제외된 사람이
 * 있다" 는 인상만 남고 정보는 없다.
 */
function excludedAudience(value: unknown): string | null {
  const counts = record(value);
  if (!counts) return null;
  const parts = Object.entries(counts).flatMap(([reason, count]) =>
    typeof count === 'number' && count > 0
      ? [`${audienceExclusionLabel(reason)} ${count.toLocaleString('ko-KR')}명`]
      : [],
  );
  return parts.length > 0 ? parts.join(' · ') : null;
}

/**
 * 단위가 섞여 점주 확인으로 열 수 있는 재고 사실만 읽는다.
 *
 * 🔒 단위가 하나이거나, 정책 단위와 어긋난 줄이 있거나, 구성 지문이 없으면 `undefined` 다.
 *    정책 단위와 어긋난 줄은 환산 규칙이 없어 확인으로 열 수 없고, 지문이 없는 옛 기회는
 *    확인할 구성을 알 수 없다.
 */
function mixedUnitsOf(facts: Record<string, unknown> | null): MixedUnits | undefined {
  if (!facts || facts.inventory_summable !== false) return undefined;
  const fingerprint = facts.inventory_unit_fingerprint;
  const totals = record(facts.inventory_totals_by_unit);
  if (typeof fingerprint !== 'string' || !/^[0-9a-f]{64}$/.test(fingerprint) || !totals) {
    return undefined;
  }
  if (Array.isArray(facts.inventory_unsummable_skus) && facts.inventory_unsummable_skus.length > 0) {
    return undefined;
  }
  const entries = Object.entries(totals).filter(
    (entry): entry is [string, number] => typeof entry[1] === 'number',
  );
  if (entries.length < 2) return undefined;
  return { fingerprint, totalsByUnit: Object.fromEntries(entries) };
}

export function parseCampaignView(payload: unknown): FeatureView | null {
  const data = record(record(payload)?.data);
  if (!data) return null;
  const notes: FeatureViewNote[] = [];
  if (typeof data.candidate_window === 'string') {
    notes.push({ label: '후보 시간대', value: campaignWindowLabel(data.candidate_window) });
  }
  // 🔒 인과 주장 허용 여부를 감춘 채 "이걸 하면 매출이 오른다"로 읽히게 두지 않는다.
  if (data.causal_claim_allowed === false) {
    notes.push({ label: '해석 한계', value: '상관만 관찰됨 — 인과로 읽지 마세요' });
  }
  // 🔴 **여유 수량과 제외 인원을 백엔드가 세어 보내는데 읽는 곳이 0건이었다**
  //    (PLAN_54 C7 Phase 6, 실측 2026-08-23). 그래서 점주는 *"동의한 고객이 없습니다"*
  //    만 보고 몇 명이 왜 빠졌는지 알 수 없었다 — 다음에 무엇을 할지 정할 수가 없다.
  if (typeof data.demand_gap_units === 'number') {
    notes.push({ label: '여유 수량', value: `${data.demand_gap_units.toLocaleString('ko-KR')}개`, tile: true });
  }
  const excluded = excludedAudience(data.excluded_counts_by_reason);
  if (excluded) notes.push({ label: '보낼 수 없는 고객', value: excluded });
  // 🔴 **같은 병이 여기에도 있었다.** 계약값은
  //    `recommend_campaign | observe_only | do_not_campaign | insufficient_data`
  //    (`campaign_opportunity.py:10`) 인데 `'recommended'` 와 비교하고 있었다 —
  //    존재하지 않는 값이라 이 화면도 **영원히** "근거가 부족합니다" 였다.
  //    한 파일에서 두 번 나왔다는 건 우연이 아니라 **어휘를 손으로 옮겨 적었다**는 뜻이다.
  //
  // 🔴 **그리고 고친 뒤에도 절반만 맞았다** (2026-08-23 정정). 나머지 셋을 한 문장으로
  //    접었는데 *"근거가 부족"* 이 참인 것은 `insufficient_data` 하나뿐이다.
  //    `do_not_campaign` 은 근거가 충분한데 **막는 사유**가 있는 것이고(불만율·
  //    수신거부율 포함), 그것을 "데이터가 없다" 로 읽으면 점주는 데이터를 채우려
  //    든다 — 정확히 반대 방향이다.
  const outcome = data.outcome;
  const mixedUnits =
    outcome === 'recommend_campaign' ? mixedUnitsOf(record(data.facts)) : undefined;
  if (mixedUnits) {
    notes.push({
      label: '재고 단위',
      value: `${mixedUnitSummary(mixedUnits.totalsByUnit)} — ${REFERENCE_ONLY_TEXT}`,
    });
  }
  const plan: CampaignPlanContext = {
    opportunityId: typeof data.id === 'string' && data.id ? data.id : null,
    recommended: outcome === 'recommend_campaign',
    ...(mixedUnits ? { mixedUnits } : {}),
  };
  if (outcome !== 'recommend_campaign') {
    return {
      status: 'insufficient',
      headline: campaignOutcomeHeadline(outcome),
      reasons: strings(data.reasons).map(campaignReasonLabel),
      notes,
      items: [],
      plan,
    };
  }
  return {
    status: 'ready',
    headline: campaignOutcomeHeadline(outcome),
    reasons: [],
    notes,
    plan,
    // 🔒 한계는 **완료가 아니다.** 추천을 어디까지 믿어야 하는지를 말하는 줄이라
    //    초록으로 그리면 "확인된 사실"로 읽힌다.
    items: strings(data.limitations).map((limit) => ({
      id: limit,
      title: campaignLimitationLabel(limit),
      detail: '',
      tone: 'neutral' as const,
    })),
  };
}
