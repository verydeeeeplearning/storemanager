# ops 흐름 보고서 (P71-F034 + F032, P71-F044)

작업 트리: `C:/Users/aquap/.codex/worktrees/p71-ops`, DB: `storeos_p71_ops`, 배정 migration: 0206~0208 (0206, 0207 사용)
상태: 과제 1, 과제 2 구현·검증 완료 (Playwright 미실행)

공통 환경(모든 명령): 트리 루트에서 `UV_PROJECT_ENVIRONMENT=<W>/.venv PYTHONUTF8=1 STOREOS_REQUIRE_PG=1`과 `STOREOS_TEST_*_DSN`(포트 55468, DB `storeos_p71_ops`)을 설정하고 `uv run --frozen --no-sync pytest <파일> --tb=short -p no:cacheprovider`로 실행했습니다.

## 과제 1. F034 후보 1 + F032 후보 2 (수기 주문·입고 기록의 서버 검증과 이동 중 수량 반영)

### 1.1 목표
- 같은 준비본(제안 버전)에 수기 주문 기록이 두 번 들어가지 않게 합니다.
- 응답을 받지 못한 같은 키 재시도는 409가 아니라 처음 결과를 다시 돌려줍니다. 같은 키에 다른 명령이 오면 409로 거절합니다.
- 도착 기록은 주문 기록이 있어야 하고(없으면 409), 주문 시각보다 이르면 안 되며(422), 서버가 누적 수량을 주문 수량과 대조해 `quantity_status`(complete, short, excess)를 저장합니다. `received` 입고는 `complete`일 때만 케이스를 `resolved`로 전이하고, 그 밖에는 `needs_takeover`로 둡니다.
- 점주가 주문했다고 기록했고 아직 오지 않은 수량을 `confirmed_inbound`로 발주 추천 계산(`create_order_recommendation`)과 재고 상태 조회(`inventory_status`)에 전달합니다.
- 실제 공급자 주문·수락·청구는 연결하지 않았습니다.

### 1.2 설계 결정
1. 준비본당 유일성: `manual_order_attestations`에 부분 유일 인덱스 `manual_order_attestations_one_per_version`(tenant, store, proposal, version)을 두되, 조건을 `created_at >= <migration 실행 시각>`으로 제한했습니다. 0056의 표는 append-only라 기존 행을 고치거나 지울 수 없고, 이미 중복이 있으면 전체 유일 제약이 migration을 깨뜨리기 때문입니다. 기존 중복은 그대로 두고 NOTICE로 건수만 알립니다. 서비스는 같은 준비본의 첫 기록(`created_at, id` 순)을 정본으로 읽습니다. 서비스 쪽 검사(키 조회 후 준비본 존재 검사)가 먼저 409를 주고, 인덱스는 동시 요청의 마지막 방어선입니다.
2. 직렬화: 주문 기록과 도착 기록은 `create_order_proposal_version`과 같은 advisory lock(`{tenant}:order-proposal:{proposal_id}`)을 잡아 누적 합계 계산이 경쟁하지 않게 했습니다.
3. 재생 규칙: 같은 `(tenant, idempotency_key)` 행이 있으면 proposal, version, 시각, 참조, 수정 줄, 행위자가 모두 같을 때만 처음 결과를 반환합니다(201). 하나라도 다르면 409입니다. 재생 요청은 케이스 전이를 다시 실행하지 않습니다(이미 해결된 케이스를 옛 `partial` 재시도가 다시 여는 일을 막기 위해서입니다).
4. 수량 대조는 새 도메인 모듈 `src/domain/entities/order_reconciliation.py`의 순수 함수(`ordered_lines`, `received_totals`, `quantity_status`, `remaining_inbound`)로 분리했습니다. 주문 수량은 준비본 줄이 기본이고 주문 기록의 `editedLines`는 같은 품목 수량만 덮어씁니다. 하나라도 주문보다 많으면 `excess`, 아니고 하나라도 모자라면 `short`, 모두 정확히 같을 때만 `complete`입니다.
5. 초과·부족 입고도 사실이므로 기록은 거절하지 않고(201), 케이스만 해결하지 않습니다. 서버 계산값은 새 컬럼 `order_arrival_events.quantity_status`에 저장해 재생 때 같은 값을 돌려줍니다(기존 행은 NULL).
6. 이동 중 수량(`_confirmed_inbound`): 준비본 버전마다 첫 주문 기록을 기준으로 `주문 수량 - 도착 수량`(0 미만은 0)을 (품목, 단위)별로 합산합니다. 불일치(`discrepancy`) 입고를 기록한 주문은 남은 수량이 올지 믿을 수 없으므로 뺍니다. 정책 단위와 다른 단위의 줄은 환산하지 않고 반영하지 않습니다.
7. 발주 추천은 요청의 `onHandUnits`가 지금 재고이므로 도착 수량을 전부 입고로 셉니다. 재고 상태 조회는 스냅샷 `observed_at`까지 도착한 수량만 입고로 세고, 그 뒤에 도착한 수량은 스냅샷 수량에 없으므로 이동 중에 남깁니다.
8. `src/application/use_cases/phase2_operations.py`의 `recommend_order_with_policy`는 이미 `confirmed_inbound` 인자를 받으므로 수정하지 않았습니다.

### 1.3 변경 파일
- 수정: `src/infrastructure/api/internal_operations.py` (attest_manual_order, record_order_arrival 재작성, `_confirmed_inbound`, `_attestation_result`, `_arrival_result` 추가, create_order_recommendation·inventory_status가 `confirmed_inbound` 전달)
- 신규: `src/domain/entities/order_reconciliation.py`
- 신규: `src/infrastructure/persistence/migrations/0206_p71_order_record_integrity.sql`
- 신규: `test/integration/test_f07_order_record_integrity_pg.py` (PG 14건)
- 신규: `test/unit/operations/test_order_reconciliation.py` (7건)

### 1.4 RED 증거
- 단위: 모듈이 없을 때 `pytest test/unit/operations/test_order_reconciliation.py` -> `ModuleNotFoundError: No module named 'src.domain.entities.order_reconciliation'`, 수집 오류 exit 2.
- PG: 구현 전 `pytest test/integration/test_f07_order_record_integrity_pg.py --tb=line` -> `13 failed, 1 passed` (exit 1). 실패한 시험은 중복 주문 기록이 201로 통과, 같은 키 재시도가 409, 주문 없는 도착이 201, 주문 이전 시각 도착이 201, `quantity_status` 키 없음, 이동 중 수량 `0 == 12`, migration 파일 없음(FileNotFoundError)입니다. 통과한 1건은 '같은 키에 다른 명령은 409'로, 기존 키 유일 제약이 이미 막던 동작입니다.
- 처음 RED 실행은 `11 failed, 3 passed`였습니다. 통과한 3건 중 2건(불일치 후 이동 중 0, 타 테넌트 이동 중 0)은 구현이 없어도 0이라 통과하는 약한 시험이었습니다. 두 시험에 '주문 기록 후 이동 중 수량이 12'라는 선행 단언을 추가해 구현 전에 실패하도록 고친 뒤 위 13 failed 결과를 얻었습니다.

### 1.5 GREEN 증거
- `pytest test/integration/test_f07_order_record_integrity_pg.py test/integration/test_f07_inventory_proposal_api_pg.py test/unit/operations` -> `34 passed` (exit 0). 기존 `test_f07_inventory_proposal_api_pg.py` 3건은 수정 없이 통과합니다.
- 회귀: `pytest test/e2e/test_plan40_local_feature_loops.py test/harness/test_case_action_callers.py test/harness/test_clock_injection_hygiene.py test/harness/test_contract_enum_label_parity.py test/harness/test_declared_surface_has_a_runtime_path.py test/harness/test_feature_screen_param_parity.py test/harness/test_inventory_write_callers.py test/integration/test_internal_operations_api_pg.py test/integration/test_support_inquiry_lifecycle_pg.py test/security/test_f07_inventory_proposal_security.py test/security/test_f07_inventory_proposal_security_pg.py test/unit/api/test_plan40_feature_flags.py test/unit/domain/test_manager_case_decisions.py test/unit/domain/test_runtime_contracts.py test/unit/infrastructure/test_plan40_feature_case_projections.py test/harness/test_clean_arch_boundaries.py test/harness/test_domain_import_order.py` -> `188 passed` (exit 0).
- 정적: 변경 파일에 `ruff check`(통과), `ruff format --check`(already formatted), `mypy src/infrastructure/api/internal_operations.py src/domain/entities/order_reconciliation.py`(Success: no issues found).
- migration 안전성은 `test_unique_guard_tolerates_legacy_duplicates_and_blocks_new_ones`가 실제 PG에서 확인합니다: 인덱스를 지우고 30일 전 시각의 중복 행 2건을 넣은 뒤 migration 파일을 두 번 실행해 오류 없이 끝나고, 기존 2건이 남으며, 새 행의 첫 삽입은 되고 같은 준비본의 둘째 삽입은 `manual_order_attestations_one_per_version` 위반으로 거절됩니다.
- 두 과제를 마친 뒤 넓은 회귀(2.5절 참조)에서도 과제 1 관련 시험은 모두 통과했습니다.

### 1.6 미완료·위험
- 서로 다른 버전(v1, v2)에 각각 주문 기록을 넣는 것은 막지 않았습니다(준비본 단위 유일성만 구현). 버전을 넘는 이중 주문 방지는 승인 계약(하위 계약 006)이 생긴 뒤 다룰 문제입니다.
- 도착하지 않은 채 잊힌 주문은 점주가 불일치(`discrepancy`)를 기록하기 전까지 이동 중 수량으로 남아 다음 추천을 줄입니다. 만료 기준은 정하지 않았습니다(제품 결정 필요).
- 재생 요청은 케이스 전이를 다시 하지 않으므로, 첫 요청이 DB 커밋 뒤 케이스 전이 전에 죽은 경우 재시도로 케이스가 복구되지 않습니다. 케이스 전이를 같은 트랜잭션으로 옮기는 변경(`transition_in_transaction`)은 기존 동작을 바꾸므로 이번에 하지 않았습니다.
- `event_type="partial"`이 누적 수량을 정확히 채워도 케이스는 `needs_takeover`로 남습니다. 점주가 `received`로 마지막 입고를 적어야 `resolved`가 됩니다(현행 의미 유지).
- 화면: 중복 주문 기록 409와 주문 전 도착 409에 대한 한국어 안내 문구는 바꾸지 않았습니다(`web/` 미변경). 도착 응답에 `quantity_status`가 추가됐으므로 화면이 이 값을 보여주는 작업은 후속 후보입니다.
- migration 안의 중복 건수 NOTICE는 FORCE RLS 때문에 비슈퍼유저 소유자로 실행하면 0으로 보일 수 있습니다(인덱스 생성에는 영향 없음).
- Playwright 시험은 실행하지 않았습니다.

## 과제 2. F044 후보 1 (기간 고정 지점 비교 읽기 모델)

### 2.1 목표
- `GET /v1/ops/monitor`가 지표별로 `DISTINCT ON ... measured_at DESC`를 따로 적용해 매장마다 다른 기간을 섞던 문제를 없앱니다. 한 번의 비교는 하나의 기간만 씁니다.
- 지표가 없거나 일부만 있는 매장을 조용히 빼지 않고 응답에 남기며, `comparable=false`, `data_state`(no_data, partial), `missing_metrics`로 표시합니다.
- 합계(`total_sales_krw`)는 비교 가능한 매장만 더하고, 제외한 매장 수(`excluded_store_count`)를 함께 줍니다.
- 화면(monitoring 표면)이 같은 응답을 쓰므로 '자료 없음' 표시를 맞추고 vitest를 둡니다.
- `src/infrastructure/api/manager.py`는 건드리지 않았습니다.

### 2.2 설계 결정
1. 기간 모델: `store_metrics`에 `period_start`, `period_end`(date, 서울 날짜 기준) 컬럼을 추가했습니다(0207). 기간은 둘 다 있거나 둘 다 없어야 하고 끝이 시작보다 빠를 수 없습니다(CHECK `store_metrics_period_valid`).
2. 기존 행 처리: `store_metrics`에는 폐업 매장 쓰기 차단 트리거(0117, BEFORE INSERT OR UPDATE)가 있어 기존 행을 UPDATE로 채우면 폐업 매장 행에서 migration이 실패할 수 있습니다. 따라서 NOT NULL과 백필을 하지 않고, 읽는 쪽이 `COALESCE(period_start, 측정 시각의 서울 날짜)`로 기간 없는 행을 하루 기간으로 계산합니다. 기간 없이 직접 INSERT하는 기존 시험(`test_briefing_projection_pg.py`, `test_dashboard_api_pg.py`)도 그대로 동작합니다.
3. 쓰기 계약: `POST /v1/ops/store-metrics`에 선택 필드 `periodStart`, `periodEnd`를 추가했습니다(둘 다 주거나 둘 다 생략, 끝은 시작 이상, 아니면 422). 생략하면 서비스가 측정 시각의 서울 날짜 하루를 기록합니다. 필수로 하지 않은 이유는 기존 호출자와 기존 시험을 깨지 않기 위해서입니다(A단계 후보는 '필수'였으나 이 차이를 둡니다. 서비스는 항상 기간을 채우므로 새 행은 기간이 있습니다).
4. 읽기 계약: `GET /v1/ops/monitor`에 선택 쿼리 `periodStart`, `periodEnd`를 추가했습니다(한쪽만 주거나 끝이 시작보다 빠르면 422). 생략하면 권한 범위 안에서 지표가 있는 가장 최근 기간(`period_end`, `period_start` 내림차순) 하나를 골라, 모든 매장을 그 기간과 정확히 같은 기간의 행으로만 비교합니다. 하루 기간과 일주일 기간은 서로 다른 기간이라 섞이지 않습니다. 같은 기간 안에서는 지표별로 `measured_at` 최신 행이 이깁니다(정정 측정).
5. 응답: `snapshot`에 `period{start,end}|null`, `metric_units`(fulfillment_rate=ratio, sales_krw=KRW, claims=count), `comparable_store_count`, `excluded_store_count`를 추가하고, 셀에 `comparable`, `data_state`, `missing_metrics`를 추가했습니다. 일부만 있는 매장은 가진 값은 보여주되 `health_score`는 null이며 합계에서 뺍니다. 비교 가능한 매장이 없으면 `total_sales_krw`는 0이 아니라 null입니다. 기존 필드(`store_id`, `health_score`, `fulfillment_rate`, `sales_krw`, `claims`, `total_sales_krw`, `autonomy_level`)는 유지했습니다.
6. 범위: 권한 범위의 모든 매장(`_store_access`)이 셀이 됩니다. 대표·본사 관리자는 테넌트 전체 매장, 그 외는 활성 멤버십 매장입니다. 다른 테넌트 지표는 RLS와 `tenant_id` 조건으로 섞이지 않습니다.
7. 순수 규칙은 새 도메인 모듈 `src/domain/entities/store_comparison.py`(`ComparisonPeriod`, `StoreComparisonCell`, `StoreComparison`, `build_store_comparison`, `METRIC_UNITS`)로 분리했고, `health_score` 식은 기존 `make_monitor_snapshot`을 그대로 호출해 한 벌만 유지합니다.
8. 화면: `web/lib/live-feature-types.ts`의 monitoring 분기가 `comparable === false`인 셀을 '자료 없음' 또는 '일부 자료 없음' 카드로 그리고(0%, 0원, 정상으로 그리지 않음), 없는 지표 이름을 한국어로 나열하며, 지표 카드에 '기준 기간', '기간 매출', '자료 없음 매장'을 추가합니다. `period` 필드가 없는 옛 응답은 기존 표시('오늘 매출')를 유지합니다. BFF(`web/app/api/ops/monitor/route.ts`)와 `LiveFeatureSurface.tsx`의 요청은 바꾸지 않았으므로 화면은 서버가 고른 가장 최근 기간을 봅니다.
9. 한국어 지표 이름 표 `MONITOR_METRIC_LABEL`은 센서 시야 밖 라벨 표 상한(`test_web_label_tables_are_registered.py`, 27)을 넘기므로, 백엔드 지표 계약과 키를 대조하는 새 센서 `test/harness/test_monitor_metric_label_parity.py`를 추가했습니다.

### 2.3 변경 파일
- 수정: `src/infrastructure/api/internal_operations.py` (`StoreMetricsBody`, `save_store_metrics`, `monitor_snapshot`, `_snapshot_item`, 두 라우트, import)
- 신규: `src/domain/entities/store_comparison.py`
- 신규: `src/infrastructure/persistence/migrations/0207_p71_store_metrics_period.sql`
- 수정(생성 파일): `web/lib/api/generated.ts` (`python scripts/tools/generate_openapi_types.py`로 재생성. 2행 `OPENAPI_SHA256`, `StoreMetricsBody`에 `periodEnd?`, `periodStart?` 추가 1행)
- 수정: `web/lib/live-feature-types.ts` (monitoring 분기, `MONITOR_METRIC_LABEL`, `monitorPeriodLabel`)
- 수정: `web/lib/live-feature-monitoring.test.ts` (7건 추가)
- 신규: `test/unit/phase2/test_store_comparison.py` (8건)
- 신규: `test/integration/test_f044_branch_comparison_pg.py` (11건)
- 신규: `test/harness/test_monitor_metric_label_parity.py` (1건)

### 2.4 RED 증거
- 단위: `pytest test/unit/phase2/test_store_comparison.py` -> `ModuleNotFoundError: No module named 'src.domain.entities.store_comparison'`, 수집 오류.
- PG: 구현 전 `pytest test/integration/test_f044_branch_comparison_pg.py --tb=line` -> `10 failed, 1 passed`. 실패 사유는 응답에 `period` 키 없음(`KeyError: 'period'`), 자료 없는 매장 A3이 응답에서 사라짐(`{A1,A2,A3}` 기대 대 `{A1,A2}`), 기간 쿼리와 `periodStart` 본문이 무시되거나 422, `period_start` 컬럼 없음(`UndefinedColumn`), `store_metrics_period_valid` 제약 없음입니다. 통과한 1건은 '같은 기간 안에서 최신 측정이 이긴다'로 기존 동작을 지키는 회귀 대조입니다.
- 웹: 구현 전 `pnpm exec vitest run lib/live-feature-monitoring.test.ts` -> `6 failed, 8 passed (14)`. 통과한 1건은 기간 필드가 없는 옛 응답을 비교 가능으로 읽는 대조입니다.

### 2.5 GREEN 증거
- `pytest test/integration/test_f044_branch_comparison_pg.py test/integration/test_internal_operations_api_pg.py test/unit/phase2` -> `51 passed` (exit 0). 기존 `test_internal_operations_api_pg.py`(지표 409 중복, 권한 403, 합계 500000)는 수정 없이 통과합니다.
- 웹: `pnpm exec vitest run lib/live-feature-monitoring.test.ts lib/live-feature-types.test.ts` -> `24 passed`. 관련 15개 파일(`components/OrderProposalActions.test.tsx`, `lib/bff-seam`, `deep-surfaces`, `live-feature-forecast|franchise|growth|monitoring|staff|types`, `no-jargon`, `ops-areas`, `order-actions`, `surfaces`, `assistant-surfaces`, `manager-bff`) -> `15 files, 226 passed` (exit 0). `pnpm run typecheck` exit 0.
- OpenAPI: `python scripts/tools/generate_openapi_types.py --check` -> `contract is current` (재생성 후).
- 정적: 변경 소스·시험 파일에 `ruff check` 통과, `ruff format --check` already formatted, `mypy src/infrastructure/api/internal_operations.py src/domain/entities/order_reconciliation.py src/domain/entities/store_comparison.py` Success.
- 넓은 회귀(두 과제 이후, 같은 DB): `pytest test/harness test/integration/test_briefing_projection_pg.py test/integration/test_dashboard_api_pg.py test/integration/test_phase2_platform_schema.py test/unit/api/test_feature_gate_families.py test/unit/test_schedule_matrix_limits.py test/unit/phase2 test/integration/test_f044_branch_comparison_pg.py test/integration/test_internal_operations_api_pg.py test/integration/test_f07_order_record_integrity_pg.py test/integration/test_f07_inventory_proposal_api_pg.py test/unit/operations` -> `2 failed, 927 passed, 2 skipped` (9분 6초). 실패 2건은 다음과 같습니다.
  - `test_connection_factory_contract.py::test_factory_results_are_only_used_as_context_managers`: `infrastructure/evaluation/manager_admission_scenario.py:76`. 이 파일과 센서는 W와 바이트 동일해 이번 변경과 무관한 기존 실패입니다. 고치지 않았습니다.
  - `test_web_label_tables_are_registered.py::test_no_new_label_table_lands_outside_every_sensor`: 내가 추가한 `MONITOR_METRIC_LABEL` 때문에 28개(상한 27)가 됐습니다. 새 센서 `test_monitor_metric_label_parity.py`를 추가한 뒤 `pytest test/harness/test_monitor_metric_label_parity.py test/harness/test_web_label_tables_are_registered.py test/harness/test_contract_enum_label_parity.py` -> `40 passed`. 이 센서 추가 뒤 전체 harness를 다시 돌리지는 않았습니다.

### 2.6 미완료·위험
- 브리핑 쪽 지표 SQL(`src/infrastructure/api/manager.py` 약 1911행)과 `src/infrastructure/api/dashboard.py` 144행은 아직 매장·지표별 최신 값을 따로 고릅니다. 이번에는 `manager.py`를 건드리지 않는다는 지시에 따라 규칙을 `internal_operations.py`에만 정했으므로 규칙이 세 벌입니다. PLAN70 Phase 6 정리 뒤 `manager.py`가 같은 기간 고정 규칙을 쓰도록 맞춰야 합니다.
- `POST /v1/ops/store-metrics`의 BFF가 없어 제품 화면 경로로는 지표가 쌓이지 않습니다(A단계 후보 2). 이번에도 연결하지 않았습니다.
- 화면 BFF는 `periodStart`, `periodEnd`를 전달하지 않으므로 화면은 항상 서버가 고른 가장 최근 기간을 봅니다. 기간 선택 UI는 후속 후보입니다.
- 기본 기간은 지표가 있는 가장 최근 기간입니다. 한 매장만 새 기간 자료를 먼저 올리면 나머지 매장이 '자료 없음'으로 표시됩니다. 의도한 규칙이지만 제품이 다른 기본 기간(예: 가장 많은 매장이 가진 기간)을 원하면 정해야 합니다.
- DB는 새 행에 기간을 강제하지 않습니다(서비스가 항상 채움). 직접 INSERT한 기간 없는 행은 서울 날짜 하루로 해석됩니다. 기간 없는 행을 찾는 `COALESCE` 조건은 표현식이라 `store_metrics_period_idx`를 쓰지 못합니다(매장당 행이 적어 지금은 문제 없음).
- `health_score`의 클레임 감점 계수 0.05가 매장 규모로 정규화되지 않는 문제(A단계 결함 3)는 이번 범위가 아니라 그대로입니다.
- 공통 예외 집계(A단계 후보 3), 지표 입력 경로 연결(후보 2)은 하지 않았습니다.
- Playwright 시험은 실행하지 않았습니다(`e2e/tests/deep-surfaces.spec.ts`, `phase2-surfaces.spec.ts`는 표면 이름만 확인하고 카드 문구는 보지 않습니다).

## 통합 시 주의

### 변경 파일 목록
수정(공용·기존 파일)
- `src/infrastructure/api/internal_operations.py` (F032, F034, F044가 같이 쓰는 파일. W 대비 +389 -103줄)
- `web/lib/api/generated.ts` (생성 파일)
- `web/lib/live-feature-types.ts`
- `web/lib/live-feature-monitoring.test.ts`

신규
- `src/domain/entities/order_reconciliation.py`
- `src/domain/entities/store_comparison.py`
- `src/infrastructure/persistence/migrations/0206_p71_order_record_integrity.sql`
- `src/infrastructure/persistence/migrations/0207_p71_store_metrics_period.sql`
- `test/integration/test_f07_order_record_integrity_pg.py`
- `test/integration/test_f044_branch_comparison_pg.py`
- `test/unit/operations/test_order_reconciliation.py`
- `test/unit/phase2/test_store_comparison.py`
- `test/harness/test_monitor_metric_label_parity.py`

### 공용 파일 변경 줄
- `web/lib/api/generated.ts`: 2행 `OPENAPI_SHA256`가 `a7b69261abb05addfa13d64cbfcdfd07a5f11fc54e1ffd4afdfa1fc9eb3ee4bd`로 바뀝니다. 685행 `"StoreMetricsBody"`에 `"periodEnd"?: string | null; "periodStart"?: string | null;`가 추가됩니다. 이 트리의 `generated.ts`는 W와 다른 줄(4-5, 167, 432-437행 등)도 이미 달라서 줄 단위 병합이 아니라, 병합 뒤 `python scripts/tools/generate_openapi_types.py`로 재생성하고 `--check`로 확인해야 합니다.
- `src/infrastructure/api/internal_operations.py`: 영역별 변경은 다음과 같습니다(줄 번호는 이 트리 기준).
  - import 블록(`order_reconciliation`, `store_comparison`, `defaultdict` 추가, `build_monitor_snapshot`·`MonitorSnapshot` 제거)
  - 모듈 상수 `_METRIC_PERIOD_START`, `_METRIC_PERIOD_END`(99행 부근)와 `StoreMetricsBody`(107행)
  - `inventory_status`(confirmed_inbound 계산 추가), `save_store_metrics`(741행), `monitor_snapshot`(788행, 전면 재작성)
  - `create_order_recommendation`(confirmed_inbound 전달), 새 `_confirmed_inbound`(1155행)
  - `attest_manual_order`(1449행)와 `record_order_arrival`(1577행) 전면 재작성, 새 `_attestation_result`(1409행), `_arrival_result`(1430행)
  - `_snapshot_item`(2470행), 라우트 `save_metrics`와 `monitor`
- 수정하지 않은 공용 파일: `src/application/use_cases/phase2_operations.py`, `src/domain/entities/phase2_growth.py`, `src/infrastructure/api/manager.py`, `src/infrastructure/composition/*`, `src/domain/interfaces/ports/__init__.py`, `test/conftest.py`.

### 새 migration
- `0206_p71_order_record_integrity.sql`: `order_arrival_events.quantity_status` 컬럼, 부분 유일 인덱스 `manual_order_attestations_one_per_version`(실행 시각 이후 행에만 적용), 보조 인덱스 2개. 모두 `IF NOT EXISTS` 또는 존재 검사가 있어 다시 실행해도 안전합니다.
- `0207_p71_store_metrics_period.sql`: `store_metrics.period_start`, `period_end` 컬럼, CHECK `store_metrics_period_valid`, 인덱스 `store_metrics_period_idx`.
- 배정 번호 0206~0208 중 0206, 0207만 썼고 0208은 남겨 두었습니다. W에는 `0200_plan71_grant_requirement_extraction.sql`이 있으며 번호가 겹치지 않습니다.

### 병합 순서와 의존
- F032 후보 1(입출고 원장)이 이어질 때 `order_reconciliation.py`의 `received_totals`와 `_confirmed_inbound`를 재사용하면 이동 중 수량이 한 규칙으로 유지됩니다.
- `test/conftest.py`의 `_DB_TABLES`는 수정하지 않았습니다. 새 표가 없고 기존 표(`manual_order_attestations`, `order_arrival_events`, `store_metrics`)만 쓰기 때문입니다.
- PG 시험은 모두 `storeos_p71_ops`에서만 실행했습니다. Playwright, hosted DB, 외부 발송, git commit·push는 하지 않았습니다.
