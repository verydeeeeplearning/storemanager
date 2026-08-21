/**
 * 기능 5+ 상세 화면이 쓰는 **내부 어휘 → 사람 말** (2026-08-21).
 *
 * 🔴 왜 지금 생겼나: 이 화면들은 원래 **403** 이라 아무도 본문을 보지 못했다
 *    (로컬 점주 신원이 매장 하나에 묶여 있었다 — `run_local_dev_api.py` 참조).
 *    그 고정을 풀어 화면이 열리자, 뒤에 있던 것이 드러났다:
 *
 *        🔒 매장 정보 없음: annual_revenue_krw
 *        제외된 비용 — labor · rent · utilities · payment_fees · …
 *        🔒 근거 없음: forecast_quality_missing
 *
 *    **문을 열어 두고 뒤에 내부 식별자를 두면 고친 것이 아니다.**
 *
 * 🔒 **어휘는 백엔드에서 세어 옮겼다** — 지어내지 않았다. 출처:
 *    · `finance.py` `_EXCLUDED_COSTS` (8) · `finance.py` `missing.append` 4형태
 *    · `grants.py` `DossierFactField` (4)
 *    · `domain/services/campaign_opportunity.py` `required` 11개 + 판정 사유 11개
 *    동기화는 `feature-vocab.test.ts` 가 **파이썬 원본을 읽어** 강제한다.
 *
 * 🔒 **모르는 값은 버리지 않는다.** 조용히 감추면 무엇이 막고 있는지 사라지고, 그건
 *    빈 화면과 구별되지 않는다. 대신 **원문을 괄호에 넣어** 남긴다 — 사람에게는 읽을
 *    문장을, 우리에게는 진단 근거를 준다.
 */

/** `finance.py::_EXCLUDED_COSTS` — 마진에서 **빠진** 비용. */
const EXCLUDED_COST_LABEL: Record<string, string> = {
  labor: '인건비',
  rent: '임대료',
  utilities: '공과금',
  payment_fees: '결제 수수료',
  delivery_fees: '배달 수수료',
  tax: '세금',
  depreciation: '감가상각',
  settlement_adjustments: '정산 조정',
};

/** `grants.py::DossierFactField` — 지원사업 매칭이 요구하는 매장 정보. */
const STORE_FACT_LABEL: Record<string, string> = {
  biz_type: '업종',
  region: '지역',
  annual_revenue_krw: '연 매출',
  employee_count: '직원 수',
};

/**
 * `campaign_opportunity.py` — 캠페인 판정 사유.
 *
 * 앞 11개는 `required` 딕셔너리의 `<field>_missing`, 뒤는 판정 분기가 붙이는 사유다.
 */
const CAMPAIGN_REASON_LABEL: Record<string, string> = {
  forecast_quality_missing: '수요 예측 정확도를 아직 모릅니다',
  forecast_freshness_missing: '수요 예측이 언제 것인지 모릅니다',
  expected_demand_missing: '예상 수요가 없습니다',
  capacity_missing: '처리 가능 수량이 없습니다',
  inventory_availability_missing: '재고 여유를 모릅니다',
  direct_cost_margin_floor_missing: '최소 마진 기준을 모릅니다',
  consented_audience_missing: '연락에 동의한 고객 수를 모릅니다',
  quiet_hours_missing: '발송 금지 시간대를 모릅니다',
  budget_missing: '캠페인 예산을 모릅니다',
  recent_complaint_rate_missing: '최근 불만 비율을 모릅니다',
  recent_opt_out_rate_missing: '최근 수신거부 비율을 모릅니다',
  forecast_stale: '수요 예측이 오래됐습니다',
  forecast_quality_below_threshold: '수요 예측 정확도가 기준에 못 미칩니다',
  inventory_constraint: '재고가 부족합니다',
  direct_cost_margin_floor_not_met: '마진이 최소 기준에 못 미칩니다',
  no_consented_audience: '연락에 동의한 고객이 없습니다',
  quiet_hours_blocked: '지금은 발송 금지 시간대입니다',
  budget_unavailable: '쓸 수 있는 예산이 없습니다',
  complaint_rate_too_high: '최근 불만이 많아 보류합니다',
  opt_out_rate_too_high: '최근 수신거부가 많아 보류합니다',
  demand_gap_below_threshold: '여유 수량이 적어 관찰만 합니다',
  deterministic_gates_passed: '모든 기준을 통과했습니다',
};

/**
 * `finance.py` 의 `missing.append` 4형태.
 *
 * ⚠️ 셋은 **행 id 가 붙는다**(`sales.row:<uuid>.…`). 통째로 대조하면 영원히 안 맞으므로
 *    접두사로 가른다. 행 id 는 점주에게 의미가 없어 문장에 싣지 않는다.
 */
const MARGIN_FIELD_PREFIX: readonly { readonly prefix: string; readonly label: string }[] = [
  { prefix: 'sales.row:', label: '판매 기록에 메뉴 또는 수량이 빠졌습니다' },
  { prefix: 'menu_cost.row:', label: '메뉴 원가가 아직 입력되지 않았습니다' },
  { prefix: 'recipe_or_menu_cost:', label: '레시피 또는 메뉴 원가가 없습니다' },
];

const MARGIN_FIELD_LABEL: Record<string, string> = {
  sales: '판매 기록이 아직 없습니다 (POS 연동 또는 직접 입력)',
};

/** 🔒 모르는 값은 감추지 않고 **원문을 남긴다** — 진단 근거가 사라지면 빈 화면과 같다. */
function unknown(raw: string): string {
  return `확인이 필요합니다 (${raw})`;
}

export function excludedCostLabel(cost: string): string {
  // `menu:<id>` 는 제외된 **메뉴**라 비용 어휘가 아니다(`finance.py:627`).
  if (cost.startsWith('menu:')) return '일부 메뉴 제외';
  return EXCLUDED_COST_LABEL[cost] ?? unknown(cost);
}

export function storeFactLabel(fact: string): string {
  return STORE_FACT_LABEL[fact] ?? unknown(fact);
}

export function campaignReasonLabel(reason: string): string {
  return CAMPAIGN_REASON_LABEL[reason] ?? unknown(reason);
}

export function marginFieldLabel(field: string): string {
  const matched = MARGIN_FIELD_PREFIX.find((entry) => field.startsWith(entry.prefix));
  if (matched) return matched.label;
  return MARGIN_FIELD_LABEL[field] ?? unknown(field);
}

/** 센서가 대조하는 표면. 🔒 여기서 재구성하지 않고 **위 상수를 그대로** 내보낸다. */
export const VOCAB_FOR_TEST = {
  excludedCosts: EXCLUDED_COST_LABEL,
  storeFacts: STORE_FACT_LABEL,
  campaignReasons: CAMPAIGN_REASON_LABEL,
  marginFields: MARGIN_FIELD_LABEL,
  marginPrefixes: MARGIN_FIELD_PREFIX,
} as const;
