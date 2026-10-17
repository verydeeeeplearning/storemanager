# PLAN71 A단계 보고서: 재무와 지원사업

담당 기능 목록 (A단계 조사 완료, 완료 표시는 조사 완료를 뜻하며 기능 완료가 아닙니다)

- P71-F024 일 마감 정산·입금 차이 대사 (완료)
- P71-F025 상품 직접 원재료비 마진과 원인 조사 (완료)
- P71-F026 월간 재무·이상 비용·현금 일정 (완료)
- P71-F027 월 증빙 점검과 세무 담당자 전달 (완료)
- P71-F028 세금 참고 추정·파킹 적립·세무 검토 패키지 (완료)
- P71-F029 견적·수주·납품·고객 청구·미수 (완료)
- P71-F030 공고 수집·적합 후보·변경·마감 관찰 (완료)
- P71-F031 신청 직전 dossier·서류 준비·사람 제출 인계 (완료)
- 영역 요약, 실행 기록 (완료)

기준 위치: W = `C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저` (읽기 전용). 아래 `파일:줄`은 W 기준 상대 경로입니다. 이 문서는 정적 확인이 기본이고, 실행한 시험은 문서 끝 '실행 기록'에 따로 적습니다. 이 조사만으로 어떤 기능도 완료로 표시하지 않습니다.

## P71-F024 · 일 마감 정산·입금 차이 대사

사용자 결과: 점주가 하루 매출과 카드사·배달 앱의 정산 예정액, 실제 입금액을 원천별로 대조해, 부분 입금과 수수료·취소로 생긴 차이를 근거와 함께 확인합니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 판매 행 `sales`(`id, sold_at, menu_id, qty, amount, units_sold, source, business_date, raw_payload_ref, idempotency_key`)는 `src/infrastructure/persistence/migrations/0001_init.sql:60`, `0006_mon02.sql:17-19`, `0014_phase2_sales.sql:3-4`, `0021_pos_webhook_ingestion.sql:29-34`에서 만듭니다. POS 인입 표지 `pos_webhook_events`(`downstream_status`, `quality_score`, `row_count`)는 `0021_pos_webhook_ingestion.sql:10-27`입니다. 거래 취소·환불·결제 수수료·정산 예정·실제 입금을 담는 표·열은 없습니다(`git grep` 결과 payout, deposit, receivable, 정산 원장 모두 0건). | 신규 | 작업표가 요구하는 typed 정산/입금 원장이 없습니다. `sales.amount`는 있으나 마진 계산에서 경고 비교에만 쓰입니다(`src/infrastructure/api/finance.py:1039-1041`). |
| compute | 정산 예정액·수수료·부분 입금 차이를 계산하는 코드는 없습니다. 있는 것은 마진용 합산 `PostgresFinanceService._normalize_sales`(`finance.py:716-753`)와 POS 이벤트 상태 분류 `_classify_reconciliation`(`src/infrastructure/api/pos_reconciliation.py:150-174`)뿐입니다. | 신규 | `pos_reconciliation.py`의 '대사'는 의미가 다릅니다. 품질이 낮은 POS 웹훅 이벤트에 운영자가 보정 행을 덧붙이는 장부이고(`pos_reconciliation.py:1-7`), 입금 대조가 아닙니다. 파일 머리말도 취소·환불 의미는 이 계약 밖이라고 적고 있습니다(`pos_reconciliation.py:6`, `:70-72`). |
| prepare | 없음. 정산 차이 후보 준비본, 사례(Case) 투영 어느 쪽도 이 주제로는 없습니다. 인접 코드로 마진 이상 후보를 Case로 올리는 `_project_high_impact_cases`(`finance.py:1412`)가 있으나 차이 대상이 마진입니다. | 신규 | |
| act | 읽기 전용이 맞습니다. 인접 쓰기는 POS 보정 `POST /v1/pos/reconciliation`(`pos_reconciliation.py:749-758`, 서비스 `submit` `:358`)이며 권한은 owner·hq_admin(`:37`)입니다. 입금 차이에 대한 승인 효과는 요구되지 않습니다. | 해당 없음 | 작업표의 '효과·판정'이 '읽기/계산만으로 완료 상태를 쓰지 않음'이라 act 칸은 새로 만들 것이 없습니다. |
| verify | 시험: `test/unit/api/test_pos_reconciliation.py`(5개: `test_ready_event_is_a_durable_noop_even_if_replayed`, `test_pending_event_is_recorded_as_waiting_without_reprocessing`, `test_quarantined_rows_require_explicit_correction_relation`, `test_backfill_is_only_for_an_event_without_normalized_sales`, `test_correction_cannot_rebind_a_row_from_another_event`), `test/integration/test_pos_reconciliation_pg.py`(6개). 모두 POS 보정 장부 시험입니다. 입금 차이 시험은 없습니다. | 평가 공백 | 영업일 경계(야간·익일 취소), 통화·기간 혼동, 부분 입금을 실제 DB 상태로 확인하는 시험이 없습니다. `finance.py:1181-1185`는 `settlement_complete`, `cash_reconciled`를 금지 주장으로 두어 현재 제품이 정산 완료를 말하지 못하게 막고 있습니다. 이 금지가 새 기능에서 어떻게 풀리는지 계약이 필요합니다. |
| 화면 | `POST/GET /v1/pos/reconciliation`을 쓰는 웹 화면이 없습니다(`web/lib/api/generated.ts`의 생성 타입만 있음). 마진 화면 `web/app/store/margin/page.tsx`는 정산 상태를 `settlement_status: "unavailable"`(`finance.py:285`)로만 받습니다. | 신규 | 정산·입금 대사 화면 없음. |

분류 요약: 신규 4(source, compute, prepare, 화면), 평가 공백 1(verify), 해당 없음 1(act). 인접 자산인 POS 보정 장부는 '있음·연결됨'이나(composition `src/infrastructure/composition/parts.py:586-602`, 라우터 조립 `src/infrastructure/api/main.py:758-762`) 이 기능의 요구와는 별개 계약입니다.

평가 공백
- 부분 입금 한 건이 둘 이상의 판매일에 걸칠 때 차이가 어디에 남는지 보이는 시험이 없습니다.
- 야간 영업(자정 이후 거래)과 익일 취소를 영업일로 묶는 규칙이 시험으로 고정돼 있지 않습니다. 마진 쪽은 서울 영업일 규칙(`finance.py:1896-1899`)이 있으나 정산 쪽은 코드가 없습니다.
- 통화·기간 혼동을 막는 입력 계약이 없습니다(`sales.amount`는 `numeric`이며 통화 열이 없음).

외부 조건
- 실제 정산·입금 원천은 카드사·PG·배달 앱 정산서나 은행 입금 내역입니다. 작업표의 필요한 하위 계약 050·051은 기능 P71-F050(파일·직접 입력·API import, 현재 코드 단서 `scripts/ops/import_manual_sales_csv.py`)과 P71-F051(판매 원천의 서명·품질·정정·대사, 코드 단서 `src/infrastructure/api/pos_webhooks.py`·`pos_reconciliation.py`)의 계약입니다. `pos_reconciliation.py`의 소유 기능은 F051이므로 F024의 B단계는 그 파일을 고치지 않고 읽기만 해야 합니다(겹침 주의). 두 기능이 아직 부분 구현이라서, 지금 로컬에서 대역 없이 할 수 있는 범위는 'sales 행과 사용자가 입력한 정산·입금 행을 대조하는 계산'까지입니다. 실제 공급자 연동(Toss, Payhere 등 `_POS_SOURCE_VALUES`, `finance.py:85-87`)은 보류 조건이며 임의로 해제하지 않습니다.

다음 B단계 후보
1. 정산/입금 typed 원장 최소 계약 추가: 새 마이그레이션(번호는 현 최신 뒤), `src/domain/` 값 객체(정산 예정, 입금, 수수료, 통화, 영업일), 읽기 서비스. 하위 계약: 050/051 중 해당 원천 의미. 시험: 신규 단위 시험 + 실제 PG 시험(부분 입금, 통화 불일치, 영업일 경계). 끝나면 확인할 상태: 입금 두 번으로 나뉜 정산 한 건의 차이가 원천 행 id와 함께 조회됩니다. `src/infrastructure/api/finance.py`와 겹칩니다(F025, F026, F029도 같은 파일 사용).
2. 영업일 경계 규칙 함수(서울 영업일, 야간 영업 시간대)를 도메인 순수 함수로 분리해 단위 시험을 먼저 작성. 변경 파일: `src/domain/services/`에 새 파일, `finance.py`는 읽기만. 시험: 신규 단위 시험. 끝나면 확인: 자정 이후 거래와 익일 취소가 지정한 영업일에 묶입니다. PLAN70 Phase 7·8과의 겹침은 확인하지 못했습니다(추정: 낮음).
3. 판단 문구 한정: `finance.py:1181-1185` 금지 주장 목록과 새 대사 응답의 관계를 계약 시험으로 고정(예: 입금 확인 전 `cash_reconciled` 금지). 변경 파일: 신규 시험 파일, 필요 시 DTO. 시험: `test/unit/api/` 신규.

## P71-F025 · 상품 직접 원재료비 마진과 원인 조사

사용자 결과: 점주가 상품 직접 원재료비 기준 마진을 근거 행과 함께 보고, 단위·기간이 맞지 않거나 자료가 빠진 경우에는 계산 대신 부족한 자료를 요청받으며, 원인은 상관관계를 확정처럼 말하지 않는 범위에서만 설명받습니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 메뉴 원가 `menu_costs`(`finance.py:567-576`, 매장 지정 행이 테넌트 기본을 이김), 판매 `sales`와 POS 이벤트 표지 조인(`finance.py:577-590`), 변동비 `menu_variable_costs`·고정비 `store_fixed_costs`(`finance.py:609-632`, 마이그레이션 `0090_contribution_margin_inputs.sql`). 입력 경로는 `POST /v1/finance/menu-costs`(`:2006`), `/menu-variable-costs`(`:2018`), `/store-fixed-costs`(`:2035`), `/sales-entries`(`:2047`, 멱등키 `finance.py:1796-1895`). 웹 프록시 `web/app/api/finance/{menu-costs,menu-variable-costs,store-fixed-costs,sales-entries,margin-observations}/route.ts`. | 있음·연결됨 | 라우터는 `src/infrastructure/api/main.py:734-739`에서 조립하고 서비스는 `src/infrastructure/composition/parts.py:652-661`이 만듭니다. |
| compute | 결정론 계산 `src/domain/services/margin_calc.py`(`compute_menu_margin` `:38`, `compute_margin_report` `:62`, `input_quality_score` `:86`), 공헌이익 `src/domain/services/contribution_calc.py`, 합산·완전성 판정 `PostgresFinanceService.margins_from_cursor`(`finance.py:994-1197`). 판매 금액과 설정 판매가가 다르면 경고만 남기고(`:1039-1041`) 계산은 설정 판매가 × 수량을 씁니다. 순이익 오표시 방어는 `forbidden_claims = (operating_profit, settlement_complete, cash_reconciled)`(`:1181-1185`)와 `_EXCLUDED_COSTS` 8항목(`:99-108`)입니다. | 있음·연결됨 | 단위 불일치·기간 혼동은 계산 입력이 '하루 + 메뉴별 정수 수량 + 원 단위 정수'로 고정돼 있어 구조적으로 막혀 있습니다. 다만 수량 단위(개·그램 등)를 표현하는 필드가 없어 단위 불일치를 검출하는 코드는 아닙니다(정적 확인, 결함이 아니라 계약 범위). `_normalize_sales`(`:716-753`)는 수량을 음수 여부 검사 없이 더하며(`:744`), 취소 행의 처리 규칙이 코드에 없습니다. |
| prepare | 마진 이상 후보와 Case: `src/domain/services/margin_observation.py`의 `detect_margin_exceptions`(`:36`, 유형 5종 `NEGATIVE_MARGIN, LOW_MARGIN, MISSING_RECIPE, SALES_ANOMALY, STALE_INPUT` `:17-23`), 저장 `_append_observation`(`finance.py:1277`)·`margin_snapshots`/`margin_exceptions`(`0066_margin_observations.sql`), Case 투영 `_project_high_impact_cases`(`finance.py:1412`). 에이전트 읽기 도구 `manager_margin_evidence`·`manager_margin_compute`(`src/infrastructure/agents/tools/manager_reads.py:43-50`, 지시 `src/infrastructure/runtime/manager_instructions.py:246-251`), 작업 원천 `src/infrastructure/runtime/manager_work_sources.py:102-150`. 원인 조사 절차 문서 `src/infrastructure/agents/skills/manager/margin-cause/SKILL.md`. | 있음·연결됨 (원인 조사는 일부 미배선) | 근거 일치 검증기 `ground_margin_explanation`(`src/domain/services/margin_explanation.py:189`)은 `src/`에서 호출하는 곳이 없습니다(`Grep` 결과 호출처는 `test/evals/test_margin_explanation_grounding.py`뿐). 따라서 설명 초안의 숫자·주장을 근거와 대조하는 검증은 제품 경로에 조립돼 있지 않습니다. 또 에이전트 도구 두 개는 `business_date` 하나만 받으므로(`manager_reads.py:43-50`) 두 기간을 비교하는 경로가 에이전트에는 없습니다. 기간 추이 `GET /v1/finance/margin-trend`(`finance.py:1988`, 최대 30일 `:174`)는 웹 API 전용입니다. |
| act | 읽기·계산만 합니다. 쓰기는 사용자가 직접 입력하는 원가·판매·고정비 기록과 `POST /v1/finance/margin-observations`(`finance.py:2058`, 역할 `owner, hq_admin, store_manager` `:81`)뿐입니다. 가격 변경·지출 같은 효과는 skill 5단계가 금지합니다(`SKILL.md:12`). | 있음·연결됨 | 정적 확인. |
| verify | 시험: `test/unit/mon/test_margin_calc.py`(5개), `test/unit/mon/test_margin_observation.py`(2개), `test/unit/api/test_finance_api.py`(2개), `test/unit/api/test_finance_pos_eligibility.py`(4개), `test/integration/test_margin_api_pg.py`(6개: 라이브 행·직접원가 의미만, 부분 입력, 매출 없음 차단, 역할·테넌트 범위, 영업일 선택, 매장별 분리), `test_margin_manual_entry_pg.py`(8개), `test_margin_trend_pg.py`(7개), `test_margin_contribution_pg.py`, `test_margin_peer_baseline_pg.py`, `test_margin_case_projection_pg.py`, `test_pos_margin_eligibility_pg.py`(2개), `test/evals/test_margin_explanation_grounding.py`(4개, 마지막이 `test_profit_or_settlement_authority_is_outside_the_f05_vocabulary`). 작업표가 가리키는 `test/integration/test_manager_agent_operational_inputs_pg.py`는 함수 6개이고 마진 시험이 아니라 메뉴 원가 입력(`record_menu_cost` `:93`)을 에이전트 실행 시험의 사전 조건으로 쓰는 시험입니다. | 평가 공백 | 아래 평가 공백 참조. |
| 화면 | `web/app/store/margin/page.tsx`(82줄)가 `MarginBreakdown`, `MarginMenuBoard`, `MarginEntryForm`, `MarginObserveAction`, `MarginTrendPanel` 컴포넌트와 `parseMarginView`(`web/lib/feature-views.ts:354`), `loadMarginTrend`를 조립합니다. 어휘 정본 `web/lib/feature-vocab.ts`(제외 비용·경고 번역). 웹 시험: `web/components/Margin{EntryForm,ObserveAction,TrendPanel}.test.tsx`, `web/lib/margin-{analysis,entry,observation,trend}.test.ts`. e2e: `e2e/demo/tests/07-margin-drilldown.spec.ts`, `e2e/live/tests/04-margin-completion.spec.ts`, `e2e/manager/tests/agent-margin-reobserve.spec.ts`. | 있음·연결됨 | 정적 확인(실행하지 않음). 원인 조사 결과(근거 인용·불확실성)를 보여주는 화면 구성은 확인하지 못했습니다(추정: 없음). |

분류 요약: 있음·연결됨 5(일부 하위 항목은 미배선), 평가 공백 1.

평가 공백
- 정정 후 옛 분석: 같은 멱등키로 재관측하면 기존 스냅샷을 돌려줍니다(`finance.py:1912-1921`). 판매 정정(예: POS 보정 행 추가) 뒤에 옛 스냅샷이 새 계산과 달라졌는지 비교하는 시험을 확인하지 못했습니다.
- 취소 행(음수 수량)과 같은 날 다중 단위가 합산될 때의 결과를 실제 DB 상태로 확인하는 시험이 없습니다(`_normalize_sales` `:744`).
- 원인을 상관관계로만 말하는지를 확인하는 에이전트 응답 시험이 없습니다. 문장 근거 검증기는 시험에서만 호출됩니다.
- 순이익 표현 차단은 `forbidden_claims` 값과 한 평가 시험(`test_profit_or_settlement_authority_is_outside_the_f05_vocabulary`)으로 확인됩니다. 에이전트 최종 응답 문장 수준의 시험은 확인하지 못했습니다.

외부 조건
- 없음. 입력은 사용자가 직접 기록한 원가·판매이고 계산은 결정론입니다. 에이전트 원인 조사의 모델 호출은 이 조사에서 실행하지 않았습니다. 작업표의 '전체 완료 전 연결'은 native 조사 후속 004·005입니다(P71-F004/F005 계약으로 추정, 이 조사에서 열어 보지 않음).

다음 B단계 후보
1. `ground_margin_explanation`을 제품 경로에 연결: 에이전트가 마진 원인 설명을 낼 때 `manager_margin_evidence`의 근거 사실을 `MarginExplanationEvidence`로 만들어 검증하고 실패하면 설명을 버리는 배선. 변경 파일은 `src/infrastructure/agents/` 안의 마진 조사 경로와 `src/domain/services/margin_explanation.py` 호출부(정확한 접점은 B단계에서 확인). 하위 계약: 근거 사실의 `claim_key` 집합(`margin_explanation.py:21-33`). 시험: `test/evals/test_margin_explanation_grounding.py` + 신규 통합 시험. 끝나면 확인할 상태: 근거와 숫자가 다른 초안이 응답에 나가지 않고 abstain 사유 코드가 남습니다. 겹침: `manager_agent.py`·`manager_reads.py`는 PLAN70 매니저 실행 파일과 겹칠 수 있어 Phase 7·8 범위를 먼저 확인해야 합니다(추정).
2. 두 기간 비교 읽기 도구 추가: 현재 `manager_margin_*`가 하루만 받으므로 `margin_trend`와 같은 계산을 쓰는 비교 도구를 `manager_reads.py`에 추가. 하위 계약: `finance.py:1523` `margin_trend`의 하루 계산 재사용(새 산식 금지). 시험: `test/integration/test_manager_read_tools_pg.py` 확장 + `test_margin_trend_pg.py`. 확인할 상태: 같은 매장·두 기간의 마진 변화가 근거 행 id와 함께 에이전트에 읽힙니다.
3. 취소·음수 수량 규칙을 시험으로 먼저 고정: `test/integration/test_margin_api_pg.py`에 취소 행 케이스를 추가하고 결과에 따라 `_normalize_sales`를 수정. F051(판매 원천 정정·취소 의미)의 계약이 선행해야 하므로 F051과 겹칩니다.

## P71-F026 · 월간 재무·이상 비용·현금 일정

사용자 결과: 점주가 한 달 동안의 거래와 비용, 예정 지출을 한 화면에서 보고, 확정 지출과 추정·미확인 비용을 구분하며 누락·중복·이상 후보를 점검합니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 거래는 `sales`(F024 참조). 비용은 메뉴 원가 `menu_costs`(`finance.py:567`), 메뉴 변동비 `menu_variable_costs`(`0090_contribution_margin_inputs.sql:30-`), 매장 월 고정비 한 칸 `store_fixed_costs`(`0090_contribution_margin_inputs.sql:69`, 입력 `StoreFixedCostBody` `finance.py:392-405`, 임대료·인건비·공과금 합계 1개). 지출 건별 장부, 영수증·증빙 연결, 예정 지출(지급 예정일·금액), 현금 일정을 담는 표는 없습니다. 참고: `payment_obligations`는 급여 지급 의무 표였고 PLAN70 Phase 2에서 삭제됐습니다(`0177_plan70_drop_unused_db_objects.sql:23`, `:40`, 삭제문 `:72`). | 신규 | `Grep`으로 `expense`, `cash_flow`, `cash_schedule`, `receivable`을 `src`·`web`에서 찾았을 때 0건이었습니다. |
| compute | 월 단위 집계 없음. 가장 가까운 것은 `margin_trend`(`finance.py:1523-1559`, 하루씩 `_trend_point`를 최대 30일 반복. 월 경계 선택·월별 합계는 없음)와 손익분기 추정 `break_even`(`finance.py:687-693`, 고정비 ÷ 공헌이익률)입니다. 확정/추정/미확인 구분을 가진 비용 분류는 없습니다. 이상 비용 후보는 마진 이상 5유형(`margin_observation.py:17-23`)이며, 이 가운데 `SALES_ANOMALY`는 실제로는 '매출 행 없음'일 때만 발생합니다(`margin_observation.py:111-114`, 인자 `sales_missing` `:45`). 비용 중복·누락을 찾는 규칙은 없습니다. | 신규 | 위 이상 후보는 직접 원재료비 마진 이상이고 월 비용 이상이 아닙니다. 이름이 비슷해 오해하기 쉬우므로 B단계 전에 구분해야 합니다. |
| prepare | 없음. 월 점검 준비본(누락·중복·확정/추정 분리표)과 재판단 연결은 코드가 없습니다. 인접: 마진 이상 후보를 Case로 투영하는 `_project_high_impact_cases`(`finance.py:1412`)가 있습니다. | 신규 | |
| act | 해당 없음(읽기·계산만). 예정 지출을 확정 처리하는 쓰기 경로를 만들지 않는 것이 작업표 실패 인수 조건입니다. | 해당 없음 | |
| verify | 이 주제의 시험 없음. 인접 시험은 `test/integration/test_margin_trend_pg.py`(7개: 일별 점, 자료 없는 날은 0이 아님, 창 상한 등)입니다. | 평가 공백 | 월 경계, 늦은 증빙, 이중 집계, 예정 지출 확정 방지를 확인하는 시험이 없습니다. |
| 화면 | 월 재무/현금 일정 화면 없음. 인접: `web/app/store/margin/page.tsx`의 `MarginTrendPanel`(일별 추이). | 신규 | `web/app`에서 월간 재무·현금 일정 라우트를 찾지 못했습니다. |

분류 요약: 신규 4(source, compute, prepare, 화면), 평가 공백 1, 해당 없음 1.

평가 공백
- 월 경계 규칙(서울 영업일 기준 월 시작·끝)을 시험으로 고정한 곳이 없습니다. 일 단위에는 `finance.py:1896-1899`의 서울 날짜 규칙만 있습니다.
- 같은 비용이 입력 경로가 둘(예: 직접 입력과 파일 import)일 때 이중 집계되지 않는다는 시험이 없습니다. F050의 중복키 계약에 의존합니다.
- 예정 지출을 확정 지출로 합산하지 않는다는 규칙은 구현 대상이 없어 시험할 수 없습니다.

외부 조건
- 지금 로컬에서 대역 없이 확인할 수 있는 범위는 점주 직접 입력 비용과 `sales`로 만든 월 합계까지입니다. 카드 사용 내역, 세금계산서, 은행 계좌 같은 실제 지출 원천은 연동 계약이 없고, 작업표의 하위 계약 050/051(F050/F051)과 선행 024 대사에 의존합니다. 보류 조건을 임의로 해제하지 않습니다.

다음 B단계 후보
1. 월 단위 비용 장부 최소 계약: 비용 건별 행(금액 원 정수, 상태 `confirmed | estimated | unconfirmed`, 증빙 참조, 발생일)을 담는 새 마이그레이션과 도메인 값 객체, 읽기 서비스 `GET /v1/finance/monthly-summary` 신규. 변경 파일: 새 마이그레이션, `src/domain/services/` 신규 파일, `finance.py` 또는 새 라우터 파일(F024와 파일 충돌 가능). 시험: 단위 시험 + 실제 PG 시험(월 경계, 이중 집계, 상태별 합계). 확인할 상태: 확정 합계에 추정·미확인 금액이 섞이지 않습니다.
2. 월 경계 영업일 규칙을 도메인 순수 함수로 두고 F024 후보 2와 공유(같은 함수를 쓰지 않으면 일 마감과 월 합계가 서로 다른 날짜 규칙을 갖게 됨). 시험: 단위 시험.
3. 이상 비용 후보 규칙 중 '근거 없는 이상 금지'를 먼저 시험으로 고정: 기준(직전 월 대비 변동 등)을 값으로 남기는 형식을 `margin_observation.py`의 `MarginExceptionFinding`(`:26-33`, `baseline` 필드) 방식으로 확장. 시험: `test/unit/mon/` 신규.

## P71-F027 · 월 증빙 점검과 세무 담당자 전달

사용자 결과: 점주가 월 증빙 목록에서 빠진 자료를 확인하고, 승인한 자료 묶음만 지정한 세무 담당자에게 제한된 기간 동안 전달하며, 전달과 전문가 검토 완료를 구별해서 봅니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 문서 업로드 `POST /v1/knowledge/documents`(`src/infrastructure/api/knowledge.py:366`, 본문 base64 JSON `KnowledgeUploadBody` `:106-123`, 서비스 `upload` `:217`, 상태 `GET /v1/knowledge/ingest-jobs/{track_id}` `:377`, 삭제 요청 `DELETE /v1/knowledge/documents/{doc_id}` `:385`). 허용 형식은 PDF, JPEG, PNG, WebP 등(`src/domain/services/knowledge_upload_policy.py:49-65`). 문서 개정 API `src/infrastructure/api/document_revisions.py:77-175`(`/documents`, `/sources`, `/requests`, `/reviews`). 월·증빙 종류(영수증, 세금계산서 등)·기간을 붙인 증빙 목록(manifest)은 없습니다. | 미배선 | 업로드는 '지식 문서(검색 근거)' 용도이고 월 증빙으로 분류하는 필드가 없습니다(`KnowledgeUploadBody` 필드는 `store_id, filename, content_type, content_base64, uploader_context`뿐). 이 문서 업로드를 호출하는 웹 화면·프록시가 없습니다(`web/app/api/`에 knowledge 라우트 없음, `web/lib/api/generated.ts`의 생성 타입만 있음). |
| compute | 누락 점검 계산 없음. 월별 필수 증빙 목록과 실제 업로드를 대조하는 코드가 없습니다. | 신규 | |
| prepare | 인접 코드는 이탈 반환용 봉인 산출물입니다. `prepare_return_artifact`(`src/infrastructure/governance/return_artifact.py:332-381`)는 이탈 요청(`store_offboarding_requests`)에 묶여 지문(sha256, 건수)으로 봉인하고(`0137_governance_return_artifacts.sql:3-19`), `download_return_artifact`(`:384`)는 원천이 바뀌면 `GovernanceConflict`로 거절합니다. 수신자·만료·부분 범위 열은 없습니다(`store_return_artifacts` 열 목록에 recipient, expires_at 없음). | 미배선 | 재사용할 만한 원리(승인된 범위 digest, 변경 감지)는 있으나 대상이 점주 본인의 이탈 반환이고(RLS 역할 owner, hq_admin, 같은 마이그레이션 `:21-28`) 세무 담당자에게 주는 경로가 아닙니다. 코드는 있으나 이 기능의 경로에 연결되지 않았습니다. |
| act | 외부 전달 효과 없음. 승인된 묶음을 수신자에게 보내는 outbox 효과, 제한 접근(토큰·만료), 수령 확인이 코드에 없습니다(`Grep`: `recipient`·`수신`이 `governance.py`·`governance/*.py`에서 0건). | 신규 | 작업표 하위 계약 060(F060 '자료 반환·전문가 제한 공유·부분 이탈')과 053(F053 문서 manifest)에 걸립니다. |
| verify | 시험: `test/integration/test_governance_return_artifact_pg.py`(9개 중 관련 3개: `test_return_file_filters_source_time_and_store_and_verifies_digest`, `test_source_drift_after_preparation_is_not_returned_as_the_original_file`, `test_approved_return_selection_cannot_silently_change_before_preparation`), `test/integration/test_knowledge_upload_pg.py`(12개 이상: 역할별 업로드, 중복 한 건, 한도, 타 테넌트 격리 등), `test/security/test_knowledge_upload_authz.py`. 월 증빙 누락, 수신자 변경, 만료, 전달 대 전문가 검토 구분 시험은 없습니다. | 평가 공백 | |
| 화면 | 월 증빙 점검·전달 화면 없음. 인접: `web/app/settings/data-return/page.tsx`(이탈 데이터 반환 화면, `web/app/api/data-return/[...operation]/route.ts`). | 신규 | |

분류 요약: 신규 3(compute, act, 화면), 미배선 2(source, prepare), 평가 공백 1.

평가 공백
- 수신자·파일이 승인 뒤에 바뀌면 전달이 막히는 것을 확인하는 시험이 없습니다(원리는 이탈 반환 시험에 있음).
- 전달 완료와 전문가 검토 완료를 별개 상태로 두는 계약이 없습니다. 작업표 실패 인수 조건이므로 상태 이름부터 정해야 합니다.
- 업로드된 문서가 실제로 어느 월 증빙에 속하는지 구별하는 데이터가 없습니다.

외부 조건
- 세무 담당자에게 실제 전달하는 채널(이메일 또는 공유 링크)이 필요합니다. 이 저장소에서 확인한 수단은 outbox와 승인 구조뿐이고, 이메일 공급자 계정과 수신자 본인 확인 방법은 이 조사에서 확인하지 못했습니다(추정: 외부 조건). 로컬에서는 시험 adapter로 외부 효과를 차단한 채 manifest 생성, 범위 digest, 변경 감지, 제한 접근 거절까지 확인할 수 있습니다. 보류 조건을 임의로 해제하지 않습니다.

다음 B단계 후보
1. 월 증빙 manifest 최소 계약(F053의 문서 version·ACL과 함께 결정): 문서 한 건에 '월·증빙 종류'를 붙이는 연결 표와 누락 점검 순수 함수(`src/domain/services/`)를 추가. 변경 파일: 새 마이그레이션, 신규 도메인 서비스, 필요 시 `knowledge.py`(F053 소유 파일, 겹침 주의). 시험: 단위 시험(누락 판정) + `test_knowledge_upload_pg.py` 계열 PG 시험. 확인할 상태: 3건 중 1건이 빠진 달에 누락 항목이 문서 id 없이 목록으로 보입니다.
2. 전달 version 봉인과 제한 접근: `return_artifact.py`의 digest·변경 감지 패턴을 재사용해 수신자, 만료, 승인자를 가진 전달 version 표를 새로 만들기(기존 이탈 반환 표를 늘리지 않음). 시험: `test_governance_return_artifact_pg.py`와 같은 형식의 신규 PG 시험(수신자/파일 변경 거절, 만료 후 다운로드 거절). F060과 같은 영역이므로 F060의 계약 결정이 선행합니다.
3. 상태 어휘 먼저 고정: `delivered`(전달됨), `acknowledged_by_recipient`(수령 확인), `expert_reviewed`(전문가 검토 완료)를 서로 다른 값으로 두는 도메인 열거형과 계약 시험. 변경 파일: 신규 도메인 파일 하나, 신규 단위 시험 하나. 가장 작은 첫 단계입니다.

## P71-F028 · 세금 참고 추정·파킹 적립·세무 검토 패키지

사용자 결과: 점주가 매출과 업종 기준으로 세금 참고 추정액과 적립 권장액을 근거와 함께 보고, 세무 담당자에게 넘길 검토 패키지를 준비받습니다. 확정 세액이나 자동 신고로는 표시되지 않습니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 매출은 `sales`(F024 참조)와 마진 읽기 모델 `total_sales_krw`(`src/infrastructure/api/finance.py:1160`)가 있습니다. 업종·검수된 세무 산식(ruleset, 효력일, 입력 범위)을 담는 표나 코드는 없습니다. 법령 근거 코퍼스에 부가가치세법·소득세법이 Tier 4로 선적재만 돼 있습니다(`src/infrastructure/okf/law_corpus.py:36-37`, 머리말 `:5`는 '노출은 Phase 2'). | 신규 | 작업표 현재 코드 단서 `src/application/use_cases/phase2_operations.py`에는 세금 코드가 없습니다(파일 머리말 `:1-5`가 PLAN_70 Phase 2에서 세무를 지웠다고 적음, 현재 162줄은 발주 추천·프랜차이즈 로드맵뿐). |
| compute | 없음. 삭제 이력: 커밋 `a1fe1fdb`가 `prepare_tax_review_package`, `TaxEstimateInput`, `TaxEstimate`, `TaxReviewPackage`와 시험 3개를 지웠습니다(`git show a1fe1fdb --stat`). 삭제 전 코드는 호출자가 넣은 `estimated_rate`와 '법률 검토 승인' 불리언으로 계산했고(`git show a1fe1fdb^:src/application/use_cases/phase2_operations.py:261-288`), ruleset·효력일·입력 범위 계약은 없었습니다. | 신규 | 복원해도 요구 계약(검수된 ruleset, 효력일, 입력 범위, 전문가 책임)을 충족하지 못합니다. 같은 구조의 선례는 노무입니다. `src/domain/services/labor_payroll.py:1-25`는 '법정 계산식은 코드, 법정 값은 effective_from 버전의 RuleSet으로 주입, 하드코딩 금지'를 이미 따르며 `LaborRateSet` 값을 `labor_rate_set` 표에서 읽는 `src/infrastructure/persistence/lab01_rules.py`가 있습니다(표 열은 `0013_lab01_calc_accuracy.sql`). |
| prepare | 없음. 삭제된 표 `tax_review_packages`(`0015_phase2_platform.sql:268`)는 `0177_plan70_drop_unused_db_objects.sql:39`, `:67`로 삭제됐습니다. 파킹 적립(`ParkingReserve`)도 같은 커밋에서 지워졌습니다. 세무 담당자 핸드오프는 노무용 `LaborerOutsourcingPort`(`src/domain/interfaces/ports/adapters.py:42`)만 있고 세무용 포트는 없습니다. | 신규 | 전문가에게 넘기는 준비본은 F027(증빙 전달)의 전달 version과 공유할 수 있는 형태입니다(추정). |
| act | 자동 신고·제출 효과는 없어야 합니다. 현재 남은 가드: `test/unit/phase2/test_operations.py:105` `test_operations_module_has_no_tax_filing_or_submission_entrypoint`(신고·제출 진입점 이름이 없다는 단언). 어시스턴트는 세무 질문을 범위 밖으로 처리합니다(`src/infrastructure/assistant/keyword_classifier.py:24-35`의 `_OUT_OF_SCOPE`에 '세무', '부가세' 포함, 분기 `:68-69`). | 있음·연결됨 (금지 쪽) | 작업표 실패 인수 조건(모델 산식 생성·자동 신고·확정 세금 표현 없음)의 금지 쪽 가드는 일부 있습니다. 마진 응답의 `forbidden_claims`에는 세금 관련 값이 없습니다(`finance.py:1181-1185`는 `operating_profit, settlement_complete, cash_reconciled`). |
| verify | 세금 계산 시험은 삭제됐습니다. 남은 시험은 위 진입점 부재 시험 1개뿐입니다. | 평가 공백 | 계산 oracle과 검수 패키지 시험이 전혀 없습니다. |
| 화면 | 세금 화면 없음. `web`에서 세금 관련 문자열은 `web/components/ApprovalQueue.tsx`, `web/lib/deep-surfaces.ts`, `web/lib/feature-vocab.ts`, `web/lib/surfaces.test.ts`에 있으나 세금 추정 화면은 아닙니다(추정, 문자열 확인만). | 신규 | |

분류 요약: 신규 4(source, compute, prepare, 화면), 있음·연결됨 1(act의 금지 가드), 평가 공백 1(verify).

평가 공백
- 계산 oracle이 없습니다. 검수된 ruleset 값은 모델이나 개발자가 만들면 안 되므로 전문가가 준 표준 사례(입력, 기대 세액 범위)를 받기 전에는 oracle을 확정할 수 없습니다.
- '확정 세금' 표현이 응답에 나오지 않는다는 문장 수준 시험이 없습니다.
- 효력일이 지난 ruleset을 쓰지 않는다는 시험이 없습니다(노무 쪽 `LaborRateSet`에는 같은 개념의 시험이 있는지 이 조사에서 열어 보지 않음).

외부 조건
- 실제 세무 ruleset 값과 세무 담당자 검수는 사람이 제공해야 합니다. 삭제 전 코드는 '세무사법 법률 검토 승인' 플래그가 꺼져 있으면 실패하도록 했습니다(`git show a1fe1fdb^:...phase2_operations.py:271-272`). 이 법률 검토와 세무 전문가 계정은 외부 조건이며 임의로 해제하지 않습니다. 로컬에서는 시험용 ruleset(명시적으로 '시험 값')으로 계산 경로와 표현 가드만 확인할 수 있습니다. 실제 신고 시스템 연동은 범위에서 제외입니다.

다음 B단계 후보
1. 표현 가드 계약 시험 먼저: 세금 응답 DTO가 `confirmed`, `filed` 같은 확정 상태를 표현할 수 없게 하는 열거형을 만들고, 그 열거형에 확정 값이 없음을 단언하는 단위 시험을 `test/unit/phase2/test_operations.py` 옆에 추가. 변경 파일: 신규 도메인 값 객체 파일, 신규 단위 시험. 외부 조건 없이 가능한 가장 작은 단계입니다.
2. ruleset 계약: `LaborRateSet`/`lab01_rules.py`와 같은 형식(효력일, 입력 범위, 출처, 검수자 id)의 세무 ruleset 값 객체와 저장 표. 값은 비워 두고 '검수 전'이면 계산을 거절하는 동작을 시험으로 고정. 시험: 단위 시험 + PG 시험(효력일 선택). 하위 계약: 새 ruleset·효력일·입력범위·전문가 책임. F027과 전달 version을 공유할 경우 F027 후보 2와 같은 마이그레이션 번호를 다투지 않도록 조율이 필요합니다.
3. 검토 패키지 준비본: 입력 매출 행 id, ruleset 버전, 추정 범위를 sha256으로 봉인하는 준비본(F027 `return_artifact.py` 패턴 참고). 시험: 입력이 바뀌면 옛 패키지를 거절. 선행: 후보 2.

## P71-F029 · 견적·수주·납품·고객 청구·미수

사용자 결과: 점주가 고객 한 건의 문의, 견적, 수주, 납품, 청구, 입금을 단계별 증거와 함께 연결해 보고, 부분 입금 뒤 남은 미수를 확인합니다. 이 장부는 Store OS 구독 청구와 섞이지 않습니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 고객 사업 원장(견적, 수주, 납품, 청구, 입금)을 담는 표는 없습니다(`Grep`: `src`·`web`에서 견적, 수주, 납품, 미수, receivable, quotation을 찾았을 때 제품 의미로 쓰인 곳 0건. '청구서' 일치 4건은 모델 비용 주석). 가장 가까운 고객 쪽 원천은 고객 문의·리뷰 사례 `customer_cases`(`0055_customer_cases.sql`, 접수 본문 `ManualIntakeBody` `src/infrastructure/api/customer_cases.py:113-136`)이며 `order_or_reservation_refs`(`:131`)만 주문 참조를 문자열로 받습니다. | 신규 | 금액·단계 식별자·수량 필드가 없습니다(`src/domain/entities/customer_case.py`에서 amount, price, krw 0건). |
| compute | 없음. 견적 개정, 부분 입금 합산, 금액 승인 일치 확인 계산이 없습니다. | 신규 | |
| prepare | 사례 수명주기만 있습니다. 상태 열거형 `CustomerCaseState`(`customer_case.py:23-36` 근처 `RECEIVED ... REOPENED`), 해결 코드 `CustomerResolutionCode`(`:59-66`, `REFUNDED_MANUALLY` 포함, 수기 환불 기록일 뿐 금액 없음), 답변 초안·사실 요청(`customer_cases.py:644-735`). 이는 문의 응답용이고 견적서·청구서 준비본이 아닙니다. | 신규 | 파일이 `customer_cases.py`라는 이유로 재사용 가능하다고 보면 안 됩니다. 이 모듈 머리말이 'no publish, refund, or vendor execution routes'(`customer_cases.py:1`)라고 못박고 있어 금전 효과를 의도적으로 제외한 계약입니다. |
| act | 금액 승인과 외부 효과 없음. 환불·청구 실행 라우트가 없습니다(`customer_cases.py:1`). Store OS 구독 청구는 별도 모듈입니다. `src/infrastructure/billing/{policy,recurring}.py`, `billing_charges` 표(`0113_billing_charges.sql:8-16`, `subscription_id`, `billing_period`, `billable_stores`)는 구독 대상이며 고객 청구 장부와 분리돼 있습니다. | 신규 (분리 쪽은 있음) | 구독과 고객 청구가 다른 표·모듈이라는 현재 분리 상태는 유지해야 합니다. 새 원장이 `billing_*` 표를 재사용하면 작업표 실패 조건(구독 billing과 분리)을 어깁니다. |
| verify | 시험: `test/unit/api/test_customer_cases_api.py`(4개), `test/integration/test_customer_case_api_pg.py`(4개: `test_manual_customer_case_full_loop_is_durable_and_has_no_external_effect` 등), `test/unit/customer/test_customer_case.py`(12개 이상: 수기 증명은 제공자 영수증이 아님, `provider_accepted`는 배달·해결이 아님 등), `test/security/test_customer_case_persistence_security.py`, `test_customer_case_scope.py`. 금액·부분 입금·견적 개정 시험은 없습니다. | 평가 공백 | 위 시험은 문의 사례 수명주기 시험이고 이 기능의 oracle이 아닙니다. 다만 '제공자가 수락했다는 것이 배달/해결을 뜻하지 않는다'는 상태 분리 원리(`test_provider_accepted_is_not_delivery_or_resolution_and_receipts_are_typed`)는 '입금 약속 ≠ 입금 처리' 구분에 응용할 수 있습니다(추정). |
| 화면 | 고객 사업 원장 화면 없음. 인접: 문의 접수 `web/components/CustomerCaseIntake.tsx`, 문의 상세 `web/app/store/inquiries/[caseId]/page.tsx`, 프록시 `web/app/api/customer-cases/route.ts`와 `[caseId]/[action]/route.ts`. 발주 화면 `web/app/api/orders/route.ts`와 `web/app/api/order-proposals/[...operation]/route.ts`는 공급업체 발주(비용 쪽)로 추정되며 고객 수주가 아닙니다. | 신규 | |

분류 요약: 신규 5(source, compute, prepare, act, 화면), 평가 공백 1(verify).

평가 공백
- 부분 입금 후 남은 금액, 견적 개정 후 옛 견적의 효력, 금액 승인 불일치 거절을 확인할 현재 시험이 없습니다.
- 구독 청구와 고객 청구가 같은 표·API를 쓰지 않는다는 경계 시험이 없습니다. 새 원장 설계 때 센서로 먼저 등재해야 합니다.

외부 조건
- 실제 결제 대행사·세금계산서 발행·은행 입금 연동은 모두 이 기능의 범위 밖 외부 조건이며(추정, 작업표는 '효과·판정'에서 평가 시 시험 adapter로 외부 효과 차단을 요구) 임의로 해제하지 않습니다. 로컬에서는 점주 수기 기록으로 단계 연결, 부분 입금 합산, 금액 승인 일치 확인을 대역 없이 확인할 수 있습니다.

다음 B단계 후보
1. 고객 사업 원장 최소 상태 기계: 견적 → 수주 → 납품 → 청구 → 입금 단계 열거형과 금액(원 정수)·단계 식별자를 가진 도메인 엔티티, 개정 규칙(새 version이 옛 version을 대체), 부분 입금 합산. 변경 파일: `src/domain/entities/` 신규(기존 `customer_case.py`를 늘리지 않음), 신규 단위 시험. 끝나면 확인할 상태: 부분 입금 두 건의 합이 청구액보다 작으면 미수 잔액이 남습니다. 파일 겹침 없음(추정).
2. 영속화와 읽기: 새 마이그레이션(고객 청구 원장, 구독 `billing_*`과 무관), 읽기 API 신규 라우터(`finance.py`에 넣을지 새 파일로 둘지는 F024/F026과 조율). 시험: PG 시험(RLS, 타 매장 격리, 멱등키).
3. 경계 센서: 새 원장 코드가 `src/infrastructure/billing/`를 import하지 않는다는 AST 센서(`test/harness/`의 기존 import-guard 시험 형식 참고)를 후보 1과 함께 추가.

## P71-F030 · 공고 수집·적합 후보·변경·마감 관찰

사용자 결과: 점주가 공식 공고 중 매장에 맞는 후보, 맞지 않는 공고, 확인이 더 필요한 공고를 구분해 보고, 공고 원문이 바뀌거나 마감이 다가올 때 알림을 받으며, 근거가 부족한 공고를 적합으로 확정해서 보지 않습니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 공식 원천 레지스트리 `GRANT_SOURCES`(`src/domain/value_objects/grant_source.py:39-69`: `bizinfo` primary/official/TTL 2일, `kstartup` secondary, `local_crawl` monthly TTL 40일). 수집 `ingest_bizinfo_grants`(`src/infrastructure/composition/runtime.py:520-550`)가 기업마당 드라이버(`parts.build_bizinfo_driver`)로 가져와 `ingest_grants`(`src/application/use_cases/ingest_grants.py`)로 전역 `grants_catalog`에 적재합니다. 배포: `scripts/workers/run_grants_ingest.py`를 Cloud Run Job과 일일 스케줄로 실행(`infra/terraform/modules/runtime/main.tf:152`, `:277`). 소스 헬스 감시 `run_source_watch`(`runtime.py:566-600`, `scripts/workers/run_source_watch.py`). | 있음·연결됨 (일부 결함) | 아래 compute와 분류 2건의 결함이 있습니다. 실제 기업마당 호출은 실행하지 않았습니다. |
| compute | 적격 판정 `explain_eligibility`(`src/domain/services/grant_match.py:74-134`, 업종·지역·매출·직원수 4축, 부족한 프로필은 `unknown`), 마감 해석 `parse_apply_end`(`grant_match.py:31-`, 두 날짜 형식), 읽기 모델 `PostgresGrantService.matches`(`src/infrastructure/api/grants.py:997-1148`)와 `opportunity`(`:1150-1237`), 서울 기준 만료 처리(`grants.py:1045-1056`), 신선도 `_freshness`(`:532-547`), 버전 `_version`(`:550-570`, 필드 해시), 서류 준비 차단 사유 `_preparation_block_reasons`(`:621-659`). `forbidden_claims = (eligibility_confirmed, application_submitted, grant_awarded)`(`:1134-1138`)로 확정 표현을 막습니다. | 결함 | (1) 카탈로그 행에서 공고 쪽 요건을 만드는 `_grant()`(`grants.py:606-618`)는 `max_revenue_krw=None`, 직원수 요건을 항상 비웁니다. 그래서 매출·직원수 축은 공고에 요건이 있어도 항상 `pass`입니다. (2) 수집 행(`ingest_grants.py`의 `row`)에는 `region`, 매출 상한, 직원수 요건 필드가 없고 `biz_type`만 채웁니다(드라이버 `GrantCatalog`에도 해당 필드가 없음, `src/domain/value_objects/driver_data.py:45-58`). 따라서 지역도 대부분 `pass`(제한 없음)로 읽힙니다. 결과적으로 원문에 자격 조건이 있어도 목록 항목이 `likelihood_label="candidate"`(`grants.py:1097-1103`)가 될 수 있습니다. 이는 작업표의 '자격 미확인을 적합으로 표현하지 않음'과 어긋납니다(정적 확인, 실행 증거 없음). |
| prepare | 변경 감지 큐 `DetectChangesUseCase`(`src/application/agents/use_cases/detect_changes.py:30-58`)와 소스 헬스 기록이 있고, 마감 알림 준비 `src/infrastructure/runtime/grant_deadline_sweep.py`(D-7, D-3, 후보 선정은 목록과 같은 `explain_eligibility`)와 `0179_plan70_grant_deadline_sweep.sql:36`의 `grant_deadline_sweeps` 표가 있습니다. 조립: `runtime.py:3029-3047`. | 결함 | 공고 개정을 못 봅니다. `detect`는 이미 아는 `item_id`면 건너뛰고(`detect_changes.py:46-48`), `ingest_grants`도 `external_id`가 이미 있으면 건너뜁니다(`ingest_grants.py` 중복 스킵, 시험 `test_ingest_is_idempotent_on_external_id`가 이 동작을 고정). 같은 공고의 마감일·본문이 바뀌어도 카탈로그 행이 갱신되지 않습니다. `_version`은 읽는 시점 행의 해시라 행이 갱신되지 않으면 버전도 변하지 않습니다. 첨부 목록을 저장하는 열도 없습니다(`grants_catalog` 열은 `0001_init.sql`과 `0005_mon03.sql:6-17`뿐). 또 `external_id`에 전역 UNIQUE 제약이 있어(`0005_mon03.sql:20-21`) 같은 공고의 개정본을 새 행으로 보존할 수도 없습니다. |
| act | 읽기·제안만 합니다. 외부 신청 제출 라우트가 없습니다(`test/unit/api/test_grants_api.py`의 `test_grant_api_has_no_external_submit_route`). 마감 알림은 앱 내 `notification_deliveries` 행으로만 착지합니다(`grant_deadline_sweep.py` 머리말). 수신자는 해당 매장 관리자와 점주입니다. | 있음·연결됨 | 같은 머리말이 '이 행을 읽는 점주 화면이 없다. 읽는 화면 연결은 PLAN_70 Phase 6.9 범위'라고 적고 있습니다. 알림이 점주 눈에 닿는지는 PLAN70 Phase 6과 겹치는 미결 사항입니다. |
| verify | 시험: `test/unit/mon/test_grant_match.py`, `test_grant_eligibility_honesty.py`(`test_missing_store_facts_are_unknown_not_fail`, `test_the_judgement_covers_only_four_fields`, `test_pass_survives_knowing_nothing_about_the_store`), `test/integration/test_grant_match_api_pg.py`(11개: 통과·실패·차단, 프로필 누락은 unknown, 서울 00:30 만료 경계, 상세와 목록 일치), `test/integration/test_grant_ingest.py`(5개), `test/integration/test_grant_deadline_sweep_pg.py`(12개: 7일·3일 알림, 중복 방지, 오전 9시 이전 무동작, 자격 unknown 매장 안내 등), `test/security/test_grant_deadline_isolation_pg.py`, `test/unit/runtime/test_grant_deadline_composition.py`, `test/unit/deploy/test_grants_ingest_job.py`, 도메인 단위 시험 다수. | 평가 공백 | 공고 개정, 첨부 누락, stale 원천(신선도 만료)에서 확정 금지를 실제 DB 상태로 확인하는 시험이 일부만 있습니다. `_freshness`의 만료가 `source_stale_or_unversioned` 차단 사유가 되는 것은 `test/integration/test_grant_match_api_pg.py:133`(`stale-pass` 항목)가 확인합니다. 그러나 stale 공고를 '적합'으로 표시하지 않는지 화면 수준까지 확인하는 시험은 확인하지 못했습니다. 지역·매출 요건이 있는 공고 원문을 넣었을 때 `fail` 또는 `unknown`이 되는 시험은 없습니다(결함 때문에 불가능). |
| 화면 | `web/app/store/grants/page.tsx`(26줄, `parseGrantView` 사용), `web/app/store/grants/[opportunityId]/page.tsx`(49줄), `web/app/store/grants/dossiers/[caseId]/page.tsx`(39줄). 웹 프록시 `web/app/api/grants/...`. 웹 시험 `web/lib/grant-opportunity.test.ts`, `web/lib/grant-dossier.test.ts`. e2e `e2e/live/tests/11-grants.spec.ts`, `e2e/specs/mon-03-grant-hunter.md`. 하니스 `test/harness/test_grant_screen_reads_the_envelope.py`. | 있음·연결됨 | 정적 확인(웹 시험·e2e는 실행하지 않음). 마감 알림을 읽는 화면은 위 act 행처럼 연결돼 있지 않습니다. |

분류 요약: 있음·연결됨 3(source, act, 화면; source와 화면에는 위 비고), 결함 2(compute, prepare), 평가 공백 1(verify).

평가 공백
- 원문이 개정된 공고(같은 `external_id`, 다른 마감일)를 다시 수집했을 때 카탈로그와 알림이 어떻게 되는지 확인하는 시험이 없습니다. 현재 시험은 반대로 '중복 스킵'을 고정합니다.
- 공고에 지역·매출·직원수 조건이 있고 매장 프로필이 그 조건 밖일 때 `fail`이 나오는지, 원천에 조건이 아예 없으면 `unknown`(미확인)으로 읽어야 하는지 구분하는 시험이 없습니다. 현재는 '조건 없음'과 '조건을 추출하지 못함'이 구별되지 않습니다.
- 첨부 파일 누락을 표현하는 데이터 자체가 없습니다.

외부 조건
- 공식 원천은 기업마당 공개 API이며 인증키(`parts._BIZINFO_CRED_REF`)와 egress 정책이 필요합니다. K-Startup과 지자체 크롤은 레지스트리에 있으나 수집 조립은 기업마당 하나만 확인했습니다(`runtime.py:520-550`). 지금 로컬에서 대역 없이 확인할 수 있는 범위는 합성 `GrantCatalog` 입력으로 하는 수집, 판정, 알림 계산까지입니다. 실제 기업마당 응답의 개정 사례는 외부 호출이 필요하므로 이 조사에서 확인하지 못했고 보류 조건을 해제하지 않았습니다.

다음 B단계 후보
1. 자격 요건 추출 계약과 `_grant()` 연결: `grants_catalog`에 요건 열(지역, 매출 상한, 직원수 구간, 요건 추출 여부)을 추가하거나, 추출 여부가 `unknown`이면 `unknown` 판정이 나오도록 `_grant()`와 `explain_eligibility`를 고칩니다. 변경 파일: 새 마이그레이션, `src/infrastructure/api/grants.py:606-618`, `src/domain/services/grant_match.py`, `src/application/use_cases/ingest_grants.py`. 시험: `test/unit/mon/test_grant_eligibility_honesty.py` 확장 + `test_grant_match_api_pg.py` 확장. 확인할 상태: 지역 요건이 있는 공고를 다른 지역 매장이 열면 `fail`, 요건을 추출하지 못한 공고는 `unknown`으로 보입니다. grants.py는 F031도 같이 쓰므로 순서 조율이 필요합니다.
2. 공고 개정 처리: 같은 `external_id`의 내용 해시가 바뀌면 새 version 행을 추가하고(옛 행은 보존), 감지 큐에 개정 이벤트를 만듭니다. 변경 파일: `ingest_grants.py`, `detect_changes.py`, 마이그레이션(`grants_catalog_external_id_key` UNIQUE 제약을 (external_id, 내용 해시)로 바꾸는 변경 포함, 기존 행 보존 확인 필요). 시험: `test_grant_ingest.py`의 `test_ingest_is_idempotent_on_external_id`는 그대로 두고 '내용이 같을 때만 스킵'을 새 시험으로 추가. 확인할 상태: 마감일을 바꾼 공고를 두 번째로 수집하면 `_version` 값이 달라집니다.
3. 마감 알림의 점주 화면 연결 확인은 PLAN70 Phase 6.9와 겹치므로 이 기능에서는 후보로 두지 않고 겹침 사실만 표시합니다.

## P71-F031 · 신청 직전 dossier·서류 준비·사람 제출 인계

사용자 결과: 점주가 적합 후보로 확인한 공고에 대해 필수 자료와 초안을 제출 직전 상태까지 준비받고, 부족한 질문과 마감 기한을 확인하며, 실제 제출은 사람이 직접 하고 그 사실을 기록합니다. 시스템은 자동 제출하거나 제출 완료로 표시하지 않습니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 입력은 F030의 공고 `grants_catalog` 한 건과 매장 프로필, 점주 동의, 승인된 문서 참조입니다. 생성 `POST /v1/grants/{opportunity_id}/dossiers`(`src/infrastructure/api/grants.py:2181`, 서비스 `create_dossier` `:1454-1630`, 본문 `GrantDossierCreateBody` `:195-212`). 생성 시 공고 버전 일치(`:1495`), 신선도·신뢰도·마감·적격 `pass`(`:1500-1509`), 목적별 동의(`:1510-1524`)를 확인합니다. 저장 표 `grant_dossier_cases`, `_questions`, `_answers`, `_document_candidates`, `_document_selections`, `_artifacts`, `_reviews`, `_manual_attestations`, `_supplements`, `_results`(`0060_f06_dossier_cases.sql`). | 있음·연결됨 (일부 결함) | 결함 2건: (1) 질문 대상 필드는 `DossierFactField = Literal[biz_type, region, annual_revenue_krw, employee_count]` 네 개뿐이고(`grants.py:187`, `missing_fact_fields` 최대 4개 `:201`), 공고별 '필수 서류 목록'을 만드는 코드가 없습니다. 필수 서류는 호출자가 `document_candidates`로 넘기는 승인 문서 참조뿐입니다. (2) 생성 가능 조건이 `explain_eligibility`의 `pass`인데(`:1501`), F030에서 적은 대로 카탈로그에 매출·직원수·지역 요건이 실리지 않아 `pass`가 과대하게 나올 수 있습니다. |
| compute | 도메인 상태 기계 `src/domain/entities/grant_dossier.py`(`DossierState` 9개 상태 `:15-24`: `matched_candidate ... ready_for_user_submission, submitted_manually, supplement_requested, result_recorded, cancelled`). 전이: `answer_facts` `:245`, `select_document` `:280`, `start_research` `:299`, `attach_artifact` `:311`, `mark_ready_for_user_submission` `:325`, `record_manual_submission` `:338`, `record_supplement_request` `:351`, `record_result` `:373`, `cancel` `:382`. `external_effect_count` 항상 0(`:227`), `provider_receipt_confirmed` 항상 False(`:231`). 제출 완료 상태 이름이 `submitted_manually`이고 '사용자 수기 증명'이라는 뜻입니다. | 있음·연결됨 | 마감: 생성 때 `deadline > now`(`grant_dossier.py:198`). 이후 검토·수기 제출 기록·job 연결·산출물 부착 시 `_require_current_source`(`grants.py:969-980`, 호출 `:1805`, `:1843`, `:1986`, `:2021`)가 동의 철회, 공고 버전 변경(`:974-976`), 보존 만료(`:977`), 마감 경과(`:979`)를 거절합니다. |
| prepare | 조사 job 생산 `src/infrastructure/agents/dossier_producer.py`(`request_ready_research`, 모든 질문에 답한 건만 선택), tick 안 조립 `src/infrastructure/composition/parts.py:2579`(`build_dossier_research`), job 연결 `dossier_link_seam.py`, 조사 실행 `dossier_runner.py:60-98`(`DossierJobRunner.run_once` `:68`: claim → 초안 → complete/fail, 실패를 완료로 위장하지 않음), 워커 루프 `dossier_worker.py`(테넌트 순회, 한 테넌트 실패가 나머지를 막지 않음), 초안 `dossier_draft_seam.py`(본문은 Storage, 참조만 DB), 그래프 `dossier_graph_seam.py`, 출력 스키마 `dossier_schema.py`. 전문 에이전트에 도구가 없습니다(`dossier_draft_seam.py` 머리말). 워커는 Cloud Run Job `dossier-worker`(`infra/terraform/modules/runtime/main.tf:165-169`, 스케줄 `:283-284`)로 `scripts/workers/run_dossier_worker.py`를 실행합니다. | 있음·연결됨 | 정적 확인. 모델 호출이 들어가는 `dossier_graph_seam`의 실제 실행은 확인하지 않았습니다. 초안의 필드별 근거 인용은 `test/evals/test_dossier_field_citations.py`가 담당합니다(실행 안 함). |
| act | 제출 직전 사람 검토 `POST /v1/grants/dossiers/{case_id}/review`(`grants.py:2256-2267`), 수기 제출 기록 `.../manual-submission`(`:2268-`, 서비스 `attest_manual_submission` `:1827-1892`, 첨부 참조는 이미 선택된 문서의 부분집합이어야 함 `:1850-1851`), 보완 요청 `.../supplements`(`:2284-`), 취소 `.../cancel`(`:2240-`). 외부 제출 라우트는 없습니다(`test_grant_api_has_no_external_submit_route`). 조사 job 취소 시 job을 닫고 이후 예약을 거절합니다(`test_cancelling_a_researching_case_closes_its_job_and_rejects_later_reservations`). | 있음·연결됨 | 작업표 효과 규칙의 '사람의 실제 판정/회신을 별도 증거로 보존' 요건은 `grant_dossier_reviews`와 `_manual_attestations`(제출자, 제출 시각, 포털, 접수 번호 참조, 첨부 참조)가 담당합니다. |
| verify | 시험: `test/unit/mon/test_dossier_case.py`(7개), `test/integration/test_dossier_case_pg.py`(9개: 참조만 저장, 역할·RLS, 질문 전부 답해야 조사 준비, 취소 경합 등), `test_dossier_producer_pg.py`(6개: 같은 건 두 번 요청해도 job 하나, 제한 사실이 projection에 안 들어감, 도구 없음), `test_dossier_runner_pg.py`(4개: `test_producer_and_runner_meet_on_the_queue`, `test_a_failed_run_is_recorded_as_failed_not_completed` 등), `test/e2e/test_grant_dossier_completion.py`(2개), `test/unit/agents/test_dossier_worker.py`(16개), `test/unit/agents/test_dossier_{draft_seam,research_step,schema}.py`, `test/security/test_dossier_{document_purpose,safe_fact_extraction}.py`, `test/harness/test_dossier_action_coverage.py`(6개), `test/harness/test_grant_dossier_entrance.py`, `test/evals/test_dossier_field_citations.py`, `test/unit/deploy/{test_f06_dossier_migration,test_dossier_worker_entrypoint}.py`. | 평가 공백 | 아래 평가 공백 참조. 시험 파일 존재와 수는 정적 확인이며 실행하지 않았습니다. |
| 화면 | `web/app/store/grants/[opportunityId]/page.tsx`(49줄)와 `web/app/store/grants/dossiers/[caseId]/page.tsx`(39줄), 컴포넌트 `web/components/GrantDossierStart.tsx`, `GrantDossierActions.tsx`(각 `.test.tsx` 있음), 라이브러리 `web/lib/grant-dossier.ts`, `web/lib/dossier-actions.ts`, 프록시 `web/app/api/grants/[opportunityId]/dossiers/route.ts`, `web/app/api/grants/dossiers/[...operation]/route.ts`. | 있음·연결됨 | 정적 확인(웹 시험·e2e 실행 안 함). 마감 알림 화면 연결은 F030과 같은 Phase 6.9 미결 사항입니다. |

분류 요약: 있음·연결됨 5(일부 결함 2건이 source 행에 있음), 평가 공백 1. 결함 2건은 F030의 compute 결함과 같은 뿌리를 공유합니다.

평가 공백
- 공고별 필수 서류 목록 대비 선택 문서의 누락을 알려주는 시험이 없습니다(목록 자체가 코드에 없기 때문).
- 마감 경과, 공고 버전 변경 후의 거절을 실제 DB 상태로 확인하는 시험이 각 전이(검토, 수기 제출, job 연결, 산출물 부착)별로 있는지 이 조사에서 확인하지 못했습니다. `_require_current_source`를 직접 겨냥한 시험명은 찾지 못했습니다(추정: 일부 케이스만 존재).
- 근거 없는 초안 차단은 평가 시험(`test_dossier_field_citations.py`)과 스키마 시험이 담당하나 실제 모델 호출 결과로 확인한 기록은 이 조사 범위에 없습니다.
- 제출 완료 오표시 방지는 도메인에서 구조적으로 막혀 있습니다(`submitted_manually`는 수기 증명이고 `provider_receipt_confirmed`는 항상 False). 화면 문구가 이 구분을 지키는지는 정적으로만 확인했습니다.

외부 조건
- 조사 초안 생성은 모델 공급자 호출이 필요하고, 배포된 Cloud Run Job과 스케줄(`dossier_worker_schedule`)은 인프라 조건입니다. 실제 신청 포털 제출은 범위 밖(사람이 수행)입니다. 로컬에서는 모델 대역 없이 질문 응답, 문서 선택, 검토, 수기 제출 기록, 취소, 마감 경과 거절까지 PG 시험으로 확인할 수 있습니다. 단 이 조사에서는 실행하지 않았고, 모델이 필요한 초안 생성 단계는 대역 없이는 확인할 수 없습니다.

다음 B단계 후보
1. 공고별 필수 서류·질문 목록 계약: 공고에서 필수 서류를 담는 구조(F030의 요건 추출 결과를 입력으로 받음)와, 선택 문서 대비 누락 판정 순수 함수 `src/domain/services/`에 신규 추가. 변경 파일: 신규 도메인 서비스, `grants.py`의 `_dossier_envelope`(`:1239-`)에 누락 목록 필드 추가, DTO `GrantDossierDTO`(`:369`). 시험: 신규 단위 시험 + `test_dossier_case_pg.py` 확장. 하위 계약: 030 검토 공고·조건, 053 문서 scope. 확인할 상태: 필수 서류 3개 중 2개만 선택한 dossier에서 누락 1건이 보이고 '제출 직전' 전이가 막힙니다. F030 후보 1과 같은 `grants.py` 영역입니다(순서 조율).
2. 전이별 현재 기준 재검증 시험 보강: 마감 경과·공고 버전 변경·동의 철회·보존 만료 각각에 대해 4개 전이(검토, 수기 제출, job 연결, 산출물 부착)가 거절되는지 조합 시험 하나로 확인하고, 빠진 곳이 있으면 `_require_current_source` 호출 추가. 변경 파일: `test/integration/test_dossier_case_pg.py` 또는 신규 시험. 확인할 상태: 마감일이 지난 뒤 어느 전이도 상태를 바꾸지 못합니다.
3. 제출 완료 표현 가드를 화면 수준으로: `submitted_manually`를 '제출됨'이 아니라 '사용자가 제출했다고 기록함'으로 표시하는지 `web/lib/grant-dossier.test.ts`에서 문구 어휘를 단언. 변경 파일: `web/lib/feature-vocab.ts` 또는 `grant-dossier.ts`와 해당 시험. 선행 조건 없음.

## 영역 요약

분류 개수 (칸 6개 기준, 같은 칸에 두 분류가 걸리면 본문 표의 주된 분류로 셉니다)

| 기능 | 있음·연결됨 | 미배선 | 결함 | 신규 | 평가 공백 | 해당 없음 |
|---|---|---|---|---|---|---|
| P71-F024 정산·입금 대사 | 0 | 0 | 0 | 4 | 1 | 1 |
| P71-F025 직접 원재료비 마진 | 5 (원인 설명 검증기는 하위 미배선) | 0 | 0 | 0 | 1 | 0 |
| P71-F026 월간 재무·현금 일정 | 0 | 0 | 0 | 4 | 1 | 1 |
| P71-F027 월 증빙·세무 전달 | 0 | 2 | 0 | 3 | 1 | 0 |
| P71-F028 세금 참고 추정 | 1 (자동 신고 금지 가드) | 0 | 0 | 4 | 1 | 0 |
| P71-F029 견적·청구·미수 | 0 | 0 | 0 | 5 | 1 | 0 |
| P71-F030 공고 수집·적합 후보 | 3 | 0 | 2 | 0 | 1 | 0 |
| P71-F031 dossier·사람 제출 인계 | 5 (source 칸에 결함 2건 병기) | 0 | 0 | 0 | 1 | 0 |

핵심 관찰
- 작업표의 '현재 코드 단서'가 기능 완성도를 뜻하지 않습니다. 실행 대장도 F024, F026, F027, F028, F029의 참조 파일을 '인접하나 전체 구현은 아님'(`adjacent_not_full_implementation`)으로 표시합니다. 이 조사 결과도 같습니다. `pos_reconciliation.py`는 POS 웹훅 보정 장부(F051 소유), `customer_cases.py`는 문의·리뷰 사례, `return_artifact.py`는 이탈 데이터 반환, `phase2_operations.py`는 세무 코드가 PLAN70 Phase 2에서 지워진 뒤 남은 파일입니다.
- 재무 영역(F024, F026, F028, F029)은 대체로 신규입니다. 정산·입금, 월 비용·현금 일정, 세금 ruleset, 고객 청구 원장 중 어느 것도 표나 코드가 없습니다. 실행 중인 재무 경로는 F025(일 단위 직접 원재료비 마진)뿐입니다.
- 지원사업 영역(F030, F031)은 상태 기계, 동의, 사람 제출 인계, 수집 배치, 알림이 이미 조립돼 있고 시험도 많습니다. 반면 자격 요건 추출과 공고 개정 반영이 비어 있는 것이 사용자 결과를 직접 해칩니다(실행한 확인: 요건 정보가 없는 카탈로그 행 하나로 `explain_eligibility`를 호출하면 4축 모두 `pass`).
- 파일 겹침: `src/infrastructure/api/finance.py`는 F024, F025, F026, F029가 함께 씁니다. `src/infrastructure/api/grants.py`는 F030과 F031이 함께 씁니다. `pos_reconciliation.py`는 F051, `knowledge.py`는 F053, `return_artifact.py`와 `governance.py`는 F060 소유 파일과 겹칩니다. PLAN70 Phase 7·8과의 직접 겹침은 확인하지 못했습니다. 마감 알림의 점주 화면 연결은 PLAN70 Phase 6.9 범위로 코드 주석에 적혀 있어 F030, F031 B단계에서 제외했습니다.

영역 안에서 먼저 할 B단계 후보 3개

1. F030 후보 1, 자격 요건 추출 계약과 `unknown` 처리. 근거: 요건 정보가 없는 행도 `pass`가 되는 것을 직접 실행으로 확인했습니다(`grants.py:606-618`, `ingest_grants.py`의 행 구성). 이 결함이 F031의 dossier 생성 허용 조건(`grants.py:1501`)까지 번지므로 한 번에 두 기능의 사용자 결과를 개선합니다. 외부 호출 없이 합성 `GrantCatalog`와 PG 시험으로 확인할 수 있습니다.
2. F025 후보 1, `ground_margin_explanation`을 마진 원인 조사 응답 경로에 연결. 근거: 검증기와 시험은 있고 `src/` 호출처는 0건입니다. 외부 조건이 없고, 변경 범위가 마진 조사 경로에 한정되며, 완료 상태는 '근거와 다른 숫자의 설명이 응답에서 빠지고 사유 코드가 남음'으로 확인할 수 있습니다. 단 `manager_agent.py`, `manager_reads.py`는 PLAN70 매니저 실행 파일과 겹칠 수 있어 착수 전에 확인해야 합니다.
3. F030 후보 2, 공고 개정 반영(같은 `external_id`의 내용 변경을 새 version으로 보존하고 변경 이벤트 생성). 근거: 수집(`ingest_grants.py`)과 변경 감지(`detect_changes.py:46-48`) 모두 이미 아는 ID를 건너뛰며 `grants_catalog.external_id`에 전역 UNIQUE 제약이 있습니다(`0005_mon03.sql:20-21`). 후보 1과 같은 마이그레이션 영역이므로 후보 1을 먼저 하고 이어서 합니다. 재무 영역의 신규 원장 계열(F024, F026, F029)은 새 마이그레이션과 공통 영업일 규칙이 먼저 필요하고 F050/F051 계약에 걸려 있어 이번 순서에서는 뒤로 둡니다.

## 실행 기록

지시에 따라 닫힌 포트 DSN으로 단위 시험 파일을 하나씩 실행했습니다(W에는 쓰지 않았고 DB에 연결하지 않았습니다). 모두 `-q` 없이 실행했고 exit code는 0입니다.

| 시험 파일 | 결과 | EXIT |
|---|---|---|
| test/unit/mon/test_grant_eligibility_honesty.py | 3 passed | 0 |
| test/unit/mon/test_grant_match.py | 8 passed | 0 |
| test/unit/mon/test_margin_calc.py | 5 passed | 0 |
| test/unit/mon/test_margin_observation.py | 2 passed | 0 |
| test/unit/api/test_finance_pos_eligibility.py | 4 passed | 0 |
| test/unit/api/test_grants_api.py | 2 passed, 1 warning | 0 |
| test/unit/api/test_pos_reconciliation.py | 5 passed | 0 |
| test/unit/mon/test_dossier_case.py | 7 passed | 0 |
| test/evals/test_margin_explanation_grounding.py | 4 passed | 0 |
| test/unit/phase2/test_operations.py | 7 passed | 0 |
| test/unit/api/test_customer_cases_api.py | 4 passed, 1 warning | 0 |

이 통과는 해당 단위 시험의 범위만 뜻합니다. PG 통합 시험, 웹 시험, e2e는 실행하지 않았으므로 이 보고서에서 PG·웹·e2e 시험의 존재를 근거로 '동작함'으로 읽으면 안 됩니다.

추가 확인 1건(W에서 읽기 전용 호출, 임시 스크립트는 scratchpad에 둠): `_grant()`가 만든 요건 없는 카탈로그 행 하나와 업종, 지역, 매출 90억 원, 직원 500명의 다른 매장 프로필을 `explain_eligibility`에 넣었을 때 전체 `pass`, 네 축 모두 `pass`였습니다. 스크립트: `scratchpad/f030_probe.py`.
