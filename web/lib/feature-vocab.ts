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

import { ROLE_LABEL } from './role-label';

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
 * `grants.py::MatchStatus` (= `grant_match.EligibilityRuleStatus`) — **요건 판정**.
 *
 * 🔴 **"요건 충족" 은 이 값이 말할 수 있는 것이 아니다** (실측 2026-08-23). 같은 봉투가
 *    `forbidden_claims` 에 `eligibility_confirmed` 를 실어 보낸다 — *"적격이 확인됐다"*
 *    고 말하지 말라는 뜻이다. 그런데 화면은 `pass` 를 **'요건 충족' + 초록 완료 배지**로
 *    그리고 있었다. 백엔드가 금지한 주장을 화면이 그대로 하고 있었던 것이다.
 *
 * 🔒 `pass` 가 실제로 뜻하는 것은 **"우리가 확인할 수 있는 네 가지 조건에서 걸리는 게
 *    없다"** 뿐이다. `explain_eligibility` 는 공고에 조건이 **적혀 있지 않으면** 그 항목을
 *    `pass` 로 센다(`if not allowed: status = "pass"`) — 즉 조건이 하나도 기재되지 않은
 *    공고는 매장 정보를 하나도 몰라도 `pass` 다. 그 사실을
 *    `test/unit/mon/test_grant_eligibility_honesty.py` 가 고정한다.
 */
const GRANT_ELIGIBILITY_LABEL: Record<string, string> = {
  pass: '걸리는 조건 없음',
  fail: '조건에 맞지 않음',
  unknown: '확인 필요 — 공고 조건 또는 매장 정보 부족',
};

/**
 * `grant.RequirementOutcome` - 점주가 공고 원문을 읽고 고른 **요건 확인 결과** (P71-F030 후보 3).
 *
 * 🔒 세 값이 계약의 전부다. '판단할 수 없다' 는 값은 없다 - 기록이 없는 상태가 곧 그 뜻이다.
 */
const GRANT_REQUIREMENT_OUTCOME_LABEL: Record<string, string> = {
  met: '충족',
  not_met: '충족하지 못함',
  not_applicable: '해당 없음',
};

/**
 * `grants.py` 의 `draft_block_reasons` · `preparation_block_reasons` — **준비 차단 사유**.
 *
 * 🔒 **요건 판정과 다른 질문이다.** 위 표는 *"이 매장이 공고 조건에 맞는가"*, 이 표는
 *    *"우리가 지금 서류 초안을 만들 수 있는가"* 에 답한다. 조건에 맞아도 공고 정보가
 *    오래됐거나 해석 신뢰도가 낮으면 준비는 막힌다 — 그때 화면이 요건 판정만 보여 주면
 *    점주는 **초록을 보고 지원할 수 있다고 읽는다.**
 *
 * ⚠️ 두 어휘가 한 곳에서 만난다: 준비 차단 사유에 `eligibility_fail`·`eligibility_unknown`
 *    이 **섞여 들어온다**(`f"eligibility_{assessment.status}"`). 그래서 같은 사실이 두 번
 *    다른 말로 나올 수 있고, 화면은 그 중복을 접어서 보여 준다.
 *
 * 🔒 `missing_*` 는 `_freshness` 가 붙이는 접두사형이다(`extracted_at`·`ttl_days`).
 */
const GRANT_BLOCK_REASON_LABEL: Record<string, string> = {
  eligibility_fail: '매장 조건이 공고 조건과 다릅니다',
  eligibility_unknown: '공고 조건 또는 매장 정보가 부족해 판정하지 못했습니다',
  grant_requirements_unconfirmed:
    '공고에서 자격 조건을 확인하지 못했습니다. 공고 원문에서 직접 확인해 주세요',
  deadline_missing_or_invalid: '마감일을 읽지 못했습니다',
  source_stale_or_unversioned: '공고 정보가 오래됐습니다',
  confidence_below_draft_threshold: '공고 해석의 신뢰도가 낮습니다',
  deadline_passed: '이미 마감됐습니다',
  missing_extracted_at: '공고를 언제 수집했는지 알 수 없습니다',
  missing_ttl_days: '공고 정보의 유효기간을 알 수 없습니다',
};
/**
 * `grant_dossier.DossierState` — **서류 준비가 지금 어디까지 왔는가** (C9 Phase 5).
 *
 * 🔒 이 아홉 개는 준비실의 전부다. 하나라도 라벨이 없으면 그 상태에 있는 점주만
 *    영문 코드를 본다 — 그리고 그런 상태일수록 드물어서 오래 안 들킨다.
 */
const DOSSIER_STATE_LABEL: Record<string, string> = {
  matched_candidate: '준비 시작',
  facts_needed: '매장 정보가 더 필요합니다',
  dossier_researching: '자료를 모으는 중입니다',
  draft_ready: '초안이 나왔습니다 — 검토해 주세요',
  ready_for_user_submission: '검토 끝 — 이제 직접 접수하시면 됩니다',
  submitted_manually: '접수했다고 기록하셨습니다',
  supplement_requested: '보완 요청을 받았습니다',
  result_recorded: '결과가 기록됐습니다',
  cancelled: '중단했습니다',
};

/**
 * 봉투의 `available_actions` — **지금 할 수 있는 일**.
 *
 * 🔴 이 목록은 **백엔드가 계산해서** 보낸다(`_dossier_envelope` 의 `actions`). 화면이
 *    상태를 보고 스스로 판단하면, 판단이 갈리는 순간 100% 실패하는 버튼이 생긴다 —
 *    이 레포가 동의 철회에서 이미 겪은 모양이다(점주에게만 보이는 실패).
 */
const DOSSIER_ACTION_LABEL: Record<string, string> = {
  prepare_next_round: '새 준비 회차 시작하기',
  answer_safe_facts: '매장 정보 채우기',
  select_approved_document: '제출할 서류 고르기',
  review_for_manual_submission: '초안 검토하고 접수 준비 끝내기',
  record_manual_submission: '접수했다고 기록하기',
  record_supplement_request: '보완 요청 기록하기',
  cancel: '준비 중단하기',
};

/** `DossierResultDTO.outcome` — 지원 결과. */
const DOSSIER_OUTCOME_LABEL: Record<string, string> = {
  awarded: '선정',
  rejected: '미선정',
  withdrawn: '철회',
  unknown: '아직 모름',
};

/**
 * `deep_agent_jobs.status` — 자료를 모으는 **에이전트 작업**의 상태.
 *
 * ⚠️ 이 값은 사람이 고친 것이 아니라 기계가 남긴 것이다. `failed`·`timed_out`·
 *    `budget_exhausted` 를 "실패" 한 단어로 뭉치지 않는다 — 점주가 다시 시도하면 되는지,
 *    기다려야 하는지, 우리에게 말해야 하는지가 갈린다.
 */
const DOSSIER_JOB_STATUS_LABEL: Record<string, string> = {
  queued: '차례를 기다리는 중',
  running: '자료를 모으는 중',
  completed: '자료 수집 완료',
  failed: '자료 수집이 실패했습니다',
  cancelled: '자료 수집을 중단했습니다',
  timed_out: '자료 수집이 시간 안에 끝나지 않았습니다',
  budget_exhausted: '이번 달 처리 한도를 다 썼습니다',
};

const DOSSIER_REJECTION_REASON_LABEL: Record<string, string> = {
  case_binding_mismatch: '조사 결과가 이 준비실과 맞지 않습니다',
  schema_mismatch: '조사 결과의 서식이 맞지 않습니다',
  storage_binding_mismatch: '조사 결과의 저장 위치를 확인할 수 없습니다',
  content_digest_mismatch: '저장된 초안이 조사 결과 기록과 맞지 않습니다',
  draft_schema_invalid: '초안의 필수 항목이나 서식이 맞지 않습니다',
  evidence_binding_mismatch: '초안의 항목과 승인한 근거가 맞지 않습니다',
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
 * 캠페인이 **추천될 때** 함께 나오는 한계 문구 (`growth.py` 의 `limitations`).
 *
 * 🔴 라벨러를 거치지 않아 영문 snake_case 가 그대로 떴다(2026-08-21 실측):
 *    `capacity_uses_forecast_peak_units_as_a_local_proxy` …
 *    하필 이 넷은 **추천을 어디까지 믿어야 하는지**를 말하는 문장이라, 읽히지 않으면
 *    추천만 남고 단서가 사라진다 — 이 제품이 가장 피하려는 모양이다.
 *
 * 🔒 `사유`(추천 못 할 이유)와 `한계`(추천하되 이만큼만)는 **다른 어휘**다. 한 맵에
 *    섞으면 어느 쪽이 빠졌는지 알 수 없어진다.
 */
/**
 * F10 판정 결과 네 가지 — `campaign_opportunity.CAMPAIGN_OUTCOMES` (PLAN_54 C7 Phase 1).
 *
 * 🔴 **셋을 한 문장으로 접고 있었다** (실측 2026-08-23). `recommend_campaign` 이 아니면
 *    전부 *"지금은 캠페인을 추천할 근거가 부족합니다"* 였는데, 그 말이 참인 것은
 *    `insufficient_data` 하나뿐이다:
 *
 *    · `do_not_campaign` — 근거는 **충분하고** 막는 사유가 있다(재고·마진·수신거부율 …)
 *    · `observe_only`    — 데이터는 멀쩡하고 **여유 수량이 적을** 뿐이다
 *
 *    셋에서 점주가 할 일이 서로 다른데 화면은 같은 말을 했다. 특히 `do_not_campaign` 의
 *    사유에는 불만율·수신거부율처럼 **보내면 안 되는 신호**가 섞여 있어, "데이터가 없다"
 *    로 읽히면 점주는 데이터를 채우려 든다 — 정확히 반대 방향이다.
 */
const CAMPAIGN_OUTCOME_HEADLINE: Record<string, string> = {
  recommend_campaign: '추천 가능한 캠페인 기회',
  observe_only: '지금은 관찰만 권합니다 — 여유 수량이 기준에 못 미칩니다.',
  do_not_campaign: '지금은 캠페인을 보내지 않는 편이 좋습니다.',
  insufficient_data: '지금은 캠페인을 추천할 근거가 부족합니다.',
};

/**
 * ⚠️ 인자를 `unknown` 으로 받는다 — **모양 검사가 여기 안에 있어야** 하기 때문이다.
 *    호출층에서 `typeof data.outcome === 'string'` 을 쓰면 `test_feature_view_vocabulary_parity`
 *    가 그 `'string'` 을 **비교하는 계약값**으로 읽고 빨개진다(실측 2026-08-23).
 *    그 센서를 넣는 쪽이 맞다 — 누군가 없는 값과 비교해 화면을 통째로 비우는 사고를
 *    이미 두 번 잡았다. 센서를 피하지 말고 **모양을 맞추는다.**
 */
export function campaignOutcomeHeadline(outcome: unknown): string {
  // 🔒 모르는 결과를 **추천으로 접지 않는다.** 판단할 수 없으면 판단하지 않았다고 말한다.
  const known = typeof outcome === 'string' ? CAMPAIGN_OUTCOME_HEADLINE[outcome] : undefined;
  return known ?? '캠페인 판정을 읽지 못했습니다.';
}

const CAMPAIGN_LIMITATION_LABEL: Record<string, string> = {
  capacity_uses_forecast_peak_units_as_a_local_proxy:
    '처리 가능 수량은 예측 피크값을 대신 쓴 근사치입니다',
  direct_cost_margin_is_not_operating_profit: '여기의 마진은 영업이익이 아닙니다 (직접원가 기준)',
  budget_is_revalidated_against_exact_plan_offer_facts: '예산은 실제 발송안에서 다시 확인합니다',
  preview_only_no_external_dispatch: '미리보기까지만 — 외부로 발송하지 않습니다',
};

/**
 * 캠페인을 **보낼 수 없는** 고객의 사유 (`CAMPAIGN_AUDIENCE_EXCLUSIONS`).
 *
 * 🔴 백엔드가 사람 수까지 세어 실어 보내는데 **읽는 곳이 0건**이었다. 점주는
 *    *"동의한 고객이 없습니다"* 만 보고 몇 명이 왜 빠졌는지 알 수 없었다 — 그러면
 *    다음에 무엇을 해야 할지(동의를 받을지, 한도를 기다릴지) 정할 수가 없다.
 */
const AUDIENCE_EXCLUSION_LABEL: Record<string, string> = {
  consent_missing_or_revoked: '연락 동의 없음',
  opted_out: '수신거부',
  frequency_cap_reached: '최근에 이미 보냄',
};

export function audienceExclusionLabel(reason: string): string {
  return AUDIENCE_EXCLUSION_LABEL[reason] ?? unknown(reason);
}

export function campaignLimitationLabel(limitation: string): string {
  return CAMPAIGN_LIMITATION_LABEL[limitation] ?? unknown(limitation);
}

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

/**
 * `MarginLineDTO.zone` — 이 메뉴가 **적자인가**.
 *
 * 🔴 백엔드가 메뉴마다 이 판정을 내는데 화면이 읽지 않았다(PLAN_54 C2 Phase 1). 점주가
 *    마진 화면을 여는 이유가 *"어느 메뉴가 적자인가"* 인데, 목록은 이름과 금액만 보여줬다 —
 *    적자 메뉴를 찾으려면 금액을 하나씩 눈으로 훑어야 했다.
 */
const MARGIN_ZONE_LABEL: Record<string, string> = {
  loss: '적자',
  thin: '마진 얇음',
  healthy: '정상',
};

/**
 * `MarginReadModelDTO.totals_scope` — **합계가 무엇을 덮는가.**
 *
 * 🔒 입력이 빠진 줄이 있으면 합계는 그 줄을 뺀 값이다. 그것을 말하지 않으면 점주는
 *    부분 합계를 전체 매출로 읽는다 — 틀린 숫자보다 나쁜 것은 틀린 줄 모르는 숫자다.
 */
const TOTALS_SCOPE_LABEL: Record<string, string> = {
  all_priced_sales: '가격이 있는 판매 전체',
  included_lines_only: '입력이 갖춰진 메뉴만 (빠진 메뉴는 합계에서 제외)',
  unavailable: '합계를 낼 수 없음',
};

/**
 * `MarginReadModelDTO.accuracy_warnings` — **이 숫자를 어디까지 믿을 것인가.**
 *
 * ⚠️ 한 형태는 메뉴 id 가 뒤에 붙는다(`…:<menu_id>`). 통째로 대조하면 영원히 안 맞으므로
 *    접두사로 가른다 — `marginFieldLabel` 이 같은 규칙을 쓴다.
 */
const MARGIN_WARNING_PREFIX: readonly { readonly prefix: string; readonly label: string }[] = [
  {
    prefix: 'sales_amount_differs_from_configured_price:',
    label: '기록된 판매 금액이 설정된 판매가와 다릅니다',
  },
  {
    // 🔴 PLAN_56 Phase 3 — 부자재·포장 합이 판매가를 넘으면 거의 확실히 자릿수 실수다
    //    (4,500원짜리 커피의 컵이 45,000원일 수 없다). 그 줄은 공헌이익 칸이 **비는데**,
    //    왜 비었는지를 말하지 않으면 점주는 자기가 넣은 값이 어디 갔는지 알 수 없다.
    prefix: 'variable_cost_exceeds_sell_price:',
    label: '부자재·포장 금액이 판매가보다 큽니다 — 단위(원/천원)를 확인해 주세요',
  },
];

const MARGIN_WARNING_LABEL: Record<string, string> = {
  incomplete_inputs_totals_cover_included_lines_only:
    '입력이 빠진 메뉴가 있어 합계가 일부만 덮습니다',
  // 🔴 이 둘은 `warnings.append` 가 아니라 `warnings.extend(f"stale_{kind}_input" …)` 로
  //    만들어진다. 처음 만든 센서가 `append` 만 읽어 **놓쳤다** — 이 레포의
  //    *"grep 모양의 결론"* 과 같은 모양이다. 센서를 넓히고 라벨을 채웠다.
  //    하필 이 둘이 *"이 숫자 언제 것이냐"* 에 답하는 값이다.
  stale_sales_input: '판매 기록이 오래됐습니다',
  stale_menu_costs_input: '메뉴 원가가 오래됐습니다',
};

export function marginZoneLabel(zone: string): string {
  return MARGIN_ZONE_LABEL[zone] ?? unknown(zone);
}

export function totalsScopeLabel(scope: string): string {
  return TOTALS_SCOPE_LABEL[scope] ?? unknown(scope);
}

export function marginWarningLabel(warning: string): string {
  const matched = MARGIN_WARNING_PREFIX.find((entry) => warning.startsWith(entry.prefix));
  if (matched) return matched.label;
  return MARGIN_WARNING_LABEL[warning] ?? unknown(warning);
}

/** 🔒 모르는 값은 감추지 않고 **원문을 남긴다** — 진단 근거가 사라지면 빈 화면과 같다. */
function unknown(raw: string): string {
  return `확인이 필요합니다 (${raw})`;
}

export function excludedCostLabel(cost: string): string {
  // `menu:<id>` 는 제외된 **메뉴**라 비용 어휘가 아니다(`finance.py:627`).
  if (cost.startsWith('menu:')) return '일부 메뉴 제외';
  return EXCLUDED_COST_LABEL[cost] ?? unknown(cost);
}

/**
 * 근거 참조(`<출처>:<행 id>`) → **무엇의 기록인지** (PLAN_56 Phase 2).
 *
 * 🔴 마진 상세가 `menu_cost:c93d3fef-…-825b0a7c52dc` 를 화면에 그대로 찍고 있었다
 *    (실측 2026-08-25 캡처). 이 규칙은 레포에 이미 있었다 — `marginFieldLabel` 이
 *    같은 이유로 행 id 를 떼어낸다. 새 화면이 그것을 몰랐을 뿐이다.
 *
 * 🔒 **짧게 줄여서 싣지도 않는다.** 규칙의 근거가 *"점주에게 의미가 없다"* 이므로
 *    여섯 글자로 줄인다고 의미가 생기지 않는다. 추적은 서버 기록의 몫이다.
 *
 * 🔒 모르는 출처는 **종류를 남긴다** — 조용히 버리면 무엇을 근거로 삼았는지가
 *    사라지고, 근거가 없는 화면과 구별되지 않는다.
 */
const EVIDENCE_SOURCE_LABEL: Record<string, string> = {
  menu_cost: '메뉴 원가 기록',
  menu_costs: '메뉴 원가 기록',
  recipe: '레시피 기록',
  recipes: '레시피 기록',
  sales: '판매 기록',
  pos_sales: 'POS 판매 기록',
};

/**
 * 원가 기준(`cost_basis_kind`) → *어떻게 계산했나* (PLAN_56 Phase 2).
 *
 * ⚠️ 바로 옆의 `evidenceRefLabel` 과 **다른 질문에 답한다.** 기준은 계산 방법이고
 *    근거는 그 값이 담긴 기록이다. `cost_input_ref` 는 기준이 무엇이든 항상
 *    `menu_cost:` 로 오므로(`finance.py:704`), 둘을 같은 어휘로 적으면 화면이
 *    *"레시피인데 메뉴 원가표"* 처럼 스스로 모순돼 보인다.
 */
const COST_BASIS_LABEL: Record<string, string> = {
  recipe: '레시피 계산',
  menu_cost: '직접 입력',
};

export function costBasisLabel(kind: string): string {
  return COST_BASIS_LABEL[kind] ?? unknown(kind);
}

export function evidenceRefLabel(ref: string): string {
  const trimmed = ref.trim();
  if (trimmed === '') return '기록 없음';
  // 🔒 **첫 콜론에서만** 자른다 — 행 id 안에 콜론이 있어도 출처가 쪼개지지 않는다.
  const cut = trimmed.indexOf(':');
  const source = cut < 0 ? trimmed : trimmed.slice(0, cut);
  return EVIDENCE_SOURCE_LABEL[source] ?? unknown(source);
}

/**
 * 위임 정책의 **한도** 키 → 사람 말 + 단위 (PLAN_56 Phase 4).
 *
 * 🔴 `thresholds` 와 `a1_bundle_limits` 는 백엔드가 계속 보내고 있었는데 화면에
 *    한 번도 뜨지 않았다 — *저장 payload 를 되돌려 보낼 때만* 읽혔다. 점주가
 *    *"어디까지 맘대로 하나"* 를 판단하는 데 가장 필요한 숫자가 그것이다.
 *
 * 🔒 이 두 맵은 계약상 **자유 키**(`Record<string, number>`)다. 백엔드에 이 키를
 *    소비하는 코드가 없으므로(전 트리 grep 0) **여기 사전과 시드가 유일한 정본**이다.
 *    그래서 `test/harness/test_policy_vocabulary_parity.py` 가 둘을 맞물려 고정한다 —
 *    한쪽만 고치면 화면에 영문 키가 뜬다.
 *
 * 🔒 모르는 키는 **버리지 않는다.** 조용히 사라지면 *"한도가 없다"* 로 읽히는데,
 *    사전에 없는 것과 값이 없는 것은 다른 사실이다.
 */
const POLICY_LIMIT: Record<string, { label: string; unit: string }> = {
  margin_drop_pp: { label: '표준 대비 마진율 하락', unit: '%p' },
  menu_review_count: { label: '한 번에 검토할 메뉴 수', unit: '개' },
  checklist_miss_count: { label: '체크리스트 미이행 건수', unit: '건' },
  stockout_hours: { label: '품절까지 남은 시간', unit: '시간' },
  order_amount_krw: { label: '1회 발주 금액', unit: '원' },
  order_line_count: { label: '1회 발주 품목 수', unit: '품목' },
  audience_size: { label: '캠페인 대상 인원', unit: '명' },
  response_hours: { label: '문의 응답 기한', unit: '시간' },
};

export function policyLimitLabel(key: string): string {
  return POLICY_LIMIT[key]?.label ?? unknown(key);
}

/** 🔒 금액은 자릿수 구분 없이는 못 읽는다 — `300000` 과 `3000000` 이 눈에 같다. */
export function policyLimitValue(key: string, value: number): string {
  return `${value.toLocaleString('ko-KR')}${POLICY_LIMIT[key]?.unit ?? ''}`;
}

/** 요약 발송 주기 (`digest_schedule`). */
const DIGEST_SCHEDULE_LABEL: Record<string, string> = {
  immediate: '생기는 즉시',
  daily_09: '매일 오전 9시',
  daily_18: '매일 오후 6시',
  weekly_mon_09: '매주 월요일 오전 9시',
  monthly_01_09: '매월 1일 오전 9시',
};

export function digestScheduleLabel(slot: string): string {
  return DIGEST_SCHEDULE_LABEL[slot] ?? unknown(slot);
}

/**
 * 보고 순서 (`escalation_chain`).
 *
 * ⚠️ 이것은 **역할**이지 사람이 아니다. 사람 이름을 여기 넣으면 사람이 바뀔 때마다
 *    정책 version 이 하나씩 늘고, 이력이 조직 변경 로그가 된다.
 */
/*
  🔴 **여기에도 역할 표가 있었다** (리뷰 F-04 를 고치다 센서가 찾아냈다 — 리뷰가 센
     네 벌 밖이다). `owner: '점주'` 라, 보고 순서에 적힌 그 사람을 셸 배지는
     `본사 관리자` 라 부르고 이 목록은 `점주` 라 불렀다.
  🔒 **보고 순서에만 있는 값**(`manager`·`hq`)만 여기 남기고, 멤버십 역할과 겹치는
     키는 단일 출처에 넘긴다. 겹치는 키를 여기 두면 그것이 곧 다섯 번째 표다.
*/
const ESCALATION_ONLY_LABEL: Record<string, string> = {
  manager: '담당자',
  hq: '본사',
};

export function escalationRoleLabel(role: string): string {
  return ESCALATION_ONLY_LABEL[role] ?? ROLE_LABEL[role] ?? unknown(role);
}

/**
 * 지원사업 공고를 **어디서 가져왔는가** (리뷰 Z-01).
 *
 * 🔴 `출처: bizinfo` · `출처 종류: official_api` 가 그대로 떠 있었다. 이 화면은
 *    *"이 공고를 믿어도 되는가"* 를 판단하라고 출처를 적는 자리인데, 판단에
 *    쓸 수 없는 글자를 적고 있었으니 줄이 통째로 무의미했다.
 * 🔒 값의 정본은 `src/domain/value_objects/grant_source.py` 의 `GRANT_SOURCES`
 *    (`bizinfo`·`kstartup`·`local_crawl`)와 그 `source_type` 이다.
 */
const GRANT_SOURCE_LABEL: Record<string, string> = {
  bizinfo: '기업마당 (정부 공식)',
  kstartup: 'K-스타트업',
  local_crawl: '지자체 공고 수집',
};

export function grantSourceLabel(source: string): string {
  return GRANT_SOURCE_LABEL[source] ?? unknown(source);
}

const GRANT_SOURCE_TYPE_LABEL: Record<string, string> = {
  official_api: '정부 공식 자료',
  driver_normalized: '수집해 정리한 자료',
};

export function grantSourceTypeLabel(sourceType: string): string {
  return GRANT_SOURCE_TYPE_LABEL[sourceType] ?? unknown(sourceType);
}

/**
 * 캠페인 후보 시간대 (리뷰 A-11).
 *
 * 🔴 백엔드가 `14:00-17:00 Asia/Seoul` 을 보내고 화면은 **그대로** 찍었다.
 *    `Asia/Seoul` 은 IANA 시간대 식별자지 사람 말이 아니다.
 * 🔒 이 앱은 전부 서울 기준이므로 시간대를 **지우는 것이 정보 손실이 아니다** —
 *    다른 시간대 값이 오면 그때는 지우지 않고 그대로 남긴다(모르는 것을 감추지
 *    않는다). 그래서 `Asia/Seoul` 만 걷어낸다.
 */
export function campaignWindowLabel(window: string): string {
  const trimmed = window.replace(/\s*Asia\/Seoul\s*$/, '').trim();
  return trimmed === window ? window : `${trimmed} (서울 기준)`;
}

/**
 * 위임 행동 (`allowed_a0_actions`·`forbidden_actions`).
 *
 * 🔴 **여기만 pass-through 다.** 다른 어휘와 달리 이 목록은 점주가 **자기 말로 적는 것**이
 *    대부분이라(*"조회"*, *"이상 표시"*), 모르는 값을 `확인이 필요합니다 (…)` 로 감싸면
 *    점주가 쓴 문장이 오류처럼 보인다.
 *
 * 🔒 다만 **제품이 정한 식별자**는 번역한다. `staff_task_auto_assign` 같은 값이 그대로
 *    뜨면 정책 화면에 내부 식별자가 새는 것이고, 점주는 그것이 무슨 뜻인지 알 수 없다
 *    (PLAN_57 Phase 5).
 */
const POLICY_ACTION_LABEL: Record<string, string> = {
  staff_task_auto_assign: '근무 중인 사람에게 업무 자동 배정',
  accept_schedule_work: '근무표·결원 업무 자동 접수',
  accept_margin_work: '마진 점검 업무 자동 접수',
  accept_grant_work: '지원사업 업무 자동 접수',
  accept_inventory_work: '재고·입고 업무 자동 접수',
  inventory_received_stock_apportion: '기록된 여유 입고의 수요 자동 배정',
  inventory_pending_stock_reallocate: '늦은 주문 미입고 잔량의 다른 기간 수요 자동 배분',
};

export function policyActionLabel(action: string): string {
  return POLICY_ACTION_LABEL[action] ?? action;
}

/** 적용 범위 (`scope_kind`) — *"이 정책이 어디에 걸리나"*. */
const DELEGATION_SCOPE_LABEL: Record<string, string> = {
  TENANT: '전체 매장 · 전체 기능',
  STORE: '이 매장 전체',
  FEATURE: '이 기능 전체',
  STORE_FEATURE: '이 매장의 이 기능',
};

export function delegationScopeLabel(scope: string): string {
  return DELEGATION_SCOPE_LABEL[scope] ?? unknown(scope);
}

export function dossierStateLabel(state: string): string {
  return DOSSIER_STATE_LABEL[state] ?? unknown(state);
}

export function dossierActionLabel(action: string): string {
  return DOSSIER_ACTION_LABEL[action] ?? unknown(action);
}

export function dossierOutcomeLabel(outcome: string): string {
  return DOSSIER_OUTCOME_LABEL[outcome] ?? unknown(outcome);
}

export function dossierJobStatusLabel(status: string): string {
  return DOSSIER_JOB_STATUS_LABEL[status] ?? unknown(status);
}

export function dossierRejectionReasonLabel(reason: string): string {
  return DOSSIER_REJECTION_REASON_LABEL[reason] ?? '초안을 준비실에 연결하지 못했습니다';
}

export function grantEligibilityLabel(status: string): string {
  return GRANT_ELIGIBILITY_LABEL[status] ?? unknown(status);
}

export function grantRequirementOutcomeLabel(outcome: string): string {
  return GRANT_REQUIREMENT_OUTCOME_LABEL[outcome] ?? unknown(outcome);
}

export function grantBlockReasonLabel(reason: string): string {
  return GRANT_BLOCK_REASON_LABEL[reason] ?? unknown(reason);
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
/**
 * F09 사고 심각도 (`IncidentSeverity`) — PLAN_54 C7 Phase 2.
 *
 * 🔴 `S0`·`S1` 은 운영자 은어다. 점주가 그것을 보고 *"지금 달려가야 하나"* 를
 *    판단할 수 없다. 목록은 `state` 가 항상 있어 이 값까지 내려가지 않았지만,
 *    **상세는 이 값을 직접 보여 준다.**
 */
const INCIDENT_SEVERITY_LABEL: Record<string, string> = {
  S0: '즉시 대응 (영업 중단·안전)',
  S1: '급함 (큰 지장)',
  S2: '주의 (부분 지장)',
  S3: '경미 (기록만)',
};

export function incidentSeverityLabel(severity: unknown): string | null {
  return typeof severity === 'string' ? (INCIDENT_SEVERITY_LABEL[severity] ?? severity) : null;
}

/** F08 문의 민감도 (`CustomerCaseSensitivity`). */
const CUSTOMER_SENSITIVITY_LABEL: Record<string, string> = {
  normal: '일반',
  sensitive: '민감 — 공개 답변 전 확인 필요',
  high: '매우 민감 — 사람이 직접 처리',
};

export function customerSensitivityLabel(sensitivity: unknown): string | null {
  return typeof sensitivity === 'string'
    ? (CUSTOMER_SENSITIVITY_LABEL[sensitivity] ?? sensitivity)
    : null;
}

/**
 * 대응 절차가 검토된 것인가 (`IncidentDTO.runbookStatus`).
 *
 * 🔒 `blocked_unreviewed` 는 **절차가 없는 것이 아니라 검토되지 않은 것**이다.
 *    그 둘을 한 말로 적으면 점주는 절차를 만들려 든다 — 필요한 것은 검토다.
 */
const RUNBOOK_STATUS_LABEL: Record<string, string> = {
  reviewed_frozen: '검토된 절차 적용 중',
  blocked_unreviewed: '절차가 아직 검토되지 않음 — 자동 진행 없음',
};

export function runbookStatusLabel(status: unknown): string | null {
  return typeof status === 'string' ? (RUNBOOK_STATUS_LABEL[status] ?? status) : null;
}

/**
 * 사고 상세가 백엔드에서 받아 실는 **하지 않는 일** (`INCIDENT_LIMITATIONS`).
 *
 * 🔴 이 세 줄은 장식이 아니다. 점주가 사고 화면을 보고 *"시스템이 119 에
 *    연락했겠지"* 라고 생각하면, 이 제품이 만들 수 있는 가장 비싼 오해가 된다.
 */
const INCIDENT_LIMITATION_LABEL: Record<string, string> = {
  no_safety_medical_legal_or_insurance_determination:
    '안전·의료·법률·보험 판단을 하지 않습니다',
  no_emergency_service_or_external_contact_execution:
    '119·112 등 긴급 연락을 대신 하지 않습니다 — 사람이 직접 해야 합니다',
  no_physical_device_control: '장비를 끄거나 조작하지 않습니다',
};

export function incidentLimitationLabel(limitation: string): string {
  return INCIDENT_LIMITATION_LABEL[limitation] ?? unknown(limitation);
}

/**
 * 사고 기록의 사건 종류 (`IncidentEventType`, 7종).
 *
 * 🔴 **상태 표를 재활용하지 않는다.** 둘은 네 개가 겹쳐서(`reported`·`acknowledged`·
 *    `resolved`·`reopened`) 한 표로 넘기면 돌아간다 — 그러면 나머지 셋
 *    (`fact_added`·`runbook_step_attested`·`takeover`)이 기록에 **영문으로** 뜨는데,
 *    겹치는 네 개가 먼저 잘 보여서 이상을 느끼기 어렵다. 이 레포가 반복해 경계한
 *    *"한 필드가 두 질문에 답한다"* 의 모양이다.
 */
const INCIDENT_EVENT_LABEL: Record<string, string> = {
  reported: '접수됨',
  fact_added: '사실이 추가됨',
  acknowledged: '확인함',
  runbook_step_attested: '대응 절차 한 단계를 사람이 기록함',
  takeover: '사람이 직접 맡음',
  resolved: '종결',
  reopened: '다시 열림',
};

export function incidentEventLabel(eventType: unknown): string | null {
  return typeof eventType === 'string' ? (INCIDENT_EVENT_LABEL[eventType] ?? eventType) : null;
}

/**
 * F07 재고 경고 (`inventory_status()` 의 `warnings`, 3종) — PLAN_54 C8 Phase 1.
 *
 * 🔴 **`blocked` 하나가 서로 다른 세 사정을 덮고 있었다.** 목록의 상태 라벨은
 *    *"판단 불가 — 발주 정책 없음"* 인데, 정책이 **있는데도** `blocked` 이 되는 길이
 *    둘 더 있다: 재고 단위가 정책 단위와 달라 환산하지 못하는 경우, 그리고 재고
 *    기록이 정책의 신선도 한도를 넘긴 경우. 그 둘에게 *"정책이 없다"* 고 말하면
 *    점주는 이미 있는 정책을 다시 만들러 간다 — **틀린 안내는 빈 화면보다 나쁘다.**
 *
 * 🔒 진짜 사정은 응답의 `warnings` 가 처음부터 싣고 있었고 **읽는 곳이 0장**이었다.
 */
const INVENTORY_WARNING_LABEL: Record<string, string> = {
  policy_missing: '발주 정책이 없어 판단하지 못했습니다',
  unit_conversion_unavailable: '재고 단위가 발주 정책의 단위와 달라 환산할 수 없습니다',
  inventory_stale: '재고 기록이 오래돼 지금 값으로 보기 어렵습니다',
  supplier_confirmation_pending: '수락을 아직 확인하지 못한 주문 물량이 있습니다. 같은 물량을 다시 주문하기 전에 공급 상태를 확인합니다',
  supply_unit_conversion_unavailable: '남은 주문 물량을 현재 품목 단위로 환산할 근거가 없습니다. 이 물량을 빼고 새 주문을 계산하지 않습니다',
  supplier_delivery_discrepancy: '입고 수량에 차이가 있습니다. 남은 주문을 취소로 보지 않고 공급 상태를 다시 확인해야 합니다',
  supplier_delivery_timing_unverified: '계산 기간과 맞지 않거나 예정일을 모르거나 지연된 물량이 있습니다. 주문 점유는 유지하지만 이번 기간에 쓸 물량으로 확정하지 않습니다',
  forecast_horizon_unavailable: '발주 계산 기간을 날짜로 정할 수 없습니다. 발주 정책의 기간을 확인합니다',
  inclusion_unknown: '늦게 기록된 입고·사용량이 실사에 포함됐는지 확인되지 않았습니다. 재고를 다시 세어 기록해 주세요',
  negative_balance: '입출고 기록의 잔량이 음수입니다. 누락된 기록을 확인해 주세요',
  over_reserved: '예약된 수량이 재고보다 많습니다. 재고와 예약을 확인해 주세요',
  reservation_unit_unknown: '예약 단위가 재고 단위와 맞지 않아 가용량을 확인하지 못했습니다',
  future_snapshot: '재고 기준 시각이 현재보다 늦습니다',
  movement_window_exceeded: '재고 기준 이후의 입출고 기록이 많습니다. 재고를 다시 세어 기록해 주세요',
};

export function inventoryWarningLabel(warning: string): string {
  return INVENTORY_WARNING_LABEL[warning] ?? unknown(warning);
}

/**
 * 발주 계산의 근거. 과거 confirmed_inbound는 주문 잔량 합계이며, 새 응답은
 * 수락한 물량·확인 전 물량과 실재고를 구분한다. 새 표시에서는 옛 합계 항목을 생략한다.
 */
const FORMULA_INPUT_LABEL: Record<string, string> = {
  target_period_demand: '주문해서 받고 버틸 기간 동안 팔릴 양',
  safety_stock: '안전 재고 — 예상보다 더 팔릴 때를 위한 여유',
  usable_on_hand: '지금 남아 있는 양',
  confirmed_inbound: '기록된 주문의 남은 물량',
  supplier_confirmed_inbound: '수락한 미입고 물량',
  potential_inbound: '확인 전 미입고 물량',
  recorded_order_balance_quantity: '기록된 주문의 남은 물량 — 수락·확인 전 합계',
  uncovered_without_potential_inbound: '실재고·수락 미입고를 합해도 부족한 물량',
  other_period_inbound_quantity: '다른 기간 수요에 배분한 미입고 물량',
  period_occupied_inbound_quantity: '이번 계산의 새 발주를 막는 미입고 물량',
  period_confirmed_inbound_quantity: '이번 계산에 배분된 수락 미입고',
  period_potential_inbound_quantity: '이번 계산에 배분된 확인 전 미입고',
};

export function formulaInputLabel(key: string): string {
  return FORMULA_INPUT_LABEL[key] ?? unknown(key);
}

/**
 * 수량을 **왜 그만큼 올려 잡았는가** (`InventoryOrderProjection.rounding_reason`).
 *
 * ⚠️ 이 값만 enum 이 아니라 **`키=값;키=값` 문자열**이다(`pack_size=10;min_order_qty=20`).
 *    통째로 대조하면 영원히 안 맞으므로 조각을 갈라 읽는다 — 마진 경고에서 쓴 것과
 *    같은 방식이다. 옛 경로 하나는 조각이 아니라 통짜 코드를 보낸다.
 */
const ROUNDING_FACTOR_LABEL: Record<string, string> = {
  pack_size: '한 묶음 수량',
  min_order_qty: '최소 주문 수량',
};

const ROUNDING_REASON_WHOLE: Record<string, string> = {
  legacy_unpacked_recommendation: '묶음·최소 수량 규칙 없이 계산된 옛 제안입니다',
};

export function roundingReasonLabel(reason: string): string {
  const whole = ROUNDING_REASON_WHOLE[reason];
  if (whole) return whole;
  const parts = reason.split(';').flatMap((chunk) => {
    const [key, value] = chunk.split('=');
    if (!key || value === undefined || value === '') return [];
    return [`${ROUNDING_FACTOR_LABEL[key] ?? unknown(key)} ${value}`];
  });
  return parts.length > 0 ? parts.join(' · ') : unknown(reason);
}

/**
 * 발주안이 **지금 어디까지 왔는가** (`get_order_proposal().execution_status`, 3종).
 *
 * 🔴 **`EXECUTION_LABEL` 을 재활용하면 세 값 다 영문으로 샌다** (실측 2026-08-23).
 *    같은 이름의 필드가 두 어휘를 쓴다 — 케이스 쪽은 `ExecutionStatus`(15종,
 *    `not_executed`·`provider_delivered` …)이고 발주안 쪽은 이 세 값이다. 겹치는 값이
 *    **하나도 없어서** 재활용하면 전부 fallback 으로 떨어지는데, 화면은 정상으로
 *    렌더된다. 이 레포가 반복해 겪은 *"같은 이름의 두 어휘"* 다.
 */
const PROPOSAL_EXECUTION_LABEL: Record<string, string> = {
  // 🔒 "주문했다" 가 아니라 **"사람이 주문했다고 적었다"** 이다. 이 제품은 공급사에
  //    아무것도 보내지 않는다 — 그 차이를 문구가 흐리면 안 된다.
  manual_tracking: '사람이 직접 주문하고 기록함',
  proposal_ready: '제안까지 — 아직 주문하지 않음',
  legacy_unversioned: '근거 기록이 없는 옛 제안',
};

export function proposalExecutionLabel(status: unknown): string | null {
  return typeof status === 'string' ? (PROPOSAL_EXECUTION_LABEL[status] ?? status) : null;
}

/** 그 상태를 **무엇을 근거로** 말하는가 (`status_basis`, 3종). ⚠️ `StatusBasis`(대문자) 와 다른 어휘다. */
const PROPOSAL_BASIS_LABEL: Record<string, string> = {
  manual_attestation: '사람이 적어 준 기록',
  proposal_only: '계산된 제안 자체',
  legacy_unversioned: '근거 없음 — 옛 기록',
};

export function proposalBasisLabel(basis: unknown): string | null {
  return typeof basis === 'string' ? (PROPOSAL_BASIS_LABEL[basis] ?? basis) : null;
}

/** 발주안의 숫자가 **어디서 왔는가** (`data_source_mode`, 4종). */
const ORDER_SOURCE_MODE_LABEL: Record<string, string> = {
  USER_INPUT: '직접 입력한 재고',
  CSV: '파일로 올린 재고',
  MIXED: '입력과 파일이 섞임',
  MANUAL_ATTESTATION: '사람이 적어 준 주문 기록',
};

export function orderSourceModeLabel(mode: unknown): string | null {
  return typeof mode === 'string' ? (ORDER_SOURCE_MODE_LABEL[mode] ?? mode) : null;
}

/** 물건이 **어떻게 도착했는가** (`order_arrival_events.event_type`, 3종). */
const ARRIVAL_EVENT_LABEL: Record<string, string> = {
  received: '전부 받음',
  partial: '일부만 받음',
  discrepancy: '주문과 다르게 옴',
};

export function arrivalEventLabel(eventType: string): string {
  return ARRIVAL_EVENT_LABEL[eventType] ?? unknown(eventType);
}

/** 내보낸 발주서의 형식 (`order_proposal_exports.format`, 3종). */
const EXPORT_FORMAT_LABEL: Record<string, string> = {
  csv: '표 파일 (CSV)',
  text: '글 (텍스트)',
  ecount_csv: '이카운트 입력용 표 파일 (열 이름 추정)',
};

export function exportFormatLabel(format: string): string {
  return EXPORT_FORMAT_LABEL[format] ?? unknown(format);
}

/**
 * 수요 예측을 **무엇으로 계산했는가** (`ForecastSource`, 3종) — PLAN_54 C8 Phase 7.
 *
 * 🔒 `user_input` 은 실패가 아니라 **대체 경로**다. 그 차이를 문구가 흐리면 점주는
 *    고장이라고 생각하고 손 입력을 멈춘다 — 그러면 예측이 아예 꺼진다(`disabled`).
 */
const FORECAST_SOURCE_LABEL: Record<string, string> = {
  pos: 'POS 기록',
  user_input: '직접 입력한 표본',
  disabled: '계산하지 못함',
};

export function forecastSourceLabel(source: unknown): string | null {
  return typeof source === 'string' ? (FORECAST_SOURCE_LABEL[source] ?? source) : null;
}

/**
 * 예측 저하 사유.
 *
 * ⚠️ 백엔드의 `reason` 은 **영문 한 문장**이고 계약 enum 이 아니다. 통째로 대조하면
 *    문장이 조금만 바뀌어도 안 맞으므로 접두사로 가른다 — 마진 경고와 같은 방식이다.
 */
const FORECAST_REASON_PREFIX: readonly { readonly prefix: string; readonly label: string }[] = [
  {
    prefix: 'POS quality below threshold',
    label: 'POS 기록의 품질이 기준에 못 미치고, 직접 입력한 표본도 없어 계산하지 못했습니다.',
  },
];

export function forecastReasonLabel(reason: string): string {
  const matched = FORECAST_REASON_PREFIX.find((entry) => reason.startsWith(entry.prefix));
  return matched ? matched.label : unknown(reason);
}

export const VOCAB_FOR_TEST = {
  marginZones: MARGIN_ZONE_LABEL,
  totalsScopes: TOTALS_SCOPE_LABEL,
  marginWarnings: MARGIN_WARNING_LABEL,
  marginWarningPrefixes: MARGIN_WARNING_PREFIX,
  excludedCosts: EXCLUDED_COST_LABEL,
  storeFacts: STORE_FACT_LABEL,
  grantEligibility: GRANT_ELIGIBILITY_LABEL,
  grantRequirementOutcomes: GRANT_REQUIREMENT_OUTCOME_LABEL,
  grantBlockReasons: GRANT_BLOCK_REASON_LABEL,
  dossierStates: DOSSIER_STATE_LABEL,
  dossierActions: DOSSIER_ACTION_LABEL,
  dossierOutcomes: DOSSIER_OUTCOME_LABEL,
  dossierJobStatuses: DOSSIER_JOB_STATUS_LABEL,
  campaignReasons: CAMPAIGN_REASON_LABEL,
  campaignLimitations: CAMPAIGN_LIMITATION_LABEL,
  audienceExclusions: AUDIENCE_EXCLUSION_LABEL,
  campaignOutcomes: CAMPAIGN_OUTCOME_HEADLINE,
  incidentSeverities: INCIDENT_SEVERITY_LABEL,
  customerSensitivities: CUSTOMER_SENSITIVITY_LABEL,
  runbookStatuses: RUNBOOK_STATUS_LABEL,
  incidentLimitations: INCIDENT_LIMITATION_LABEL,
  incidentEvents: INCIDENT_EVENT_LABEL,
  marginFields: MARGIN_FIELD_LABEL,
  marginPrefixes: MARGIN_FIELD_PREFIX,
  inventoryWarnings: INVENTORY_WARNING_LABEL,
  formulaInputs: FORMULA_INPUT_LABEL,
  roundingFactors: ROUNDING_FACTOR_LABEL,
  roundingReasonsWhole: ROUNDING_REASON_WHOLE,
  proposalExecutions: PROPOSAL_EXECUTION_LABEL,
  proposalBases: PROPOSAL_BASIS_LABEL,
  orderSourceModes: ORDER_SOURCE_MODE_LABEL,
  arrivalEvents: ARRIVAL_EVENT_LABEL,
  exportFormats: EXPORT_FORMAT_LABEL,
  forecastSources: FORECAST_SOURCE_LABEL,
  forecastReasonPrefixes: FORECAST_REASON_PREFIX,
  grantSources: GRANT_SOURCE_LABEL,
  grantSourceTypes: GRANT_SOURCE_TYPE_LABEL,
} as const;
