# R4 재무 묶음 정찰 보고서 (P71-F024~F029)

상태: 완료. F024~F029 전 항목과 권장 구현 순서를 담았습니다. 모든 근거 경로는 W 작업 트리(`C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저`) 기준 저장소 상대 경로입니다. 읽기 전용 조사이며 코드·DB를 실행하지 않았습니다.

## 목차
- F024 일 마감 정산·입금 차이 대사 (완료)
- F025 상품 직접 원재료비 마진
- F026 월간 재무·이상 비용·현금 일정
- F027 월 증빙 점검과 세무 담당자 전달 (전달 receipt)
- F028 세금 참고 추정·파킹 적립·세무 검토 패키지 (세무)
- F029 견적·수주·납품·고객 청구·미수 (견적)
- 권장 구현 순서와 충돌 지점

---

### P71-F024 · 일 마감 정산·입금 차이 대사
- 현재 구현: 정산 예정·입금 원장이 이미 있다. 표 `settlement_ledger_entries`(`src/infrastructure/persistence/migrations/0284_p71_settlement_ledger_entries.sql:18`)는 추가 전용이고 UPDATE 거부 트리거(`:106-123`)와 모양 CHECK 두 개(`:50`, `:67`)를 갖는다. 저장소 `src/infrastructure/persistence/settlement_ledger_repository.py:96`, 유스케이스 `src/application/use_cases/settlement_ledger.py:32`, API 4개(`src/infrastructure/api/settlement_ledger.py:314`, `:322`, `:335`, `:374`)와 매장별 마감 시각 설정(`0296_p71_store_business_day_setting.sql:3`), 웹 `web/components/SettlementWorkspace.tsx`가 있다. 부분 입금·통화 불일치·멱등 재수신·`forbidden_claims`는 시험이 있다(`test/integration/test_settlement_ledger_pg.py:141`, `:257`, `:195`, `:173`).
- 현재 구현에 없는 것: 거래별 취소 행, 입금 한 건이 여러 정산서를 채우는 경우, 잘못 입력한 행의 정정·철회, `sales` 대비 총액 대조, 관리자 Agent 읽기 도구. 외부 원천(카드사·배달 앱·은행) 연동은 범위 밖이다.
- 작업표 대비 공백:
  1. 잘못 입력한 정산서·입금을 고칠 길이 없다(막다른 길). 0284는 오류 메시지에서 '새 참조로 정정을 기록하라'고 안내한다(`0284_...sql:113`). 그러나 같은 원천 이름의 기간이 겹치면 거절하므로(`settlement_ledger_repository.py:238-252`, 시험 `test_overlapping_periods_from_the_same_source_are_rejected` `test/integration/test_settlement_ledger_pg.py:298`) 같은 기간의 정정 정산서는 새 참조로도 저장할 수 없다. 잘못 입력한 입금은 철회 수단이 없어서, 새 참조로 다시 입력하면 같은 정산서에 두 번 합산된다. 삭제는 매장 파기 절차뿐이다(`0284_...sql:14-15`). 읽는 상태(`overdeposited`, `unlinked_deposits`)만 있고 이를 해소하는 쓰기 경로가 없다.
  2. 익일 취소의 영업일 배정 함수가 소비자 0이다. `assign_cancellation`은 도메인과 단위 시험에만 있고(`src/domain/services/business_day.py:87`, `test/unit/domain/test_business_day.py:94`) 원장 입력 어디에서도 호출되지 않는다(Grep 결과 `src/` 호출처 0건). 취소는 정산서의 `cancel_minor` 합계 한 칸으로만 들어오므로, '익일 취소가 어느 정산서에 속하는가'를 원장이 판정하지 못하고 점주가 암묵적으로 정한다. view-024.edge의 '익일 취소' 항목이 도달 불가다.
  3. 입금 한 건은 정산서 한 건만 가리킬 수 있다(`settles_label_key`/`settles_ref` 단일 쌍, `0284_...sql:43-44`, `:76`). 카드사 합산 입금은 점주가 임의로 쪼개 입력해야 하고, 쪼갠 금액은 은행 거래 원본과 맞지 않는다(stream-f024 보고서 '미완료·위험' 2항이 인정한 공백).
  4. 입금 연결은 입력 시점에 고정된다. 연결 없이 들어온 입금(`no_settlement_reference`)은 나중에 정산서와 연결할 수 없다(UPDATE 거부, 같은 참조에 다른 내용은 409 `settlement_entry_conflict` `settlement_ledger_repository.py:203-204`). 따라서 `unlinked_deposits`는 한 번 생기면 영구 경고로 남고, 위 1번과 같은 원인이다.
  5. `sales` 원장과 정산 총액을 대조하지 않는다. 정산서 `gross_minor`는 점주 입력값이고 판매 원장과 연결 지점이 없다(`0284_...sql:10-12`가 의도적으로 분리했다고 적음). 작업표 입력 '거래·취소·정산' 중 거래가 빠져 있고, '매출/정산/입금 혼동' 분석 초점 중 매출 쪽 대조 시험이 없다.
  6. 관리자 Agent 읽기 도구가 없다. `src/infrastructure/agents/tools/manager_reads.py`와 `manager_*.py`에 settlement 참조가 없다(Grep 0건). 정산 대사는 화면에서만 볼 수 있어, 작업표 '효과·판정'의 Agent 근거 사용이 도달 불가다. `forbidden_claims`를 그대로 전달해야 한다는 인계(stream-f024 '통합 시 주의')가 이행되지 않았다.
  7. 화면 능력 불일치. 웹 입력 양식은 정산서의 기간을 별도 입력이 아니라 '조회 기간' 선택값으로 만든다(`web/components/SettlementWorkspace.tsx:90`, `period_start_at: ${from}...`). 입금 연결 선택지도 현재 불러온 보고서의 정산서로만 한정된다(`:83`, `:138`). 따라서 조회 범위 밖 정산서를 채우는 입금은 화면에서 연결할 수 없는 반면 API는 허용한다(시험 `test_a_deposit_for_an_older_statement_is_linked_even_if_the_statement_is_out_of_range` `test_settlement_ledger_pg.py:377`).
  8. 불변식 일부가 앱 코드뿐이다. 기간 겹침 검사는 어드바이저리 락 아래 앱 코드이고 DB 제약이 없다(stream-f024 보고서 '미완료·위험' 7항, `settlement_ledger_repository.py:238-252`). 다른 작성자(직접 INSERT)는 우회할 수 있다. 입금의 통화와 가리키는 정산서 통화의 일치도 앱 코드에만 있다(`:315-330`).
  9. 마감 시각 변경에 감사 기록이 없다. `stores.business_day_cutoff_hour` 직접 UPDATE만 있고(`settlement_ledger_repository.py:148-153`) 변경자·시각을 남기지 않으며 `GRANT UPDATE (business_day_cutoff_hour)`는 app 역할 전체에 열려 있다(`0296_...sql:5`).
- 첫 반례 시험 후보:
  1. `test_a_mistaken_deposit_can_be_voided_and_no_longer_counts` — 입금 A를 정산서 S에 연결해 입력한 뒤, 같은 금액의 정정 입금 A'를 새 참조로 넣고 A를 철회하면 S의 `deposited_minor`가 한 번만 합산돼야 한다. 현재는 철회 입력이 없어 A와 A'가 모두 합산돼 `overdeposited`가 된다(실패). 픽스처: `ledger` PG 서비스(기존 `test_settlement_ledger_pg.py`의 fixture).
  2. `test_a_corrected_statement_for_the_same_period_is_accepted_as_an_adjustment_not_overlap` — 정산서 S를 입력한 뒤 같은 원천·같은 기간에 정정 정산서를 보내면 겹침 거절(`PERIOD_OVERLAP`)이 아니라 이전 행을 대체하는 정정으로 기록되고, 대사는 최신 정정만 쓰며 이전 행을 목록에 남겨야 한다. 현재는 422로 거절된다(실패).
  3. `test_next_day_cancellation_lands_on_the_original_business_day_statement` — 영업일 경계를 넘어 취소된 거래의 취소를 원장 입력으로 받으면 `assign_cancellation` 결과대로 어느 정산서 `cancel_minor`에 반영되는지 확정돼야 한다. 현재는 입력 경로가 없어 시험 자체를 쓸 수 없다. 픽스처: 야간 마감 시각(5시) 매장, 거래별 취소 행.
- 구현 크기: M(1~2일). 정정·철회 행 종류 추가(새 migration, 추가 전용 유지, 대사 규칙 변경, 단위+PG 시험)가 핵심이고, 거래별 취소와 합산 입금은 L 규모라 별도 후속으로 쪼갠다.
- 사용자 결정이 필요한가: 예. '잘못 입력한 정산서·입금은 철회·대체 행으로 정정하는가, 아니면 매장 관리자가 삭제하는가' 한 줄 질문이 필요하다. 추가 전용 원칙(`0284_...sql:14`)을 유지하는 철회·대체 행이 기본 권고이며, 이 선택이 F026·F027의 확정 지출 변경 규칙과 같은 모양이어야 하므로 먼저 정해야 한다.

---

### P71-F025 · 상품 직접 원재료비 마진과 원인 조사
- 현재 구현: 결정론 계산과 읽기 모델이 있다. `src/domain/services/margin_calc.py:38-90`이 메뉴별 마진, `src/infrastructure/api/finance.py:983` `margins()`가 하루 단위 읽기 모델(`metric_name=direct_cost_margin_krw`, `forbidden_claims`)을 만든다. 설명 근거 검증기는 관리자 답변 경로에 연결돼 있다. `src/domain/services/margin_explanation.py:316` `ground_declared_margin_claims`와 `src/infrastructure/agents/tools/manager_margin_grounding.py`가 `manager_answer`와 최종 문장 경로에서 근거 없는 마진 답변을 보류한다(단위 시험 `test/unit/agents/test_manager_margin_grounding.py` 약 35개, PG 시험 `test/integration/test_manager_margin_grounding_pg.py`). 이 run에서 마진 조회 결과를 읽었다면 `margin_claims` 없는 답변도 `no_claims`로 보류된다(`manager_margin_grounding.py:143-149`).
- 현재 구현에 없는 것: 두 기간 비교 도구, 근거 사실 11종 중 9종의 근거 생성기, 답변 본문의 선언되지 않은 문장 검사, 정정 뒤 옛 분석(스냅샷·예외·Case)의 무효화.
- 작업표 대비 공백:
  1. 어휘는 11개인데 근거가 만들어지는 것은 2개뿐이다. `_ALLOWED_CLAIMS`에 변동·단위 원가·판매가·수량·`missing_recipe`·`unusual_discount`가 있다(`margin_explanation.py:22-34`). 그러나 `margin_evidence_from_projection`은 `direct_cost_margin_krw`, `direct_cost_margin_rate`만 채운다(`:301`, `:304`). 나머지 9개를 선언하면 항상 `unsupported_claim`으로 보류된다(`:221`). 어휘를 읽는 곳(도구 설명·보류 응답)만 있고 사실을 쓰는 곳이 없다. view-025.normal의 '부족 자료를 요청'(예: `missing_recipe`)과 view-025.edge의 '원인을 과장하지 않음'을 근거로 뒷받침할 수 없다.
  2. 조회 도구가 하루 한 날짜만 받는다. `manager_margin_evidence`/`manager_margin_compute`의 입력은 `business_date` 하나다(`src/infrastructure/kernel/policy_hook.py:246-247`, `src/infrastructure/agents/tools/manager_reads.py:51-57`). 변동 주장(`direct_cost_margin_change_*`)을 만들 두 기간 비교 근거가 없고, 같은 기간·같은 단위 대조(작업표 '동일 기간·단위')를 코드가 판정하지 않는다. `margin_trend`(`finance.py:1527`)는 API에만 있고 관리자 도구가 아니다.
  3. 답변 본문의 나머지는 검사하지 않는다. `ground_declared_margin_claims`는 선언된 주장 문장이 본문에 들어 있는지만 본다(`margin_explanation.py:357`). 본문 전체의 숫자·단정 문장은 스캔하지 않는다. 따라서 근거와 맞는 선언 문장 뒤에 '순이익 120만원, 원인은 신메뉴 출시' 같은 문장을 붙여도 통과한다. stream-f025 보고서가 같은 한계를 '미완료'로 인정했다(6절 '연결 범위의 한계').
  4. 정정 뒤 옛 분석을 차단하는 쓰기·읽기가 없다. `margin_snapshots.recipe_watermark`/`sales_watermark`는 저장만 되고 어떤 코드도 현재 원천과 비교하지 않는다(Grep: `src`에서 읽는 곳은 DTO 에코 `finance.py:1493-1494`뿐). `margin_exceptions.state`는 `CHECK (state = 'open')`이라 닫히거나 대체되는 상태 자체가 없다(`src/infrastructure/persistence/migrations/0066_margin_observations.sql:68`). 과거 날짜로 `effective_from`을 소급한 원가 입력(`finance.py:1638`)이나 판매 정정이 들어와도 이미 투영된 Case(`finance.py:1416-1479`)와 열린 예외는 그대로 남는다. view-025.edge의 '정정 후 옛 분석 차단'은 도달 불가다.
  5. 단위 불일치를 표현할 필드가 없다. `menu_costs`에는 단위 열이 없고 `unit_cost_krw`는 메뉴 1개 기준 값이다(`finance.py:335-348`). 판매 행은 `units_sold`가 없으면 `qty`로 대체한다(`finance.py:742-743`). 레시피 단위(g·ml)와 판매 단위(인분)가 다를 때 이를 감지·거절하는 코드가 없다. 작업표 edge의 '단위/기간 불일치' 시나리오는 시험으로 만들 수 없다.
  6. 마진 경로와 별개로 매출 쪽 기준이 '판매가 설정 x 수량'이다(`MarginReadModelDTO.sales_value_basis` `finance.py:266-268`). 실제 결제 금액은 쓰지 않는다. 이는 DTO에 이름으로 드러나 있어 결함은 아니나, F024 정산서 총액과 연결되지 않아 두 숫자가 다를 때 원인을 설명할 근거가 없다(F024 공백 5와 같은 뿌리).
- 첫 반례 시험 후보:
  1. `test_grounded_margin_sentence_with_an_undeclared_net_profit_sentence_is_withheld` — 근거와 일치하는 `direct_cost_margin_krw` 선언 문장에 '순이익은 N원입니다' 또는 '원인은 X 때문입니다'를 덧붙인 본문이 `withheld_margin_response`에서 `grounded`가 아니어야 한다. 현재는 통과한다(실패). 픽스처: `test/unit/agents/test_manager_margin_grounding.py`의 `ScriptedChatModel`과 근거 ToolMessage.
  2. `test_a_cost_correction_backdated_after_a_snapshot_marks_the_old_exception_superseded` — 스냅샷과 열린 예외를 기록한 뒤 같은 날짜로 소급 `effective_from` 원가를 입력하면, 옛 예외·Case가 `superseded`로 닫히거나 조회에서 `stale_source` 표시가 나와야 한다. 현재는 상태 전이 자체가 없다(실패). 픽스처: `test/integration/test_margin_manual_entry_pg.py` 형식의 PG 픽스처.
  3. `test_two_period_comparison_evidence_supports_change_claims_and_rejects_unit_mismatch` — 두 기간의 증거를 읽는 도구가 `direct_cost_margin_change_krw` 근거를 만들고, 기간 길이가 다르거나 판매 단위가 다른 입력에서는 비교를 거절해야 한다. 현재는 도구가 없다.
- 구현 크기: M(1~2일). 선언 외 본문 검사와 두 기간 근거(후보 1·3)가 핵심이며 새 읽기 도구 등재가 `manager_reads.py`, `policy_hook.py`, `manager_workload_catalog.py` 세 곳에 걸쳐 충돌 지점이다. 예외 무효화는 migration 한 개와 상태 전이 추가로 S~M이다.
- 사용자 결정이 필요한가: 아니오. 결정론 규칙과 이미 정해진 금지 어휘(순이익·원인 확정)를 확장하는 일이다. 다만 '단위'를 새 열로 받을지는 구현 중 제품 규칙을 건드리므로, 착수 시 단위 열 도입 여부를 한 줄 확인하는 편이 안전하다.

---

### P71-F026 · 월간 재무·이상 비용·현금 일정
- 현재 구현: 월 단위 재무 장부와 현금 일정은 없다. 비용 쪽에서 존재하는 것은 모두 추정 입력이다. 메뉴 원가 `menu_costs`, 메뉴 변동비 `menu_variable_costs`, 매장 월 고정비 한 칸 `store_fixed_costs`(`src/infrastructure/persistence/migrations/0090_contribution_margin_inputs.sql`, 입력 `src/infrastructure/api/finance.py:393`), 입고 수량 x 발주 제안 단가로 만든 매입 추정(`src/infrastructure/persistence/tax_handoff_repository.py:155-199`)이다. 가장 가까운 월 집계는 F027의 62일 이내 임의 기간 CSV(`src/domain/services/tax_handoff.py:29`)이며 달력월 경계와 확정/추정 구분이 없다.
- 현재 구현에 없는 것: 지출 건별 원장, 확정·추정·미확인 상태, 증빙 연결, 예정 지출, 현금 일정, 중복·누락 규칙, 비용 이상 규칙. `payment_obligations`는 PLAN70 Phase 2에서 삭제됐다(`0177_plan70_drop_unused_db_objects.sql`). 2026-10-17 시점에도 `src`와 `web`에서 expense·cash_flow·cash_schedule·payables·월 재무 어휘 검색 결과가 모델 비용 원장(`src/infrastructure/model/spend_ledger.py`) 외에 0건이다.
- 작업표 대비 공백:
  1. 지출의 원천 자체가 없다(source 신규). 작업표 입력 '월 거래·비용·예정 지출'에서 거래만 있고 비용은 설정값 곱셈이다. 입고 기반 매입도 '발주 제안 단가 x 입고 수량'이라고 파일 안에 스스로 밝힌다(`tax_handoff.py:63` `PURCHASE_BASIS`). 따라서 '확정 지출'에 해당하는 행이 어디에도 존재할 수 없고, view-026.normal의 '확정/추정 비용을 분리한 점검'이 구성 불가다.
  2. 상태 어휘가 없다. 확정·추정·미확인을 가르는 열거형이나 CHECK가 코드 어디에도 없다(Grep 0건). 이 구분은 F027 점검 행의 `gap` 코드(`tax_handoff.py:46-57`)에 문자열로 흩어져 있어 월 점검 계약으로 재사용할 수 없다.
  3. 예정 지출이 없다. 지급 예정일·금액을 담는 표가 없으므로 view-026.edge의 '예정 지출의 확정 처리 방지'는 방지할 대상이 없어 시험을 쓸 수 없다. 구현할 때는 예정 행이 확정 합계에 들어가지 않는다는 DB CHECK 또는 별도 표 분리가 먼저다.
  4. 중복·이중 집계 방어가 구조에 없다. F027은 입고 기록 멱등 키(`0056_f07_inventory_proposals.sql:133-150`의 `idempotency_key` UNIQUE)에만 기대고, 같은 비용이 입고 기록과 증빙 업로드 두 경로로 들어올 때를 걸러낼 키가 없다. 작업표 edge의 '이중 집계'와 '늦은 증빙'(증빙이 월 마감 뒤 도착해 기존 월 숫자가 바뀌는 경우)을 표현할 정정 규칙도 없다.
  5. 달력월 경계 함수가 없다. 영업일 규칙은 일 단위뿐이다(`src/domain/services/business_day.py:69-105` `business_date_of`, `business_day_window`, `business_period`). 야간 영업 매장의 월 첫날 새벽 매출이 어느 달에 들어가는지 정한 월 규칙이 없다. F024와 같은 규칙을 공유해야 한다(astage-finance 후보 2도 같은 결론).
  6. 이상 비용 규칙이 월 비용을 보지 않는다. 기존 이상 5유형은 직접 원재료비 마진 이상이다(`src/domain/services/margin_observation.py:17-23`, `finance.py:448`의 type 목록 `cost_jump` 등). 월 비용 대 직전 월 비교, 근거 없는 이상 금지(기준값을 `baseline`으로 남기는 형식)는 새 규칙이다.
  7. 재판단 연결이 없다. 마진 예외는 Case로 투영되지만(`finance.py:1416-1479`) 월 점검 결과를 Case로 올리거나 정정 뒤 다시 판단하는 경로는 없고, 마진 예외 상태가 `open` 하나뿐이다(F025 공백 4와 같은 뿌리).
  8. 불변식이 DB에 없다. 새 원장이 없으므로 '확정 합계에 추정 금액이 섞이지 않는다', '예정 지출은 확정으로 바뀌려면 증빙 행이 필요하다'를 강제하는 CHECK·트리거가 전부 새로 필요하다. 다른 작성자 우회를 막으려면 F024처럼 추가 전용·UPDATE 거부 트리거와 매장 파기 울타리 등재(`0285`, `governance.py`, `store.py`, `return_artifact.py`, `test/conftest.py` `_DB_TABLES`)가 한 묶음이다.
  9. 화면이 없다. 월 재무·현금 일정 라우트가 `web/app`에 없고, 새 화면은 등록부 넷(`e2e/qa/screens.manifest.ts`, 설정 항목, 어시스턴트 표면, 글꼴 부분집합)을 지나야 한다.
- 첫 반례 시험 후보:
  1. `test_a_scheduled_payment_never_counts_in_the_confirmed_total` — 같은 달에 확정 지출 100,000원과 예정 지출 50,000원을 넣고 월 요약을 읽으면 `confirmed_krw=100000`, `scheduled_krw=50000`이 따로 나와야 하고 확정 합계가 150,000이 되면 실패다. 현재는 저장 경로 자체가 없어 시험을 쓸 수 없다. 픽스처: 새 지출 원장 PG 서비스.
  2. `test_the_same_receipt_arriving_by_two_paths_is_counted_once` — 같은 공급자 영수증을 입고 기록과 증빙 연결로 두 번 넣으면 월 확정 지출이 한 번만 합산돼야 한다. 현재는 두 경로를 묶는 키가 없다.
  3. `test_a_receipt_dated_last_month_but_arriving_this_month_corrects_last_month_without_rewriting_it` — 지난 달 증빙이 늦게 와도 지난 달 요약은 정정 행으로 바뀌고 이전 요약의 해시는 보존돼야 한다. 현재 월 요약이 없다.
- 구현 크기: L(3일 이상). 새 원장 표(지출·예정 지출·증빙 연결), 상태 열거형, 월 경계 규칙, 월 요약 읽기, 이상 규칙, 화면이 모두 신규다. F024의 정정 행 규칙과 F027의 증빙 manifest가 선행하므로 단독 착수하면 이 둘과 모양이 갈라진다.
- 사용자 결정이 필요한가: 예. '증빙 문서가 연결되지 않은 점주 입력 지출도 확정 지출로 세는가, 증빙 연결이나 점주 확정 표시가 있어야만 확정으로 세는가' 한 줄 질문이다. 이 선택이 확정 합계 정의와 F028 세무 입력 범위를 모두 정한다.

---

### P71-F027 · 월 증빙 점검과 세무 담당자 전달 (전달 receipt)
- 현재 구현: 읽기 전용 CSV 생성만 있다. `GET /v1/finance/tax-handoff`(미리보기)와 `/file`(다운로드)이 같은 기간 자료를 만들어 UTF-8 BOM CSV와 sha256을 돌려준다(`src/infrastructure/api/tax_handoff.py:157-186`). 숫자는 마진 화면과 같은 함수로 만든다(`src/infrastructure/persistence/tax_handoff_repository.py:106-140`). 응답은 `professional_review_done=False`, `external_effect_count=0`을 항상 담고(`tax_handoff.py:107-108`), 화면은 '이 파일을 어디에도 보내지 않는다'고 밝힌다(`web/components/TaxHandoffWorkspace.tsx:39-40`, `:87`). 시험은 `test/integration/test_tax_handoff_pg.py` 9개이며 그중 `test_building_the_file_writes_nothing`(`:372`)이 '쓰기 없음'을 고정한다.
- 현재 구현에 없는 것: 증빙 문서 목록(manifest)과 누락 점검, 준비본 저장, 승인, 수신자, 만료, 전달 receipt, 수령 확인, 전문가 검토 기록. 즉 작업표 '원본 증빙·기간·수신자·승인 → manifest·전달 version·제한 접근'의 입력 중 기간만 있다.
- 작업표 대비 공백:
  1. 전달 receipt가 없다. 파일은 요청 때마다 현재 데이터로 새로 만들어지고 어디에도 저장되지 않는다(`src/application/use_cases/tax_handoff.py:50-66`은 저장 포트를 받지 않는다). 따라서 '무엇을 누구에게 언제 넘겼는가'를 증명할 행이 없고, 점주가 내려받은 바이트와 나중에 세무 담당자가 받은 바이트가 같은지 대조할 수 없다. 늦은 정정이 들어오면 같은 기간·같은 URL이 다른 해시를 내므로 옛 파일과 구별되지 않는다. 읽는 곳(`content_sha256`)만 있고 그 해시를 기록하는 쓰기 경로가 없는 상태이다.
  2. 상태 어휘가 없다. 작업표 '전달과 전문가 검토 완료를 구별'을 표현할 값이 코드에 하나도 없다. 같은 레포에 모양이 갖춰진 선례가 둘 있다. 알림 전달 단계 `src/domain/value_objects/delivery_stage.py:1-60`(prepared·published·accepted·reached·read·unknown, 증거 시각이 있어야만 해당 단계가 성립하고 단계 건너뜀을 거부)와 주문 수기 기록 `manual_order_attestations`(`provider_receipt=false` CHECK, `0056_f07_inventory_proposals.sql:110-125`)이다. F027은 이 둘을 재사용해 `prepared → approved → handed_over_by_owner → acknowledged_by_recipient`와 별도 증거 `expert_review_recorded`를 두어야 하며, 마지막 값은 Store OS 판단이나 모델 응답으로 쓸 수 없다.
  3. 승인 근거가 없다. 승인 뒤 수신자나 파일이 바뀌면 전달이 막혀야 하는데, 승인 대상(범위·해시·수신자)을 묶는 표가 없다. 기존 선례는 이탈 반환의 승인 선택(`0138_return_approved_selection.sql`)과 `canonical_payload_hash`(승인 해시, `src/domain/value_objects/approval.py`)이다. F031 최종 패킷도 `final_application_facts_checked`, `manual_submission_by_user` 같은 확인 항목을 도메인 값으로 갖지만(`src/domain/value_objects/grant_submission_packet.py:20-27`) 저장·API는 연결돼 있지 않다.
  4. 증빙 manifest가 없다. 업로드 문서는 월·증빙 종류·기간 필드가 없는 지식 문서다(`src/infrastructure/api/knowledge.py:106-123`의 `KnowledgeUploadBody`는 `store_id, filename, content_type, content_base64, uploader_context`뿐). 문서 요약은 `manifestDigest`와 `trackId`를 갖지만(`src/infrastructure/api/document_revisions.py` `DocumentSummary`) 월 증빙으로 분류할 연결 표가 없다. 업로드를 호출하는 웹 화면도 `web/app/api/standard-revisions/[...operation]/route.ts:22`의 기준 문서 경로뿐이다. 그래서 '3건 중 1건이 빠진 달'의 누락 점검은 입력이 없어 도달 불가이고, F027의 점검 행(`GAP_CODE_PREFIXES` `src/domain/services/tax_handoff.py:46-57`)은 매출·매입 자료 공백만 말하지 증빙 문서 누락은 말하지 않는다.
  5. 수신자 모델이 없다. 세무 담당자 정보를 담는 엔티티·표가 없다(Grep: `세무사`, `accountant`, `tax_preparer`는 파일 생성 코드 안의 안내 문구뿐). 수신자 변경 감지, 만료, 본인 확인을 시험할 대상이 없다.
  6. 제한 공유(F060)가 선행 의존이다. 이 레포에는 만료 있는 제한 접근 구현이 없다(`expires_at`을 쓰는 곳은 에이전트 메모리·후속 질문·세금계산서 승인 유효 기간이고 외부 수신자용 접근 토큰이 아니다). 실제 외부 효과(이메일·공유 링크)는 외부 채널 계정이 필요한 조건이므로, 이 슬라이스에서 구현 가능한 범위는 '점주가 직접 전달했다는 증거를 남기는 receipt'까지이다. 이 한계를 화면에서 '발송됨'으로 표기하면 안 된다.
  7. 화면 능력이 백엔드보다 좁다. 화면은 파일을 만들어 내려받기만 하고(`TaxHandoffWorkspace.tsx`), 점검 항목은 보여주되 어떤 단계도 기록하지 않는다. 승인·전달·수령 기록이 새로 생기면 화면과 BFF(`web/lib/tax-handoff-bff.ts`)에 쓰기 경로가 처음 생기므로 BFF 경로 일치 센서(`test_bff_backend_path_parity.py`)와 등록부 넷을 다시 지나야 한다.
  8. 기존 센서와 충돌할 지점이 있다. `test_building_the_file_writes_nothing`(`test_tax_handoff_pg.py:372`)과 `external_effect_count=0` 응답은 '생성 호출은 쓰지 않는다'는 뜻이므로, receipt는 별도 쓰기 경로(`POST`)로 두고 생성 GET은 그대로 읽기 전용으로 남겨야 한다. 한 호출에 합치면 이 센서가 올바르게 실패한다.
- 첫 반례 시험 후보:
  1. `test_a_handover_after_the_period_data_changed_is_refused_with_the_approved_hash` — 파일을 준비본으로 승인한 뒤 같은 기간에 판매 정정을 넣고 전달 기록을 요청하면, 승인된 해시와 현재 해시가 달라 거절돼야 한다(또는 승인된 옛 바이트로만 기록). 현재는 승인·준비본이 없어 시험을 쓸 수 없다. 픽스처: `test_tax_handoff_pg.py`의 `world` 픽스처에 준비본 표.
  2. `test_delivery_receipt_is_not_expert_review_and_cannot_be_forged_by_the_client` — 전달 기록 요청 본문에 `acknowledged`·`expert_review_done` 같은 필드를 넣으면 422(extra forbid)이고, 전달 기록만으로 응답의 `expert_review_recorded`는 거짓이어야 한다. 상태 값은 서버가 증거 행(수령 확인 별도 기록)에서만 계산해야 한다.
  3. `test_a_monthly_evidence_check_lists_the_missing_kind_without_a_document_id` — 한 달에 필요한 증빙 종류 3개 중 2개만 업로드한 상태에서 점검을 읽으면 빠진 1개가 문서 id 없이 목록으로 나와야 한다. 현재는 분류 필드가 없어 구성할 수 없다.
- 구현 크기: L(3일 이상). 준비본 저장(StoragePort 사용), 승인 해시, receipt 상태 표, 수령 확인 기록, 증빙 분류 연결 표, 누락 점검 순수 함수, 화면의 쓰기 경로가 모두 신규이다. 외부 전송과 제한 접근(F060)은 별도이다. 하위 분할로는 (a) 상태 어휘·도메인 값 객체와 계약 시험(S), (b) 준비본·승인·receipt 영속(M), (c) 증빙 manifest와 누락 점검(M) 순서가 안전하다.
- 사용자 결정이 필요한가: 예. '세무 담당자에게 전달하는 방식을 점주가 파일을 직접 넘기고 Store OS가 그 사실을 기록하는 수준으로 둘지, 이메일·공유 링크 같은 Store OS 발송 채널을 열지' 한 줄 질문이다. 후자는 외부 채널 계정과 수신자 본인 확인 방법이 필요한 외부 조건이며, 이 슬라이스는 전자를 기본으로 권고한다.

---

### P71-F028 · 세금 참고 추정·파킹 적립·세무 검토 패키지 (세무)
- 현재 구현: 세금 계산·적립·검토 패키지 코드는 없다. 작업표가 가리키는 `src/application/use_cases/phase2_operations.py`는 발주 추천·프랜차이즈 로드맵뿐이고 머리말이 세무 검토 패키지를 PLAN_70 Phase 2에서 지웠다고 적는다(`:1-5`). 삭제 커밋은 `a1fe1fdb`이다. 세무 쪽에 남은 것은 (1) 법령 코퍼스 선적재(`src/infrastructure/okf/law_corpus.py:5`가 'MON-01 노출은 Phase 2'라고 적음), (2) 마진 응답의 제외 비용 목록 `tax`(`src/infrastructure/api/finance.py:106`), (3) 신고·제출 진입점 부재 시험 1개(`test/unit/phase2/test_operations.py:105`), (4) F027의 세무 담당자 전달 CSV이다. F027 CSV는 신고서도 세액 계산도 아니며 스스로 그렇게 밝힌다(`src/domain/services/tax_handoff.py` `_NOTICES`).
- 현재 구현에 없는 것: 세무 ruleset 값 객체·저장 표·효력일·입력 범위, 참고 추정 계산, 파킹 적립 계산, 검토 패키지 준비본, 계산 oracle 시험, 표현 가드, 화면. 2026-10-17 시점에도 `src` 전체에서 tax·부가세·세금 검색 결과는 청구 정책 문구, 마진 제외 비용 목록, F027 파일, 금지 문구 상수뿐이다.
- 작업표 대비 공백:
  1. 전부 신규이다(source·compute·prepare·화면). 특히 '검수된 세무 산식'이라는 입력이 이 레포 어디에도 없다. 같은 구조의 선례는 노무이며 그대로 따르는 것이 안전하다. 법정 계산식은 코드, 법정 값은 `effective_from` 버전의 규칙 데이터로 주입한다(`src/domain/services/labor_payroll.py:3-5`, `LaborRateSet` `:30-53`). 값이 비어 있으면 계산이 거절된다('None=미적재 → 계산 fail-closed' `:46-53`). 규칙 데이터는 독립 검수자가 서명한 묶음으로만 적재된다. 검수자 키링은 배포에 고정된다(`src/infrastructure/persistence/lab01_rules.py:130-181`의 Ed25519 서명 검증, 자격 증빙 참조 `reviewer_credential_ref` `:46`). 이 방식을 세무에 적용해야 '모델 산식 생성 없음'이 코드로 강제된다.
  2. 사람이 줘야 하는 입력이 없다. 세무 규칙 값과 계산 oracle(입력과 기대 세액 범위의 표준 사례)은 세무 전문가가 제공해야 한다. 개발자나 모델이 만든 값으로 oracle을 확정하면 작업표 실패 인수 조건 '모델 산식 생성'을 어긴다. 따라서 이 기능은 전문가 입력 전까지 `계산 거절(규칙 미적재)` 상태로만 완성될 수 있고, 시험은 이름이 분명한 시험 값 ruleset으로 경로와 표현 가드만 고정할 수 있다.
  3. 삭제 전 구현은 복원하면 안 된다. 삭제된 코드는 호출자가 넘긴 `estimated_rate`와 '법률 검토 승인' 불리언으로 계산했고(`git show a1fe1fdb^:src/application/use_cases/phase2_operations.py:261-288`) ruleset·효력일·입력 범위 계약이 없었다. 요청 본문이나 모델이 세율을 정하는 모양이므로 '클라이언트가 권한을 스스로 정하는 필드' 결함의 재현이다. 새 계약은 세율·산식을 요청이나 모델 출력으로 받지 않고 서버가 효력일로 고른 검수 ruleset에서만 읽어야 한다.
  4. 표현 가드가 약하다. 확정 세액·자동 신고 표현을 막는 장치는 둘뿐이고 둘 다 얕다. `ProductAction.action` 문자열에 '세금 신고'가 부분 문자열로 들어 있는지만 거른다(`src/application/use_cases/product_actions.py:87`, `:115`). 따라서 '부가세 신고서를 홈택스에 제출' 같은 표현은 이 검사를 지나가고, 지나가도 실행되지는 않고 R2 제안으로 보류될 뿐이다(`:119-121`). 신고·제출 진입점 부재 시험은 함수 이름 접두어만 본다(`test_operations.py:105`). 관리자 답변 쪽 근거 검증은 마진에만 있으므로(`src/infrastructure/agents/tools/manager_margin_grounding.py`) 에이전트가 모델 지식으로 세액을 말해도 막는 코드가 없다. 레포의 이전 분류기(`keyword_classifier.py`의 범위 밖 처리)는 현재 트리에 없고, `manager_instructions.py`에도 세금 문구가 없다(Grep 0건).
  5. 응답 상태 어휘가 비어 있다. 마진 응답은 `forbidden_claims`/`allowed_claims`를 값으로 둔다(`finance.py:287-295`). 세금 응답에는 이에 해당하는 열거형이 없다. 확정 값이 열거형에 아예 존재하지 않도록 만드는 것이 가장 작은 첫 단계이다(astage-finance 후보 1과 같은 결론).
  6. 검토 패키지 준비본이 F027과 같은 모양이어야 하는데 둘 다 없다. F028 패키지는 '입력 매출 행 id, ruleset 버전, 추정 범위'를 해시로 봉인하고 사람 검수 상태를 별도로 가진다. 이는 F027의 준비본·승인·receipt와 같은 표를 쓰거나 같은 상태 어휘를 공유해야 하므로 F027 설계가 먼저다. 사람의 실제 회신은 모델 응답으로 대체할 수 없다는 작업표 문구에 따라 회신은 별도 증거 행이어야 한다.
  7. 파킹 적립이 정의돼 있지 않다. 삭제된 `ParkingReserve`의 요율·기준(매출 대비 비율인지 예상 세액 기준인지)이 문서나 코드에 남아 있지 않고(커밋 `a1fe1fdb` 이후), 작업표도 산식을 말하지 않는다. 따라서 '적립 권장액'을 세액 추정과 같은 ruleset에 둘지 점주 설정 비율로 둘지 제품 결정이 필요하다.
  8. 외부 효과 경계는 이미 유리하다. 자동 신고는 범위에서 제외이고 제품 표면은 효과를 실행하지 않는다(`product_actions.py:119`). 이 경계를 세금 응답 DTO에도 `external_effect_count: Literal[0]`로 고정하면 된다(마진 응답이 이미 같은 모양 `finance.py:296`).
- 첫 반례 시험 후보:
  1. `test_the_estimate_refuses_to_compute_without_a_reviewed_ruleset_for_the_period` — 효력일에 맞는 검수 ruleset이 없거나 검수자 서명이 없으면 숫자 대신 '규칙 미적재'로 거절해야 한다. 요청에 `rate` 같은 필드를 넣으면 422이다. 현재는 계산 코드 자체가 없어 시험을 쓸 수 없다. 픽스처: `test/unit/domain/test_labor_eligibility.py`처럼 노무 규칙 값을 주입하는 시험과 같은 형식의 시험 값 ruleset(이름에 '시험 값' 명시).
  2. `test_tax_response_cannot_express_a_confirmed_or_filed_state` — 응답 DTO와 상태 열거형에 `confirmed`, `filed`, `final` 값이 없음을 열거형 전수로 단언하고, 문구 어휘에 '확정 세액'이 나오지 않음을 계약 시험으로 고정한다. 현재는 대상 DTO가 없다.
  3. `test_a_tax_amount_in_a_manager_answer_without_estimate_evidence_is_withheld` — 관리자 답변이 세금 계산 근거 도구 결과 없이 세액을 말하면 보류돼야 한다. 현재는 마진 대조기만 있어 통과한다(실패). 픽스처: `test/unit/agents/test_manager_margin_grounding.py`의 `ScriptedChatModel` 형식.
- 구현 크기: L(3일 이상)이며 일부는 착수할 수 없다. (a) 표현 가드 열거형과 계약 시험은 S이다. (b) ruleset 계약과 서명 적재, 효력일 선택, 거절 동작은 M이다. (c) 계산 경로와 검토 패키지는 전문가 규칙 값과 oracle이 없으면 완료로 표시할 수 없다. 화면은 마지막이다.
- 사용자 결정이 필요한가: 예. 두 가지이다. 첫째, '세무 ruleset 값과 계산 oracle을 제공할 세무 전문가(검수자 키와 자격 증빙)를 누가 정하는가'(외부 조건). 둘째, '파킹 적립을 세액 추정 ruleset에 둘지, 점주가 설정하는 비율로 둘지'이다. 첫째가 풀리기 전에는 계산 가능 상태로 표시하지 않는다.

---

### P71-F029 · 견적·수주·납품·고객 청구·미수 (견적)
- 현재 구현: 고객 사업 원장은 없다. 작업표가 가리키는 두 파일은 인접 코드일 뿐이다. `src/infrastructure/api/customer_cases.py`는 문의·리뷰 사례 수명주기이며 머리말이 환불·게시·공급자 실행 경로가 없다고 못박는다(`:1`). 금액·단계 식별자 필드가 없고 주문 연결은 자유 문자열 목록 `order_or_reservation_refs`뿐이다(`:136-138`, 엔티티 `src/domain/entities/customer_case.py:249`). `src/infrastructure/api/finance.py`는 마진이며 고객 청구가 없다. 구독 청구는 별도 모듈이다(`src/infrastructure/billing/`, `0113_billing_charges.sql`). 2026-10-17 시점에도 `src`와 `web`에서 견적·수주·납품·미수·receivable·quotation의 제품 의미 검색 결과가 0건이다.
- 실행 대장 표기가 사실과 다르다. 대장의 `P71-F029`는 `stage=B`, `status=implementing`이고 `local_verification`이 '전자세금계산서 발행 요청 조회 포트, DTO, 승인 규칙 use case'를 적는다. 그 구현은 l7tax 흐름의 작업이며 보고서가 스스로 '번호 의미가 다르다'고 밝혔다(`docs/release/plan71/stream-reports/stream-l7tax-20261011.md:94`, 지시문의 F029는 전자세금계산서 포트). 따라서 견적·미수 범위의 실제 진행은 A단계 이전이다. 착수 전에 대장의 단계를 바로잡고 세금계산서 포트를 별도 하위 항목으로 분리해야 한다(자기신고 진척이 한 칸 미끄러진 사례).
- 작업표 대비 공백:
  1. 원장 전체가 신규이다(source·compute·prepare·act·화면). 단계(문의 → 견적 → 수주 → 납품 → 청구 → 입금) 각각의 식별자, 금액(최소 단위 정수와 통화), 단계 사이 연결, 개정 규칙, 부분 입금 합산, 미수 잔액이 모두 없다. 문의 단계는 사례(`customer_cases`)로 이미 존재하므로 새 원장은 사례 id를 값 참조로 가리키되 사례 코드를 늘리지 않는 편이 맞다.
  2. 금액 승인은 선례가 도메인에만 있다. `TaxInvoiceIssuer`가 점주 승인을 내용 해시에 묶고 승인 뒤 내용이 바뀌면 거절한다(`src/application/use_cases/tax_invoice.py:104-117`, 해시 `src/domain/value_objects/tax_invoice.py`의 `draft_payload_hash`, 공용 `canonical_payload_hash` `src/domain/value_objects/approval.py:28`). 그러나 어댑터·영속 원장·HTTP 라우트가 없고, 승인을 요청 본문으로 받으면 위조될 수 있어 일부러 열지 않았다(`test/harness/test_declared_surface_has_a_runtime_path.py:78-82`). 같은 승인 구조를 견적·청구에 쓰려면 승인 근거를 요청 본문이 아니라 영속된 런타임 승인 기록에서 읽어야 한다. 견적 개정과 금액 승인 불일치 거절(view-029.edge)은 이 구조 위에서만 시험할 수 있다.
  3. '입금 약속'과 '입금'을 가르는 값이 없다. 작업표 분석 초점이 '입금 약속의 입금 처리'를 지적한다. 고객이 대화에서 '내일 입금하겠다'고 말한 것은 사례 상호작용(`CustomerCaseState.WAITING_CUSTOMER` 등 `customer_case.py:29-41`)에만 있고 금액이 없다. 새 원장이 입금을 받는 입력을 두면 약속은 별도 종류로 기록되고 미수 잔액을 줄이면 안 된다. 서버가 입금 확인(점주가 확인한 은행 입금 참조)에서만 잔액을 줄이는 규칙은 F024의 입금 행(`settlement_ledger_entries.entry_kind='deposit'`)이 같은 모양의 선례이다.
  4. 부분 입금과 수정 청구의 규칙이 없다. 청구 개정 시 옛 청구의 효력, 입금이 개정 전 청구에 연결된 경우의 재배정, 초과 입금(F024의 `overdeposited` 상태가 선례)을 정할 도메인 함수가 없다.
  5. 구독 청구와의 분리가 센서로 고정되지 않았다. 현재 분리는 모듈이 다르다는 사실뿐이며 새 원장이 `src/infrastructure/billing/`나 `billing_charges`를 import하거나 같은 표를 쓰는 것을 막는 검사가 없다. 새 원장 코드와 같은 묶음으로 AST import-guard(`test/harness/`의 기존 형식)를 추가해야 한다.
  6. 사례 쪽 자유 문자열 연결이 검증되지 않는다. `order_or_reservation_refs`는 길이만 제한된 문자열이므로(`customer_cases.py:136-138`) 새 원장 id와 연결할 때 다른 매장의 단계 id나 존재하지 않는 id를 넣어도 저장된다. 같은 모양의 결함이 이미 한 번 나온 적이 있고(`0344_p71_server_judged_photo_evidence.sql:4-7`, 클라이언트가 준 참조를 아무도 검사하지 않던 사례) 이번에는 연결 쓰기 경로에 서버 검증이 처음부터 있어야 한다. 사례 초안 본문의 `created_at`도 클라이언트 값이다(`DraftBody.created_at` `customer_cases.py:155`).
  7. 납품 증거가 정의돼 있지 않다. 납품은 수기 확인 증거 종류(점주 확인, 사진, 수령자 서명 중 무엇인지)를 정해야 한다. 사진 증거를 서버가 저장한 것으로만 인정하는 규칙(0344)이 필드 점검용으로 새로 생겼으나 납품과는 연결돼 있지 않다.
  8. 외부 효과 경계. 고객에게 견적서·청구서를 보내는 채널(이메일·알림톡)은 닫혀 있고, 이 슬라이스의 실제 전달은 F027과 같은 '점주가 직접 전달하고 Store OS가 기록하는 receipt'가 한계이다. 전달 receipt 컴포넌트를 F027과 공유해야 중복 구현을 피한다.
  9. 화면이 없다. 인접 화면은 문의 접수·상세뿐이다(`web/components/CustomerCaseIntake.tsx`, `web/app/store/inquiries/[caseId]/page.tsx`). 공급업체 발주 화면(`web/app/api/orders/route.ts`)은 비용 쪽이며 고객 수주가 아니다.
  10. 마이그레이션 번호. W 작업 트리에 추적 전 파일 `0344_p71_server_judged_photo_evidence.sql`이 이미 있고 R3-B의 0343 재이동이 인수 전이다. 이 원장은 착수 시점에 비어 있는 번호를 다시 확인해야 한다.
- 첫 반례 시험 후보:
  1. `test_a_partial_deposit_leaves_the_remaining_receivable_and_a_promise_does_not_reduce_it` — 청구 100,000원에 입금 40,000원을 확인하면 잔액 60,000원이고, '입금 약속' 기록을 추가해도 잔액이 변하지 않아야 한다. 현재는 저장 경로가 없다. 픽스처: 신규 고객 원장 PG 서비스.
  2. `test_an_invoice_for_a_different_amount_than_the_approved_quote_is_refused` — 승인된 견적 버전의 해시와 금액이 다른 청구 준비 요청을 거절하고, 견적을 개정하면 옛 버전에 묶인 승인으로는 청구를 만들 수 없어야 한다. 현재는 견적 개념이 없다. 선례 시험: `test/unit/application/test_tax_invoice_issuer.py`의 '승인 뒤 내용 변경' 시험.
  3. `test_the_customer_ledger_never_imports_or_writes_subscription_billing` — 신규 원장 모듈이 `src/infrastructure/billing/`와 `billing_charges`를 참조하지 않음을 AST로 단언한다. 새 원장 코드와 같은 변경에 넣으면 처음부터 초록이 아니라 의미 있는 경계 센서가 된다.
- 구현 크기: L(3일 이상). 단계별 값 객체와 개정·부분 입금 규칙, 영속 원장(RLS·추가 전용·파기 울타리), 승인 연결, 읽기 API, 화면이 모두 신규이다. 최소 계약(견적 → 수주 → 청구 → 입금 상태 기계와 미수 잔액, 약속 대 입금 구분)만 먼저 하면 M으로 줄지만, 승인과 receipt는 F027 설계가 선행한다.
- 사용자 결정이 필요한가: 예. '고객 청구서를 Store OS가 외부 채널로 발송하는 범위까지 열지, 점주가 직접 전달하고 Store OS가 기록하는 범위까지로 둘지' 한 줄 질문이다(F027과 같은 질문이므로 한 번에 정한다). 부가로, 고객 사업 원장의 지원 통화를 원화만으로 시작할지도 착수 시 확인한다.

---

## 권장 구현 순서
1. 선행 정리(S, 코드 없음). 실행 대장의 `P71-F029` 단계를 바로잡고 세금계산서 포트를 별도 항목으로 분리한다. 마이그레이션 번호를 확인한다(현재 W에 0344가 추적 전 파일로 있다).
2. 공통 어휘 먼저(S). `prepared → approved → handed_over_by_owner → acknowledged_by_recipient`와 별도 증거 `expert_review_recorded`를 도메인 값 객체와 계약 시험으로 고정한다. 선례는 `src/domain/value_objects/delivery_stage.py`이다. 이 어휘를 F027·F028·F029가 공유한다(전달 receipt, 세무 검토 회신, 고객 청구 전달).
3. F024 정정 행 규칙(M). 막다른 길인 정정·철회 문제를 해소하고, 같은 모양을 F026 지출 정정과 F029 입금 정정에 재사용한다. 또한 `assign_cancellation` 소비자를 연결하거나 사용하지 않는다고 기록한다. F024는 이미 대부분 구현돼 있어 가장 작은 투자로 다음 기능의 기준 모양을 확정한다.
4. F027 준비본·승인·receipt(M~L). 증빙 manifest와 누락 점검을 이어서 한다. 전달 방식은 사용자 결정(점주 직접 전달 + 기록)에 따른다. 이것이 F028 검토 패키지와 F029 청구 전달의 기반이다.
5. F025 보강(M). 선언 외 본문 검사와 두 기간 근거, 정정 후 예외 무효화. F024~F029와 독립이라 병렬로 가능하다.
6. F026 월간 재무(L). F024 정정 행 규칙, F027 증빙 manifest, 사용자 결정(확정 지출 정의)이 선행이다.
7. F029 최소 계약(M 이후 L). 승인 구조(TaxInvoiceIssuer의 해시 승인)를 영속 승인 기록 위에서 쓰고 F027 receipt를 공유한다.
8. F028(마지막, 일부는 차단). 표현 가드 열거형과 계약 시험은 언제든 가능(S)하다. ruleset 적재와 계산 oracle은 세무 전문가 입력과 검수자 키가 생기기 전에는 완료로 표시하지 않는다. 검토 패키지는 F027 준비본과 같은 표를 쓴다.

## 같은 파일을 건드리는 충돌 지점
- `src/infrastructure/api/finance.py`(2081줄): F025 보강(읽기 모델·예외 상태), F026(월 요약이 `margins_from_cursor`/`_read_inputs`를 재사용), F027 저장소가 이 클래스의 비공개 메서드를 직접 호출한다(`tax_handoff_repository.py:106-117`의 `_read_inputs`, `_normalize_sales`, `_is_pos_quality_blocked`). 이 메서드 시그니처를 바꾸는 작업은 F027 시험을 함께 깨뜨린다. 새 읽기 모델은 새 파일로 두고 이 파일을 늘리지 않는 편이 안전하다.
- `src/infrastructure/api/main.py`: 새 라우터 등록·서비스 인자(F026·F027·F028·F029 모두). 병합 충돌이 가장 잦은 자리이므로 한 번에 한 기능씩 등록한다.
- 거버넌스 등재 한 묶음: `src/domain/services/governance.py`, `src/infrastructure/governance/store.py`, `src/infrastructure/governance/return_artifact.py`, `web/lib/data-return.ts`, `test/conftest.py`의 `_DB_TABLES`. 새 표(F026 지출 원장, F027 준비본·receipt, F029 고객 원장, F024 정정 행)마다 같은 다섯 곳을 고친다. F024의 선례는 `0285_p71_settlement_ledger_governance.sql`이다.
- `src/infrastructure/kernel/policy_hook.py`와 `src/infrastructure/agents/tools/manager_reads.py`, `manager_workload_catalog.py`: F024(관리자 읽기 도구), F025(두 기간 조회 도구), F028(세금 답변 근거) 모두 관리자 도구 등재가 필요해 충돌한다. 도구 등재는 한 변경에 모아 순서대로 처리한다.
- `src/infrastructure/agents/tools/manager_answer.py`, `manager_operational_answer.py`, `manager_runner.py`: F025의 본문 검사와 F028의 세금 답변 보류가 `_final_answer`/`withheld_margin_response`를 같이 건드린다. 대조기를 한 인터페이스(주장 어휘별 근거 생성기)로 일반화한 뒤 각 도메인이 등록하는 형태가 아니면 두 기능이 같은 함수를 두 번 고친다.
- `web/lib/api/generated.ts`: 모든 새 라우트가 건드린다. 텍스트로 병합하지 말고 `uv run --frozen --no-sync python scripts/tools/generate_openapi_types.py`로 재생성한다(stream-f024·l7tax 보고서 공통 지침).
- 화면 등록부: `web/lib/settings-nav.ts`(라벨 상한 27), `e2e/qa/screens.manifest.ts`, `web/lib/assistant-surfaces.test.ts`, 글꼴 부분집합. F024 화면(`/settings/settlement`), F027 화면(`/settings/tax-handoff`)이 이미 있고 F026·F028·F029 화면이 더해진다.
- 센서: `test/harness/test_declared_surface_has_a_runtime_path.py`는 F029 세금계산서 포트를 미연결로 등재하고 있어(`:78`) 어댑터를 만들 때 함께 고쳐야 한다. `test_building_the_file_writes_nothing`(`test_tax_handoff_pg.py:372`)은 F027 생성 호출이 읽기 전용이어야 한다는 센서이므로 receipt는 별도 쓰기 경로여야 한다.
- 마이그레이션 번호: W에 `0344`가 있고 R3-B의 0343 재이동이 인수 전이다. R4 재무의 새 번호는 착수 시점에 `ls src/infrastructure/persistence/migrations`로 다시 확인한다(여러 흐름이 같은 번호를 쓴 전례가 stream-f024 보고서에 있다).

## 확인하지 못한 것
- 코드를 실행하지 않았다. 시험 이름과 줄 번호는 파일을 직접 읽어 확인했지만 시험이 현재 통과하는지는 확인하지 않았다.
- 실행 대장의 한글 필드가 이 환경의 출력에서 깨져 보였다. 단계(`stage`)와 상태(`status`) 값, `task_id`는 읽을 수 있었고 한글 서술은 stream 보고서(`stream-f024-20261011.md`, `stream-l7tax-20261011.md`)로 대조했다.
- F025의 정정 후 예외 무효화와 F024의 정정 길 막힘은 코드 경로를 읽어 확인한 결론이며 실제 DB로 재현하지 않았다.
